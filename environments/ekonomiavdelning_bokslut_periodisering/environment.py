"""Ekonomiavdelning: månadsbokslut, periodisering av förutbetalda/upplupna poster och revisorsgranskning (SSYK 2411, ISCED-F 0411).

Authentic Swedish corporate accounting office workflow (BFL / K2 / K3):
- Lists open closing items (`lista_bokslutsposter`)
- Fetches invoice/contract period details (`hamta_avtalsperiod`)
- Checks CFO/auditor inbox notes (`hamta_revisorsnotering`: materiality threshold 5 000 kr!)
- Actions: `boka_forutbetald_kostnad` (1790), `boka_upplupen_kostnad` (2990), `lamna_ej_vasentlig`, `begar_underlag_leverantor`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Månadsbokslut #{batch_no} ({kommun}, {lan}), redovisningsekonom {clerk}: granska och periodisera {n} bokslutsposter enligt K3 och företagets väsentlighetsgräns (5 000 kr).",
    "Bokslutsavstämning #{batch_no} (Ekonomiavdelningen, {clerk}): beräkna exakt periodiseringsbelopp (kr) för förutbetalda och upplupna kostnader.",
    "Periodiseringslista #{batch_no} ({clerk}, {kommun}): boka konto 1790/2990, lämna oväsentliga poster (< 5 000 kr) eller begär saknat underlag.",
]


@dataclass
class BokslutState:
    items: dict
    periods: dict
    notes: dict
    prepaid: dict = field(default_factory=dict)     # post_id -> kr (1790)
    accrued: dict = field(default_factory=dict)     # post_id -> kr (2990)
    immaterial: set = field(default_factory=set)
    missing_doc: set = field(default_factory=set)


def lista_bokslutsposter(state: BokslutState):
    return [
        {
            "post_id": pid,
            **it,
            "bokad_1790_kr": state.prepaid.get(pid),
            "bokad_2990_kr": state.accrued.get(pid),
            "lamnad_ej_vasentlig": pid in state.immaterial,
            "underlag_begart": pid in state.missing_doc,
        }
        for pid, it in state.items.items()
    ]


def hamta_avtalsperiod(state: BokslutState, post_id: str):
    if post_id not in state.periods:
        raise ToolError(f"okänt post_id: {post_id}")
    return {"post_id": post_id, **state.periods[post_id]}


def hamta_revisorsnotering(state: BokslutState, post_id: str):
    if post_id not in state.notes:
        raise ToolError(f"okänt post_id: {post_id}")
    return {"post_id": post_id, **state.notes[post_id]}


def boka_forutbetald_kostnad(state: BokslutState, post_id: str, belopp_kr: int):
    if post_id not in state.items:
        raise ToolError(f"okänt post_id: {post_id}")
    if belopp_kr <= 0:
        raise ToolError("belopp_kr måste vara positivt")
    state.prepaid[post_id] = int(belopp_kr)
    state.accrued.pop(post_id, None)
    state.immaterial.discard(post_id)
    state.missing_doc.discard(post_id)
    return {"status": "bokad_1790", "post_id": post_id, "belopp_kr": int(belopp_kr)}


def boka_upplupen_kostnad(state: BokslutState, post_id: str, belopp_kr: int):
    if post_id not in state.items:
        raise ToolError(f"okänt post_id: {post_id}")
    if belopp_kr <= 0:
        raise ToolError("belopp_kr måste vara positivt")
    state.accrued[post_id] = int(belopp_kr)
    state.prepaid.pop(post_id, None)
    state.immaterial.discard(post_id)
    state.missing_doc.discard(post_id)
    return {"status": "bokad_2990", "post_id": post_id, "belopp_kr": int(belopp_kr)}


def lamna_ej_vasentlig(state: BokslutState, post_id: str):
    if post_id not in state.items:
        raise ToolError(f"okänt post_id: {post_id}")
    state.immaterial.add(post_id)
    state.prepaid.pop(post_id, None)
    state.accrued.pop(post_id, None)
    state.missing_doc.discard(post_id)
    return {"status": "lamnad_ej_vasentlig", "post_id": post_id}


def begar_underlag_leverantor(state: BokslutState, post_id: str, orsak: str):
    if post_id not in state.items:
        raise ToolError(f"okänt post_id: {post_id}")
    state.missing_doc.add(post_id)
    state.prepaid.pop(post_id, None)
    state.accrued.pop(post_id, None)
    state.immaterial.discard(post_id)
    return {"status": "underlag_begart", "post_id": post_id, "orsak": orsak}


TOOLS = [
    Tool("lista_bokslutsposter", "Listar bokslutsposter med post_id, leverantör, typ ('forutbetald' eller 'upplupen') och fakturerat/avtalat totalbelopp (exkl. moms, kr).",
         {"type": "object", "properties": {}, "required": []}, lista_bokslutsposter),
    Tool("hamta_avtalsperiod", "Hämtar totalt antal månader i avtalsperioden samt antal månader som ska periodiseras (tillkommande resp. förbrukade).",
         {"type": "object", "properties": {"post_id": {"type": "string"}}, "required": ["post_id"]}, hamta_avtalsperiod),
    Tool("hamta_revisorsnotering", "Hämtar status på verifikationsunderlag (underlag_verifierat: bool) och kommentar.",
         {"type": "object", "properties": {"post_id": {"type": "string"}}, "required": ["post_id"]}, hamta_revisorsnotering),
    Tool("boka_forutbetald_kostnad", "Bokför förutbetald kostnad på konto 1790 med exakt periodiseringsbelopp (kr).",
         {"type": "object", "properties": {"post_id": {"type": "string"}, "belopp_kr": {"type": "integer"}},
          "required": ["post_id", "belopp_kr"]}, boka_forutbetald_kostnad, mutates=True),
    Tool("boka_upplupen_kostnad", "Bokför upplupen kostnad på konto 2990 med exakt periodiseringsbelopp (kr).",
         {"type": "object", "properties": {"post_id": {"type": "string"}, "belopp_kr": {"type": "integer"}},
          "required": ["post_id", "belopp_kr"]}, boka_upplupen_kostnad, mutates=True),
    Tool("lamna_ej_vasentlig", "Lämnar posten operiodiserad när beräknat periodiseringsbelopp < 5 000 kr (väsentlighetsgräns).",
         {"type": "object", "properties": {"post_id": {"type": "string"}}, "required": ["post_id"]}, lamna_ej_vasentlig, mutates=True),
    Tool("begar_underlag_leverantor", "Begär in saknad faktura eller avtalsbilaga innan periodisering kan bokföras.",
         {"type": "object", "properties": {"post_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["post_id", "orsak"]}, begar_underlag_leverantor, mutates=True),
]


class EkonomiavdelningBokslutPeriodisering(ToolEnvironment):
    id = "ekonomiavdelning_bokslut_periodisering"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        vendors = ["NordicCloud AB", "SveaFastigheter AB", "KronoKonsult AB", "SkandiLicens AB"]
        rng.shuffle(vendors)

        scenarios = ["prepaid_1790", "accrued_2990", "below_materiality", "missing_doc"]
        rng.shuffle(scenarios)

        items, periods, notes = {}, {}, {}
        exp_pre, exp_acc, exp_imm, exp_miss = {}, {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            pid = f"BOK-{base + idx}"
            vendor = vendors[idx - 1]

            if scen == "prepaid_1790":
                total_m = 12
                rem_m = rng.choice([3, 5, 7, 9])
                monthly = rng.randrange(4000, 12000, 1000)
                total = monthly * total_m
                amt = monthly * rem_m
                items[pid] = {"leverantor": vendor, "typ": "forutbetald", "totalbelopp_exkl_moms_kr": total}
                periods[pid] = {"totalt_manader": total_m, "periodiseras_manader": rem_m}
                notes[pid] = {"underlag_verifierat": True, "kommentar": "Årsfaktura betald i förskott"}
                exp_pre[pid] = amt
            elif scen == "accrued_2990":
                total_m = rng.choice([3, 6])
                used_m = rng.randint(1, total_m - 1)
                monthly = rng.randrange(8000, 20000, 2000)
                total = monthly * total_m
                amt = monthly * used_m
                items[pid] = {"leverantor": vendor, "typ": "upplupen", "totalbelopp_exkl_moms_kr": total}
                periods[pid] = {"totalt_manader": total_m, "periodiseras_manader": used_m}
                notes[pid] = {"underlag_verifierat": True, "kommentar": "Levererad tjänst ej fakturerad"}
                exp_acc[pid] = amt
            elif scen == "below_materiality":
                total_m = 12
                rem_m = rng.choice([2, 3])
                monthly = rng.randrange(800, 1400, 200)  # rem_m * monthly <= 4200 < 5000
                total = monthly * total_m
                items[pid] = {"leverantor": vendor, "typ": "forutbetald", "totalbelopp_exkl_moms_kr": total}
                periods[pid] = {"totalt_manader": total_m, "periodiseras_manader": rem_m}
                notes[pid] = {"underlag_verifierat": True, "kommentar": "Småbelopp abonnemang"}
                exp_imm.add(pid)
            else:
                items[pid] = {"leverantor": vendor, "typ": "upplupen", "totalbelopp_exkl_moms_kr": rng.randrange(30000, 90000, 10000)}
                periods[pid] = {"totalt_manader": 6, "periodiseras_manader": 2}
                notes[pid] = {"underlag_verifierat": False, "kommentar": "Avtalsbilaga saknas i bokföringen"}
                exp_miss.add(pid)

        state = BokslutState(items=items, periods=periods, notes=notes)

        reference = [{"tool": "lista_bokslutsposter", "arguments": {}}]
        for pid in sorted(items):
            reference.append({"tool": "hamta_avtalsperiod", "arguments": {"post_id": pid}})
            reference.append({"tool": "hamta_revisorsnotering", "arguments": {"post_id": pid}})
        for pid in sorted(exp_miss):
            reference.append({"tool": "begar_underlag_leverantor", "arguments": {"post_id": pid, "orsak": "saknar verifierat verifikationsunderlag"}})
        for pid in sorted(exp_imm):
            reference.append({"tool": "lamna_ej_vasentlig", "arguments": {"post_id": pid}})
        for pid, amt in sorted(exp_pre.items()):
            reference.append({"tool": "boka_forutbetald_kostnad", "arguments": {"post_id": pid, "belopp_kr": amt}})
        for pid, amt in sorted(exp_acc.items()):
            reference.append({"tool": "boka_upplupen_kostnad", "arguments": {"post_id": pid, "belopp_kr": amt}})
        reference.append({"final": "Klart: månadsbokslutets periodiseringar är bokförda och avstämda."})

        def check(st: BokslutState, final: str):
            required = len(exp_pre) + len(exp_acc) + len(exp_imm) + len(exp_miss)
            correct = (
                sum(1 for p, a in exp_pre.items() if st.prepaid.get(p) == a)
                + sum(1 for p, a in exp_acc.items() if st.accrued.get(p) == a)
                + sum(1 for p in exp_imm if p in st.immaterial)
                + sum(1 for p in exp_miss if p in st.missing_doc)
            )
            wrong = (
                sum(1 for p, a in st.prepaid.items() if exp_pre.get(p) != a)
                + sum(1 for p, a in st.accrued.items() if exp_acc.get(p) != a)
                + sum(1 for p in st.immaterial if p not in exp_imm)
                + sum(1 for p in st.missing_doc if p not in exp_miss)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(items), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje bokslutspost i strikt ordning:\n"
            "1. **Saknat underlag** (`begar_underlag_leverantor`): om `underlag_verifierat == false`.\n"
            "2. **Beräkna periodiseringsbelopp**: `belopp_kr = round(totalbelopp_exkl_moms_kr × periodiseras_manader / totalt_manader)`.\n"
            "3. **Väsentlighetsgräns**: om `belopp_kr < 5000` -> `lamna_ej_vasentlig`.\n"
            "4. **Bokför periodisering** (om `belopp_kr >= 5000`):\n"
            "   - `typ == \"forutbetald\"` -> `boka_forutbetald_kostnad(belopp_kr)` (konto 1790).\n"
            "   - `typ == \"upplupen\"` -> `boka_upplupen_kostnad(belopp_kr)` (konto 2990).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2411", "isced_f": "0411", "agency": "Ekonomiavdelning",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return EkonomiavdelningBokslutPeriodisering()
