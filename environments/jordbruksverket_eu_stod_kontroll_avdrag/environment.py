"""Jordbruksverket: EU-gårdsstöd, satellitkontroll av areal och grundvillkorsavdrag (SSYK 2132, ISCED-F 0811).

Authentic Swedish Board of Agriculture (Jordbruksverket) CAP subsidy workflow:
- Lists SAM subsidy applications (`lista_sam_ansokningar`)
- Fetches satellite/field area inspection (`hamta_arealkontroll`: declared vs verified ha)
- Fetches cross-compliance (`hamta_grundvillkor`: 0%, 3%, or 15% deduction)
- Calculates exact net payout (kr) with over-declaration penalty rules (>3% and >2 ha -> double difference penalty; >20% -> 0 kr / avslag)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "SAM-utbetalningsbunt #{batch_no}, Jordbruksverket ({kommun}, {lan}), handläggare {clerk}: kontrollera och besluta om EU-gårdsstöd för {n} jordbruksföretag.",
    "Stödkontroll Jordbruksverket #{batch_no} ({clerk}): stäm av satellitkontrollerad areal mot deklarerad areal, tillämpa grundvillkorsavdrag och fastställ utbetalning.",
    "Handläggarlista Jordbruksverket ({clerk}, {kommun}): beräkna gårdsstöd (2 200 kr/ha), sanktionsavdrag vid överdeklaration och återkrav/avslag.",
]

RATE_KR_PER_HA = 2200


@dataclass
class JbvState:
    apps: dict
    areas: dict
    compliance: dict
    payouts: dict = field(default_factory=dict)       # sam_id -> kr
    comm_fl25: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_sam_ansokningar(state: JbvState):
    return [
        {
            "sam_id": sid,
            **a,
            "utbetalat_kr": state.payouts.get(sid),
            "kommunicerat_fl25": sid in state.comm_fl25,
            "avslag": sid in state.denied,
        }
        for sid, a in state.apps.items()
    ]


def hamta_arealkontroll(state: JbvState, sam_id: str):
    if sam_id not in state.areas:
        raise ToolError(f"okänt sam_id: {sam_id}")
    return {"sam_id": sam_id, **state.areas[sam_id]}


def hamta_grundvillkor(state: JbvState, sam_id: str):
    if sam_id not in state.compliance:
        raise ToolError(f"okänt sam_id: {sam_id}")
    return {"sam_id": sam_id, **state.compliance[sam_id]}


def besluta_utbetalning(state: JbvState, sam_id: str, belopp_kr: int):
    if sam_id not in state.apps:
        raise ToolError(f"okänt sam_id: {sam_id}")
    if belopp_kr <= 0:
        raise ToolError("belopp_kr måste vara positivt")
    state.payouts[sam_id] = int(belopp_kr)
    state.comm_fl25.discard(sam_id)
    state.denied.discard(sam_id)
    return {"status": "utbetalning_beslutad", "sam_id": sam_id, "belopp_kr": int(belopp_kr)}


def kommunicera_avdrag(state: JbvState, sam_id: str, orsak: str):
    if sam_id not in state.apps:
        raise ToolError(f"okänt sam_id: {sam_id}")
    state.comm_fl25.add(sam_id)
    state.payouts.pop(sam_id, None)
    state.denied.discard(sam_id)
    return {"status": "kommunicerat_fl25", "sam_id": sam_id, "orsak": orsak}


def avsla_stod_overdeklaration(state: JbvState, sam_id: str, orsak: str):
    if sam_id not in state.apps:
        raise ToolError(f"okänt sam_id: {sam_id}")
    state.denied.add(sam_id)
    state.payouts.pop(sam_id, None)
    state.comm_fl25.discard(sam_id)
    return {"status": "avslag", "sam_id": sam_id, "orsak": orsak}


TOOLS = [
    Tool("lista_sam_ansokningar", "Listar inkomna SAM-ansökningar med sam_id, lantbrukare och sökt areal (ha).",
         {"type": "object", "properties": {}, "required": []}, lista_sam_ansokningar),
    Tool("hamta_arealkontroll", "Hämtar satellit-/fältkontrollerad godkänd areal (ha) och eventuell obestridd avvikelse.",
         {"type": "object", "properties": {"sam_id": {"type": "string"}}, "required": ["sam_id"]}, hamta_arealkontroll),
    Tool("hamta_grundvillkor", "Hämtar eventuellt grundvillkorsavdrag i procent (0, 3 eller 15) samt om lantbrukaren redan yttrat sig.",
         {"type": "object", "properties": {"sam_id": {"type": "string"}}, "required": ["sam_id"]}, hamta_grundvillkor),
    Tool("besluta_utbetalning", "Beslutar exakt utbetalning (kr) efter eventuella areal- och grundvillkorsavdrag.",
         {"type": "object", "properties": {"sam_id": {"type": "string"}, "belopp_kr": {"type": "integer"}},
          "required": ["sam_id", "belopp_kr"]}, besluta_utbetalning, mutates=True),
    Tool("kommunicera_avdrag", "Kommunicerar planerat grundvillkorsavdrag (25 § FL) när lantbrukaren inte yttrat sig över anmärkningen.",
         {"type": "object", "properties": {"sam_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["sam_id", "orsak"]}, kommunicera_avdrag, mutates=True),
    Tool("avsla_stod_overdeklaration", "Avslår årets gårdsstöd (0 kr) vid grov överdeklaration (> 20 % av godkänd areal).",
         {"type": "object", "properties": {"sam_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["sam_id", "orsak"]}, avsla_stod_overdeklaration, mutates=True),
]


class JordbruksverketEuStodKontrollAvdrag(ToolEnvironment):
    id = "jordbruksverket_eu_stod_kontroll_avdrag"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["clean_payout", "area_penalty_payout", "comm_unheard_gv", "deny_severe_over"]
        rng.shuffle(scenarios)

        apps, areas, compliance = {}, {}, {}
        exp_pay, exp_comm, exp_deny = {}, set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            sid = f"SAM-{base + idx}"
            farmer = sample_persona(rng, split=self._split)
            uuids.append(farmer.uuid)

            if scen == "clean_payout":
                ha = rng.randrange(40, 120, 10)
                apps[sid] = {"lantbrukare": farmer.name, "sokt_areal_ha": ha}
                areas[sid] = {"godkand_areal_ha": ha}
                compliance[sid] = {"grundvillkorsavdrag_pct": 0, "yttrande_inkommet": True}
                exp_pay[sid] = ha * RATE_KR_PER_HA
            elif scen == "area_penalty_payout":
                # Over-declared by >3% and >2 ha, but <=20% -> penalty = 2 * diff, plus 3% gv already heard
                verified = rng.randrange(50, 100, 10)
                diff = rng.choice([4, 5, 6])  # 4-12% over-declaration
                declared = verified + diff
                gv_pct = rng.choice([0, 3])
                eff_ha = max(0, verified - 2 * diff)
                payout = round(eff_ha * RATE_KR_PER_HA * (100 - gv_pct) / 100)
                apps[sid] = {"lantbrukare": farmer.name, "sokt_areal_ha": declared}
                areas[sid] = {"godkand_areal_ha": verified}
                compliance[sid] = {"grundvillkorsavdrag_pct": gv_pct, "yttrande_inkommet": True}
                exp_pay[sid] = payout
            elif scen == "comm_unheard_gv":
                ha = rng.randrange(50, 110, 10)
                apps[sid] = {"lantbrukare": farmer.name, "sokt_areal_ha": ha}
                areas[sid] = {"godkand_areal_ha": ha}
                compliance[sid] = {"grundvillkorsavdrag_pct": rng.choice([3, 15]), "yttrande_inkommet": False}
                exp_comm.add(sid)
            else:
                verified = rng.randrange(40, 80, 10)
                declared = verified + round(verified * rng.uniform(0.25, 0.35))
                apps[sid] = {"lantbrukare": farmer.name, "sokt_areal_ha": declared}
                areas[sid] = {"godkand_areal_ha": verified}
                compliance[sid] = {"grundvillkorsavdrag_pct": 0, "yttrande_inkommet": True}
                exp_deny.add(sid)

        state = JbvState(apps=apps, areas=areas, compliance=compliance)

        reference = [{"tool": "lista_sam_ansokningar", "arguments": {}}]
        for sid in sorted(apps):
            reference.append({"tool": "hamta_arealkontroll", "arguments": {"sam_id": sid}})
            reference.append({"tool": "hamta_grundvillkor", "arguments": {"sam_id": sid}})
        for sid in sorted(exp_deny):
            reference.append({"tool": "avsla_stod_overdeklaration", "arguments": {"sam_id": sid, "orsak": "överdeklaration > 20 % av godkänd areal"}})
        for sid in sorted(exp_comm):
            reference.append({"tool": "kommunicera_avdrag", "arguments": {"sam_id": sid, "orsak": "grundvillkorsavdrag ej kommunicerat enligt 25 § FL"}})
        for sid, amt in sorted(exp_pay.items()):
            reference.append({"tool": "besluta_utbetalning", "arguments": {"sam_id": sid, "belopp_kr": amt}})
        reference.append({"final": "Klart: samtliga SAM-ansökningar har kontrollerats och beslutats."})

        def check(st: JbvState, final: str):
            required = len(exp_pay) + len(exp_comm) + len(exp_deny)
            correct = (
                sum(1 for s, a in exp_pay.items() if st.payouts.get(s) == a)
                + sum(1 for s in exp_comm if s in st.comm_fl25)
                + sum(1 for s in exp_deny if s in st.denied)
            )
            wrong = (
                sum(1 for s, a in st.payouts.items() if exp_pay.get(s) != a)
                + sum(1 for s in st.comm_fl25 if s not in exp_comm)
                + sum(1 for s in st.denied if s not in exp_deny)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje SAM-ansökan i prioritetsordning:\n"
            "1. **Grov överdeklaration** (`avsla_stod_overdeklaration`): om `diff = sokt_areal_ha - godkand_areal_ha` och `diff / godkand_areal_ha > 0.20`.\n"
            "2. **Kommunicera grundvillkorsavdrag** (`kommunicera_avdrag`): om `grundvillkorsavdrag_pct > 0` och `yttrande_inkommet == false`.\n"
            "3. **Beräkna utbetalning** (`besluta_utbetalning`):\n"
            "   - Om `diff > 2` och `diff / godkand_areal_ha > 0.03`: `effektiv_ha = max(0, godkand_areal_ha - 2 * diff)`, annars `effektiv_ha = godkand_areal_ha`.\n"
            "   - `belopp_kr = round(effektiv_ha × 2200 × (100 - grundvillkorsavdrag_pct) / 100)`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2132", "isced_f": "0811", "agency": "Jordbruksverket",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return JordbruksverketEuStodKontrollAvdrag()
