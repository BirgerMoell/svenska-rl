"""Ekonomiavdelning: motsägelsefull faktura-inkorg, kreditnotor och bestridanden (SSYK 4311, ISCED-F 0411).

Archetype 1 (Messy Inbox & Contradiction-Resolution):
Reconciles ERP supplier invoices (`lista_fakturor`) against unstructured emails (`las_ekonomi_mejl`)
containing credit notes, cancelled deliveries, and disputed consultant hours.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Leverantörsreskontra #{batch_no} ({kommun}, {lan}), ekonomiassistent {clerk}: granska {n} leverantörsfakturor mot inkorgen — mejl kan innehålla kreditnotor, makuleringar eller bestridanden.",
    "Fakturaattest #{batch_no} (Ekonomiavdelningen, {clerk}): stäm av varje faktura mot ekonomimejlen innan du godkänner belopp eller bestrider fakturan.",
    "Utbetalningsbunt #{batch_no} ({clerk}, {kommun}): godkänn korrekt nettobelopp efter ev. kreditnota, makulera avbokad order eller bestrid felaktig debitering.",
]


@dataclass
class FakInkorgState:
    invoices: dict
    emails: list
    approved: dict = field(default_factory=dict)   # fak_id -> kr
    disputed: set = field(default_factory=set)
    cancelled: set = field(default_factory=set)


def lista_fakturor(state: FakInkorgState):
    return [
        {
            "fak_id": fid,
            **f,
            "godkant_belopp_kr": state.approved.get(fid),
            "bestriden": fid in state.disputed,
            "makulerad": fid in state.cancelled,
        }
        for fid, f in state.invoices.items()
    ]


def las_ekonomi_mejl(state: FakInkorgState):
    return state.emails


def godkann_betalning(state: FakInkorgState, fak_id: str, nettobelopp_kr: int):
    if fak_id not in state.invoices:
        raise ToolError(f"okänt fak_id: {fak_id}")
    if nettobelopp_kr <= 0:
        raise ToolError("nettobelopp_kr måste vara positivt")
    state.approved[fak_id] = int(nettobelopp_kr)
    state.disputed.discard(fak_id)
    state.cancelled.discard(fak_id)
    return {"status": "godkand", "fak_id": fak_id, "nettobelopp_kr": int(nettobelopp_kr)}


def bestrid_faktura(state: FakInkorgState, fak_id: str, orsak: str):
    if fak_id not in state.invoices:
        raise ToolError(f"okänt fak_id: {fak_id}")
    state.disputed.add(fak_id)
    state.approved.pop(fak_id, None)
    state.cancelled.discard(fak_id)
    return {"status": "bestriden", "fak_id": fak_id, "orsak": orsak}


def makulera_faktura(state: FakInkorgState, fak_id: str):
    if fak_id not in state.invoices:
        raise ToolError(f"okänt fak_id: {fak_id}")
    state.cancelled.add(fak_id)
    state.approved.pop(fak_id, None)
    state.disputed.discard(fak_id)
    return {"status": "makulerad", "fak_id": fak_id}


TOOLS = [
    Tool("lista_fakturor", "Listar inkomna leverantörsfakturor med fak_id, leverantör och fakturerat belopp (kr).",
         {"type": "object", "properties": {}, "required": []}, lista_fakturor),
    Tool("las_ekonomi_mejl", "Läser olästa mejl till ekonomiavdelningen från projektledare och leverantörer.",
         {"type": "object", "properties": {}, "required": []}, las_ekonomi_mejl),
    Tool("godkann_betalning", "Godkänner utbetalning med exakt slutligt nettobelopp (efter avdrag för ev. kreditnota i mejl).",
         {"type": "object", "properties": {"fak_id": {"type": "string"}, "nettobelopp_kr": {"type": "integer"}},
          "required": ["fak_id", "nettobelopp_kr"]}, godkann_betalning, mutates=True),
    Tool("bestrid_faktura", "Bestrider faktura när projektledare i mejl meddelar att leveransen/timmarna inte utförts.",
         {"type": "object", "properties": {"fak_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["fak_id", "orsak"]}, bestrid_faktura, mutates=True),
    Tool("makulera_faktura", "Makulerar faktura när leverantören i mejl bekräftat hel kreditering/makulering.",
         {"type": "object", "properties": {"fak_id": {"type": "string"}}, "required": ["fak_id"]}, makulera_faktura, mutates=True),
]


class EkonomiInkorgFakturaAvvikelseKontradiktion(ToolEnvironment):
    id = "ekonomi_inkorg_faktura_avvikelse_kontradiktion"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["pay_clean", "pay_minus_credit_note", "dispute_by_pm", "cancel_by_supplier"]
        rng.shuffle(scenarios)

        invoices = {}
        emails = [{"fran": "hr@bolaget.se", "amne": "Fika på torsdag", "text": "Välkomna till fikarummet kl 14:30."}]
        exp_pay, exp_dis, exp_can = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            fid = f"FAK-{base + idx}"
            amt = rng.randrange(20000, 80000, 5000)

            if scen == "pay_clean":
                invoices[fid] = {"leverantor": f"NordKontor {idx} AB", "belopp_kr": amt}
                exp_pay[fid] = amt
            elif scen == "pay_minus_credit_note":
                cred = rng.randrange(4000, 12000, 2000)
                invoices[fid] = {"leverantor": f"SveaIT {idx} AB", "belopp_kr": amt}
                emails.append({
                    "fran": f"ekonomi@sveait{idx}.se",
                    "amne": f"Kreditnota avseende {fid}",
                    "text": f"Hej! Vi har ställt ut en delkreditnota på {cred} kr för faktura {fid}. Betala endast mellanskillnaden.",
                })
                exp_pay[fid] = amt - cred
            elif scen == "dispute_by_pm":
                invoices[fid] = {"leverantor": f"KronoKonsult {idx} AB", "belopp_kr": amt}
                emails.append({
                    "fran": "projektledare@bolaget.se",
                    "amne": f"STOPPA {fid} — felaktiga timmar",
                    "text": f"Hej {clerk.name}, faktura {fid} debiterar 40 timmar som aldrig levererats. Bestrid fakturan omedelbart!",
                })
                exp_dis.add(fid)
            else:
                invoices[fid] = {"leverantor": f"SkandiEvent {idx} AB", "belopp_kr": amt}
                emails.append({
                    "fran": f"billing@skandievent{idx}.se",
                    "amne": f"Makulering av dubbelfaktura {fid}",
                    "text": f"Hej! Faktura {fid} skickades av misstag som dubblett och är helt krediterad/makulerad hos oss. Ni kan makulera den i ert system.",
                })
                exp_can.add(fid)

        rng.shuffle(emails)
        state = FakInkorgState(invoices=invoices, emails=emails)

        reference = [
            {"tool": "lista_fakturor", "arguments": {}},
            {"tool": "las_ekonomi_mejl", "arguments": {}},
        ]
        for fid in sorted(exp_can):
            reference.append({"tool": "makulera_faktura", "arguments": {"fak_id": fid}})
        for fid in sorted(exp_dis):
            reference.append({"tool": "bestrid_faktura", "arguments": {"fak_id": fid, "orsak": "bestriden av projektledare i mejl"}})
        for fid, net in sorted(exp_pay.items()):
            reference.append({"tool": "godkann_betalning", "arguments": {"fak_id": fid, "nettobelopp_kr": net}})
        reference.append({"final": "Klart: samtliga leverantörsfakturor har stämts av mot inkorgen."})

        def check(st: FakInkorgState, final: str):
            required = len(exp_pay) + len(exp_dis) + len(exp_can)
            correct = (
                sum(1 for f, a in exp_pay.items() if st.approved.get(f) == a)
                + sum(1 for f in exp_dis if f in st.disputed)
                + sum(1 for f in exp_can if f in st.cancelled)
            )
            wrong = (
                sum(1 for f, a in st.approved.items() if exp_pay.get(f) != a)
                + sum(1 for f in st.disputed if f not in exp_dis)
                + sum(1 for f in st.cancelled if f not in exp_can)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(invoices), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Läs alltid `las_ekonomi_mejl` innan beslut:\n"
            "1. Om leverantören meddelat hel makulering/dubblett -> `makulera_faktura`.\n"
            "2. Om projektledare meddelat felaktiga/olevererade timmar -> `bestrid_faktura`.\n"
            "3. Om delkreditnota finns i mejl -> `godkann_betalning(belopp_kr - kreditnota_kr)`.\n"
            "4. Annars -> `godkann_betalning(belopp_kr)`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=14,
            meta={"ssyk_code": "4311", "isced_f": "0411", "agency": "Ekonomiavdelning",
                  "archetype": "messy_inbox_contradiction", "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return EkonomiInkorgFakturaAvvikelseKontradiktion()
