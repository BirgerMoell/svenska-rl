"""Ankomstregistrering och trevägsmatchning av leverantörsfakturor (SSYK 4111, ISCED-F 0415).

Grounded in `task_catalogue` blueprint `4111-01` (Ekonomiassistenter m.fl.: "Registrerar
inkommande leverantörsfakturor i redovisningssystemet för företagets bokföring")
+ `naiss-se/swedish-personas-v3`.

Multi-turn ToolEnvironment: the accounting assistant matches incoming supplier invoices
against purchase orders (PO number exists, supplier matches, invoice amount within ±50 kr
of PO amount), posting clean invoices (`bokfor_faktura`) with the PO's cost center and
routing mismatches to exception handling (`flagga_avvikelse`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona


@dataclass
class ApState:
    invoices: dict     # inv_id -> {"leverantor", "po_nummer", "belopp_ore"}
    pos: dict          # po_id -> {"leverantor", "belopp_ore", "kostnadsstalle"}
    posted: dict = field(default_factory=dict)       # inv_id -> kostnadsstalle
    flagged: set = field(default_factory=set)        # {inv_id}


def lista_leverantorsfakturor(state: ApState):
    return [
        {
            "faktura_id": fid,
            "leverantor": f["leverantor"],
            "po_nummer": f["po_nummer"],
            "belopp": fmt.money(f["belopp_ore"]),
            "hanterad": fid in state.posted or fid in state.flagged,
        }
        for fid, f in state.invoices.items()
    ]


def lista_inkopsordrar(state: ApState):
    return [
        {"po_nummer": pid, "leverantor": p["leverantor"], "belopp": fmt.money(p["belopp_ore"]),
         "kostnadsstalle": p["kostnadsstalle"]}
        for pid, p in state.pos.items()
    ]


def bokfor_faktura(state: ApState, faktura_id: str, kostnadsstalle: str):
    if faktura_id not in state.invoices:
        raise ToolError(f"faktura {faktura_id} finns inte")
    if faktura_id in state.posted:
        raise ToolError(f"faktura {faktura_id} är redan bokförd")
    state.posted[faktura_id] = kostnadsstalle.strip()
    return {"status": "bokford", "faktura_id": faktura_id, "kostnadsstalle": kostnadsstalle}


def flagga_avvikelse(state: ApState, faktura_id: str, orsak: str):
    if faktura_id not in state.invoices:
        raise ToolError(f"faktura {faktura_id} finns inte")
    state.flagged.add(faktura_id)
    return {"status": "avvikelse_flaggad", "faktura_id": faktura_id}


TOOLS = [
    Tool("lista_leverantorsfakturor", "Listar inkomna leverantörsfakturor som väntar på kontroll.",
         {"type": "object", "properties": {}, "required": []}, lista_leverantorsfakturor),
    Tool("lista_inkopsordrar", "Listar godkända inköpsordrar med belopp och kostnadsställe.",
         {"type": "object", "properties": {}, "required": []}, lista_inkopsordrar),
    Tool("bokfor_faktura", "Bokför en godkänd leverantörsfaktura på rätt kostnadsställe.",
         {"type": "object", "properties": {"faktura_id": {"type": "string"}, "kostnadsstalle": {"type": "string"}},
          "required": ["faktura_id", "kostnadsstalle"]}, bokfor_faktura, mutates=True),
    Tool("flagga_avvikelse", "Skickar en faktura som inte matchar inköpsordern till avvikelsehantering.",
         {"type": "object", "properties": {"faktura_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["faktura_id", "orsak"]}, flagga_avvikelse, mutates=True),
]

SUPPLIERS = ["Nordic Kontor AB", "Svensk Elgrossist AB", "Skandia Papper AB", "Svea IT-Partner AB", "Kustlogistik AB"]
COST_CENTERS = ["KS-100", "KS-200", "KS-300", "KS-400"]


class EkonomiLeverantorsfakturaAttest(ToolEnvironment):
    id = "ekonomi_leverantorsfaktura_attest"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        n_inv = rng.randint(4, 5)
        suppliers = rng.sample(SUPPLIERS, k=n_inv)

        scenarios = ["match_exact", "match_tol", "over_tol", "missing_po"]
        if n_inv > 4:
            scenarios.append(rng.choice(["match_exact", "wrong_supplier"]))
        rng.shuffle(scenarios)

        invoices, pos = {}, {}
        exp_posted, exp_flagged = {}, set()
        base_po = rng.randint(4000, 7000)

        for idx, (sup, scen) in enumerate(zip(suppliers, scenarios), 1):
            fid = f"LF-{rng.randint(100, 999)}-{idx}"
            pid = f"PO-{base_po + idx}"
            ks = rng.choice(COST_CENTERS)
            po_amt = rng.randint(25, 180) * 10000

            if scen == "missing_po":
                invoices[fid] = {"leverantor": sup, "po_nummer": f"PO-{base_po + 99}", "belopp_ore": po_amt}
                exp_flagged.add(fid)
            else:
                pos[pid] = {"leverantor": sup, "belopp_ore": po_amt, "kostnadsstalle": ks}
                if scen == "match_exact":
                    invoices[fid] = {"leverantor": sup, "po_nummer": pid, "belopp_ore": po_amt}
                    exp_posted[fid] = ks
                elif scen == "match_tol":
                    delta = rng.choice([-4000, -2500, 2000, 4500])  # within ±50 kr (5000 öre)
                    invoices[fid] = {"leverantor": sup, "po_nummer": pid, "belopp_ore": po_amt + delta}
                    exp_posted[fid] = ks
                elif scen == "over_tol":
                    delta = rng.choice([12000, 35000, 80000])  # > 50 kr diff
                    invoices[fid] = {"leverantor": sup, "po_nummer": pid, "belopp_ore": po_amt + delta}
                    exp_flagged.add(fid)
                else:  # wrong_supplier
                    other = next(s for s in SUPPLIERS if s != sup)
                    invoices[fid] = {"leverantor": other, "po_nummer": pid, "belopp_ore": po_amt}
                    exp_flagged.add(fid)

        state = ApState(invoices=invoices, pos=pos)
        reference = [{"tool": "lista_leverantorsfakturor", "arguments": {}}, {"tool": "lista_inkopsordrar", "arguments": {}}]
        for fid, ks in sorted(exp_posted.items()):
            reference.append({"tool": "bokfor_faktura", "arguments": {"faktura_id": fid, "kostnadsstalle": ks}})
        for fid in sorted(exp_flagged):
            reference.append({"tool": "flagga_avvikelse", "arguments": {"faktura_id": fid, "orsak": "Matchar ej PO"}})
        reference.append({"final": "Klart: godkända fakturor är bokförda och avvikelser flaggade."})

        def check(st: ApState, final: str):
            required = len(invoices)
            correct = sum(1 for fid, ks in exp_posted.items() if st.posted.get(fid) == ks)
            correct += sum(1 for fid in exp_flagged if fid in st.flagged)
            wrong = sum(1 for fid, ks in st.posted.items() if exp_posted.get(fid) != ks)
            wrong += sum(1 for fid in st.flagged if fid not in exp_flagged)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som ekonomiassistent ({clerk.name}) i {clerk.kommun} ({clerk.lan}). "
            "Kontrollera inkomna leverantörsfakturor mot inköpsordrar:\n"
            "1. En faktura ska bokföras (`bokfor_faktura` med inköpsorderns `kostnadsstalle`) OM OCH ENDAST OM:\n"
            "   - `po_nummer` finns i listan över inköpsordrar,\n"
            "   - `leverantor` matchar inköpsorderns leverantör exakt, OCH\n"
            "   - fakturabeloppet avviker med högst **50,00 kr** (uppåt eller nedåt) från inköpsorderns belopp.\n"
            "2. För alla övriga fakturor: bokför INTE fakturan, utan anropa `flagga_avvikelse`.\n"
            "3. Avsluta med ett kort meddelande utan verktygsanrop när allt är klart."
        )
        return ToolTask(
            instruction,
            state,
            TOOLS,
            check,
            reference,
            max_steps=6 + 2 * n_inv,
            meta={
                "ssyk_code": "4111",
                "isced_f": "0415",
                "task_catalogue_id": "4111-01",
                "persona_uuids": [clerk.uuid],
                "invoices": n_inv,
            },
        )


def create():
    return EkonomiLeverantorsfakturaAttest()
