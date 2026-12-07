"""Speditionskontor: transportreklamation (NSAB 2015 / CMR), 7-dagarsfrist och viktbegränsning (SSYK 3331, ISCED-F 1041).

Authentic Swedish freight-forwarding / logistics claims workflow (NSAB 2015 / CMR):
- Lists cargo-damage claims (`lista_transportskador`)
- Fetches shipment & CMR/NSAB notice timing (`hamta_fraktsedel`: dold_skada_dagar <= 7, bruttovikt_kg, varuvarde_kr)
- Checks Incoterms & gross-negligence flag (`hamta_incoterms_kontroll`: speditor_ansvarig: bool)
- Actions: `betala_cmr_ersattning` (capped at 120 kr/kg ≈ 8.33 SDR/kg!), `avvisa_for_sent_nsab`, `avvisa_ej_speditoransvar`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Skadekön Spedition #{batch_no} ({kommun}, {lan}), skadehandläggare {clerk}: reglera {n} transportskador enligt NSAB 2015 / CMR (max 120 kr/kg).",
    "CMR-granskning #{batch_no} (Speditionskontoret, {clerk}): kontrollera 7-dagars reklameringsfrist för dold skada, Incoterms-ansvar och viktbegränsning (120 kr/kg).",
    "Reklamationslista Spedition ({clerk}, {kommun}): beräkna exakt ersättning (`min(varuvarde_kr, bruttovikt_kg × 120)`), eller avvisa enligt NSAB 2015.",
]

CMR_CAP_KR_PER_KG = 120


@dataclass
class SpedState:
    claims: dict
    waybills: dict
    inco: dict
    paid: dict = field(default_factory=dict)       # skada_id -> kr
    too_late: set = field(default_factory=set)
    no_liab: set = field(default_factory=set)


def lista_transportskador(state: SpedState):
    return [
        {
            "skada_id": sid,
            **c,
            "utbetald_kr": state.paid.get(sid),
            "avvisad_for_sent": sid in state.too_late,
            "avvisad_ej_ansvar": sid in state.no_liab,
        }
        for sid, c in state.claims.items()
    ]


def hamta_fraktsedel(state: SpedState, skada_id: str):
    if skada_id not in state.waybills:
        raise ToolError(f"okänt skada_id: {skada_id}")
    return {"skada_id": skada_id, **state.waybills[skada_id]}


def hamta_incoterms_kontroll(state: SpedState, skada_id: str):
    if skada_id not in state.inco:
        raise ToolError(f"okänt skada_id: {skada_id}")
    return {"skada_id": skada_id, **state.inco[skada_id]}


def betala_cmr_ersattning(state: SpedState, skada_id: str, belopp_kr: int):
    if skada_id not in state.claims:
        raise ToolError(f"okänt skada_id: {skada_id}")
    if belopp_kr <= 0:
        raise ToolError("belopp_kr måste vara positivt")
    state.paid[skada_id] = int(belopp_kr)
    state.too_late.discard(skada_id)
    state.no_liab.discard(skada_id)
    return {"status": "utbetald_cmr", "skada_id": skada_id, "belopp_kr": int(belopp_kr)}


def avvisa_for_sent_nsab(state: SpedState, skada_id: str):
    if skada_id not in state.claims:
        raise ToolError(f"okänt skada_id: {skada_id}")
    state.too_late.add(skada_id)
    state.paid.pop(skada_id, None)
    state.no_liab.discard(skada_id)
    return {"status": "avvisad_for_sent", "skada_id": skada_id}


def avvisa_ej_speditoransvar(state: SpedState, skada_id: str):
    if skada_id not in state.claims:
        raise ToolError(f"okänt skada_id: {skada_id}")
    state.no_liab.add(skada_id)
    state.paid.pop(skada_id, None)
    state.too_late.discard(skada_id)
    return {"status": "avvisad_ej_ansvar", "skada_id": skada_id}


TOOLS = [
    Tool("lista_transportskador", "Listar inkomna transportskador med skada_id, kund och rutt.",
         {"type": "object", "properties": {}, "required": []}, lista_transportskador),
    Tool("hamta_fraktsedel", "Hämtar dagar från mottagande till reklamation av dold skada (reklamerad_efter_dagar; max 7 dagar), bruttovikt_kg och varuvarde_kr.",
         {"type": "object", "properties": {"skada_id": {"type": "string"}}, "required": ["skada_id"]}, hamta_fraktsedel),
    Tool("hamta_incoterms_kontroll", "Kontrollerar om skadan inträffat under speditörens ansvarsperiod enligt Incoterms (speditor_ansvarig: bool).",
         {"type": "object", "properties": {"skada_id": {"type": "string"}}, "required": ["skada_id"]}, hamta_incoterms_kontroll),
    Tool("betala_cmr_ersattning", "Betalar ut CMR/NSAB-ersättning (`min(varuvarde_kr, bruttovikt_kg × 120)`).",
         {"type": "object", "properties": {"skada_id": {"type": "string"}, "belopp_kr": {"type": "integer"}},
          "required": ["skada_id", "belopp_kr"]}, betala_cmr_ersattning, mutates=True),
    Tool("avvisa_for_sent_nsab", "Avvisar dold transportskada som reklamerats efter > 7 dagar enligt NSAB 2015 / CMR.",
         {"type": "object", "properties": {"skada_id": {"type": "string"}}, "required": ["skada_id"]}, avvisa_for_sent_nsab, mutates=True),
    Tool("avvisa_ej_speditoransvar", "Avvisar kravet när risken enligt Incoterms inte legat på speditören.",
         {"type": "object", "properties": {"skada_id": {"type": "string"}}, "required": ["skada_id"]}, avvisa_ej_speditoransvar, mutates=True),
]


class LogistikSpeditionIncotermsReklamation(ToolEnvironment):
    id = "logistik_spedition_incoterms_reklamation"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["pay_full_under_cap", "pay_capped_by_weight", "reject_late_7d", "reject_incoterms"]
        rng.shuffle(scenarios)

        claims, waybills, inco = {}, {}, {}
        exp_pay, exp_late, exp_no = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            sid = f"CMR-{base + idx}"
            claims[sid] = {"kund": f"NordExport {idx} AB", "rutt": "Göteborg–Hamburg"}

            if scen == "pay_full_under_cap":
                kg = rng.randrange(200, 500, 50)
                val = rng.randrange(12000, 20000, 2000)  # < kg * 120
                waybills[sid] = {"reklamerad_efter_dagar": rng.randint(1, 5), "bruttovikt_kg": kg, "varuvarde_kr": val}
                inco[sid] = {"speditor_ansvarig": True}
                exp_pay[sid] = val
            elif scen == "pay_capped_by_weight":
                kg = rng.randrange(50, 200, 25)
                cap = kg * CMR_CAP_KR_PER_KG
                val = cap + rng.randrange(15000, 45000, 5000)  # > kg * 120 -> capped!
                waybills[sid] = {"reklamerad_efter_dagar": rng.randint(1, 6), "bruttovikt_kg": kg, "varuvarde_kr": val}
                inco[sid] = {"speditor_ansvarig": True}
                exp_pay[sid] = cap
            elif scen == "reject_late_7d":
                waybills[sid] = {"reklamerad_efter_dagar": rng.randint(9, 18), "bruttovikt_kg": 150, "varuvarde_kr": 25000}
                inco[sid] = {"speditor_ansvarig": True}
                exp_late.add(sid)
            else:
                waybills[sid] = {"reklamerad_efter_dagar": 2, "bruttovikt_kg": 300, "varuvarde_kr": 40000}
                inco[sid] = {"speditor_ansvarig": False}
                exp_no.add(sid)

        state = SpedState(claims=claims, waybills=waybills, inco=inco)

        reference = [{"tool": "lista_transportskador", "arguments": {}}]
        for sid in sorted(claims):
            reference.append({"tool": "hamta_fraktsedel", "arguments": {"skada_id": sid}})
            reference.append({"tool": "hamta_incoterms_kontroll", "arguments": {"skada_id": sid}})
        for sid in sorted(exp_no):
            reference.append({"tool": "avvisa_ej_speditoransvar", "arguments": {"skada_id": sid}})
        for sid in sorted(exp_late):
            reference.append({"tool": "avvisa_for_sent_nsab", "arguments": {"skada_id": sid}})
        for sid, amt in sorted(exp_pay.items()):
            reference.append({"tool": "betala_cmr_ersattning", "arguments": {"skada_id": sid, "belopp_kr": amt}})
        reference.append({"final": "Klart: samtliga transportskador har reglerats enligt NSAB 2015 / CMR."})

        def check(st: SpedState, final: str):
            required = len(exp_pay) + len(exp_late) + len(exp_no)
            correct = (
                sum(1 for s, a in exp_pay.items() if st.paid.get(s) == a)
                + sum(1 for s in exp_late if s in st.too_late)
                + sum(1 for s in exp_no if s in st.no_liab)
            )
            wrong = (
                sum(1 for s, a in st.paid.items() if exp_pay.get(s) != a)
                + sum(1 for s in st.too_late if s not in exp_late)
                + sum(1 for s in st.no_liab if s not in exp_no)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(claims), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje transportskada i strikt prioritetsordning:\n"
            "1. **Ej speditörsansvar** (`avvisa_ej_speditoransvar`): om `speditor_ansvarig == false`.\n"
            "2. **För sent reklamerat** (`avvisa_for_sent_nsab`): om `reklamerad_efter_dagar > 7`.\n"
            "3. **Utbetala CMR-ersättning** (`betala_cmr_ersattning`): `belopp_kr = min(varuvarde_kr, bruttovikt_kg × 120)`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3331", "isced_f": "1041", "agency": "Speditionskontor",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return LogistikSpeditionIncotermsReklamation()
