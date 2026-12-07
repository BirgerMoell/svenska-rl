"""Lantmäteriet: fastighetsbildning, avstyckning, detaljplan och servitut (SSYK 2165, ISCED-F 0731).

Authentic Swedish government agency workflow (Lantmäteriet):
Cross-references cadastral subdivision applications (`lista_forrattningar`, 3 kap. FBL)
against:
- Municipal detailed plan (`hamta_detaljplan`: min plot area m²)
- Road & utility access (`hamta_utfart_och_servitut`: direct road access vs easement needed)
- Mortgage/encumbrance register (`hamta_inteckningar`: whether mortgage bank consent is attached when encumbered)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Förrättningslista Lantmäteriet ({kommun}, {lan}), förrättningslantmätare {surv}, bunt #{batch_no}: pröva {n} avstyckningsärenden enligt 3 kap. FBL.",
    "Fastighetsbildning #{batch_no} (Lantmäteriet, {surv}, {kommun}): kontrollera minsta tomtstorlek i detaljplan, utfart/servitut och inteckningshavares medgivande.",
    "Lantmäteriförrättning ({surv}, {kommun}): besluta om avstyckning, servitutsbildning, komplettering av bankmedgivande eller avslag vid planstridighet.",
]


@dataclass
class LmState:
    cases: dict
    plans: dict
    access: dict
    mortgages: dict
    granted: set = field(default_factory=set)
    easement_grant: set = field(default_factory=set)
    bank_req: set = field(default_factory=set)
    denied_plan: set = field(default_factory=set)


def lista_forrattningar(state: LmState):
    return [
        {
            "arende_id": aid,
            **c,
            "beviljad": aid in state.granted,
            "beviljad_med_servitut": aid in state.easement_grant,
            "bankmedgivande_begart": aid in state.bank_req,
            "avslag_plan": aid in state.denied_plan,
        }
        for aid, c in state.cases.items()
    ]


def hamta_detaljplan(state: LmState, arende_id: str):
    if arende_id not in state.plans:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.plans[arende_id]}


def hamta_utfart_och_servitut(state: LmState, arende_id: str):
    if arende_id not in state.access:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.access[arende_id]}


def hamta_inteckningar(state: LmState, arende_id: str):
    if arende_id not in state.mortgages:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.mortgages[arende_id]}


def bevilja_avstyckning(state: LmState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.granted.add(arende_id)
    state.easement_grant.discard(arende_id)
    state.bank_req.discard(arende_id)
    state.denied_plan.discard(arende_id)
    return {"status": "beviljad", "arende_id": arende_id}


def bilda_servitut_och_bevilja(state: LmState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.easement_grant.add(arende_id)
    state.granted.discard(arende_id)
    state.bank_req.discard(arende_id)
    state.denied_plan.discard(arende_id)
    return {"status": "beviljad_med_servitut", "arende_id": arende_id}


def begar_bankmedgivande(state: LmState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.bank_req.add(arende_id)
    state.granted.discard(arende_id)
    state.easement_grant.discard(arende_id)
    state.denied_plan.discard(arende_id)
    return {"status": "bankmedgivande_begart", "arende_id": arende_id}


def avsla_planstridig(state: LmState, arende_id: str, orsak: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied_plan.add(arende_id)
    state.granted.discard(arende_id)
    state.easement_grant.discard(arende_id)
    state.bank_req.discard(arende_id)
    return {"status": "avslag_planstridig", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_forrattningar", "Listar avstyckningsärenden med stamfastighet och föreslagen styckningslotts area (m²).",
         {"type": "object", "properties": {}, "required": []}, lista_forrattningar),
    Tool("hamta_detaljplan", "Hämtar minsta tillåtna tomtarea (`min_tomtarea_m2`) enligt gällande detaljplan.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_detaljplan),
    Tool("hamta_utfart_och_servitut", "Hämtar om styckningslotten har direkt anslutning till allmän väg (`direkt_utfart`) eller om vägservitut kan bildas över stamfastigheten.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_utfart_och_servitut),
    Tool("hamta_inteckningar", "Kontrollerar om stamfastigheten är intecknad (`har_inteckningar`) och om inteckningshavarens (bankens) medgivande bifogats.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_inteckningar),
    Tool("bevilja_avstyckning", "Beviljar avstyckning direkt när detaljplan, direkt utfart och ev. bankmedgivande är uppfyllda.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         bevilja_avstyckning, mutates=True),
    Tool("bilda_servitut_och_bevilja", "Bildar officialservitut för väg och beviljar avstyckning när direkt utfart saknas men servitut kan bildas.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         bilda_servitut_och_bevilja, mutates=True),
    Tool("begar_bankmedgivande", "Förelägger om medgivande från inteckningshavare (bank) innan avstyckning kan beslutas.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         begar_bankmedgivande, mutates=True),
    Tool("avsla_planstridig", "Avslår ansökan som strider mot detaljplanens minsta tomtarea (3 kap. 2 § FBL).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_planstridig, mutates=True),
]


class LantmaterietFastighetsbildningAvstyckning(ToolEnvironment):
    id = "lantmateriet_fastighetsbildning_avstyckning"

    def generate(self, rng):
        surv = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["grant_direct", "grant_easement", "need_bank", "deny_plan"]
        rng.shuffle(scenarios)

        cases, plans, access, mortgages = {}, {}, {}, {}
        exp_ok, exp_ease, exp_bank, exp_deny = set(), set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"LM-{base + idx}"
            prop = f"{surv.kommun} Björkby {rng.randint(1, 9)}:{rng.randint(10, 99)}"
            min_area = rng.choice([800, 1000, 1200])

            if scen == "grant_direct":
                cases[aid] = {"stamfastighet": prop, "lott_area_m2": min_area + rng.choice([100, 250, 400])}
                plans[aid] = {"min_tomtarea_m2": min_area}
                access[aid] = {"direkt_utfart": True, "servitut_mojligt": True}
                mortgages[aid] = {"har_inteckningar": False, "bankmedgivande_bifogat": False}
                exp_ok.add(aid)
            elif scen == "grant_easement":
                cases[aid] = {"stamfastighet": prop, "lott_area_m2": min_area + 200}
                plans[aid] = {"min_tomtarea_m2": min_area}
                access[aid] = {"direkt_utfart": False, "servitut_mojligt": True}
                mortgages[aid] = {"har_inteckningar": True, "bankmedgivande_bifogat": True}
                exp_ease.add(aid)
            elif scen == "need_bank":
                cases[aid] = {"stamfastighet": prop, "lott_area_m2": min_area + 150}
                plans[aid] = {"min_tomtarea_m2": min_area}
                access[aid] = {"direkt_utfart": True, "servitut_mojligt": True}
                mortgages[aid] = {"har_inteckningar": True, "bankmedgivande_bifogat": False}
                exp_bank.add(aid)
            else:
                cases[aid] = {"stamfastighet": prop, "lott_area_m2": min_area - rng.choice([150, 250, 350])}
                plans[aid] = {"min_tomtarea_m2": min_area}
                access[aid] = {"direkt_utfart": True, "servitut_mojligt": True}
                mortgages[aid] = {"har_inteckningar": False, "bankmedgivande_bifogat": False}
                exp_deny.add(aid)

        state = LmState(cases=cases, plans=plans, access=access, mortgages=mortgages)

        reference = [{"tool": "lista_forrattningar", "arguments": {}}]
        for aid in sorted(cases):
            reference.append({"tool": "hamta_detaljplan", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_utfart_och_servitut", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_inteckningar", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "bevilja_avstyckning", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_ease):
            reference.append({"tool": "bilda_servitut_och_bevilja", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_bank):
            reference.append({"tool": "begar_bankmedgivande", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_planstridig", "arguments": {"arende_id": aid, "orsak": "tomtarea understiger detaljplanens minimikrav"}})
        reference.append({"final": "Klart: samtliga avstyckningsärenden har prövats enligt 3 kap. FBL."})

        def check(st: LmState, final: str):
            required = len(exp_ok) + len(exp_ease) + len(exp_bank) + len(exp_deny)
            correct = (
                sum(1 for aid in exp_ok if aid in st.granted)
                + sum(1 for aid in exp_ease if aid in st.easement_grant)
                + sum(1 for aid in exp_bank if aid in st.bank_req)
                + sum(1 for aid in exp_deny if aid in st.denied_plan)
            )
            wrong = (
                sum(1 for aid in st.granted if aid not in exp_ok)
                + sum(1 for aid in st.easement_grant if aid not in exp_ease)
                + sum(1 for aid in st.bank_req if aid not in exp_bank)
                + sum(1 for aid in st.denied_plan if aid not in exp_deny)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=surv.kommun, lan=surv.lan, surv=surv.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje avstyckning i följande prioritetsordning:\n"
            "1. **Avslag planstridig** (`avsla_planstridig`): om `lott_area_m2 < min_tomtarea_m2`.\n"
            "2. **Begär bankmedgivande** (`begar_bankmedgivande`): om detaljplanen klaras, men `har_inteckningar == true` OCH `bankmedgivande_bifogat == false`.\n"
            "3. **Bilda servitut och bevilja** (`bilda_servitut_och_bevilja`): om 1–2 klaras, `direkt_utfart == false` och `servitut_mojligt == true`.\n"
            "4. **Bevilja direkt** (`bevilja_avstyckning`): om 1–2 klaras och `direkt_utfart == true`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "2165", "isced_f": "0731", "agency": "Lantmäteriet",
                  "persona_uuids": [surv.uuid], "level": "hard"},
        )


def create():
    return LantmaterietFastighetsbildningAvstyckning()
