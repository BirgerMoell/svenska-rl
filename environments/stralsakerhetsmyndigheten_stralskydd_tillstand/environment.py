"""Strålsäkerhetsmyndigheten (SSM): strålskyddstillstånd, dosgräns (20 mSv/år) och driftsstopp (SSYK 2111, ISCED-F 0533).

Authentic Swedish Radiation Safety Authority (SSM) supervision & licensing workflow:
- Lists radiation-activity facilities (`lista_stralskyddsarenden`)
- Fetches occupational dosimetry register (`hamta_dosregister`: max annual effective dose > 20 mSv -> stop!)
- Fetches radiation-protection expert & source control (`hamta_stralskyddsexpert`)
- Actions: `omedelbart_driftsstopp`, `begar_komplettering_ssm`, `godkann_tillstand`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Strålskyddstillsyn #{batch_no}, SSM ({kommun}, {lan}), inspektör {clerk}: pröva {n} verksamheter med joniserande strålning enligt strålskyddslagen (2018:396).",
    "Dos- och tillståndsgranskning #{batch_no} (Strålsäkerhetsmyndigheten, {clerk}): kontrollera 20 mSv-årsdosgräns, strålskyddsexpert och läcktest av slutna strålkällor.",
    "Handläggarlista SSM ({clerk}, {kommun}): beordra omedelbart driftsstopp vid dosöverskridande/läckage, begär komplettering eller godkänn tillstånd.",
]


@dataclass
class SsmState:
    cases: dict
    dosimetry: dict
    expert: dict
    stopped: set = field(default_factory=set)
    comp_req: set = field(default_factory=set)
    approved: set = field(default_factory=set)


def lista_stralskyddsarenden(state: SsmState):
    return [
        {
            "arende_id": aid,
            **c,
            "driftsstopp": aid in state.stopped,
            "komplettering_begard": aid in state.comp_req,
            "tillstand_godkant": aid in state.approved,
        }
        for aid, c in state.cases.items()
    ]


def hamta_dosregister(state: SsmState, arende_id: str):
    if arende_id not in state.dosimetry:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.dosimetry[arende_id]}


def hamta_stralskyddsexpert(state: SsmState, arende_id: str):
    if arende_id not in state.expert:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.expert[arende_id]}


def omedelbart_driftsstopp(state: SsmState, arende_id: str, orsak: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.stopped.add(arende_id)
    state.comp_req.discard(arende_id)
    state.approved.discard(arende_id)
    return {"status": "driftsstopp", "arende_id": arende_id, "orsak": orsak}


def begar_komplettering_ssm(state: SsmState, arende_id: str, handling: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.comp_req.add(arende_id)
    state.stopped.discard(arende_id)
    state.approved.discard(arende_id)
    return {"status": "komplettering_begard", "arende_id": arende_id, "handling": handling}


def godkann_tillstand(state: SsmState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.approved.add(arende_id)
    state.stopped.discard(arende_id)
    state.comp_req.discard(arende_id)
    return {"status": "tillstand_godkant", "arende_id": arende_id}


TOOLS = [
    Tool("lista_stralskyddsarenden", "Listar strålskyddsärenden med arende_id, verksamhetstyp och anläggning.",
         {"type": "object", "properties": {}, "required": []}, lista_stralskyddsarenden),
    Tool("hamta_dosregister", "Hämtar högsta uppmätta årsdos för arbetstagare (max_arsdos_msv, gräns 20 mSv/år) samt om läckage konstaterats (lackage_stralkalla: bool).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_dosregister),
    Tool("hamta_stralskyddsexpert", "Kontrollerar om verksamheten har godkänd strålskyddsexpert (expert_godkand: bool) och aktuell kalibrering (kalibrering_ok: bool).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_stralskyddsexpert),
    Tool("omedelbart_driftsstopp", "Beordrar omedelbart driftsstopp vid dosöverskridande (> 20 mSv/år) eller läckande strålkälla.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, omedelbart_driftsstopp, mutates=True),
    Tool("begar_komplettering_ssm", "Begär komplettering när strålskyddsexpert eller kalibreringsintyg saknas.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "handling": {"type": "string"}},
          "required": ["arende_id", "handling"]}, begar_komplettering_ssm, mutates=True),
    Tool("godkann_tillstand", "Godkänner tillstånd för verksamhet med joniserande strålning.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, godkann_tillstand, mutates=True),
]


class StralsakerhetsmyndighetenStralskyddTillstand(ToolEnvironment):
    id = "stralsakerhetsmyndigheten_stralskydd_tillstand"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["dose_over_20_stop", "leak_stop", "missing_expert_comp", "clean_approve"]
        rng.shuffle(scenarios)

        cases, dosimetry, expert = {}, {}, {}
        exp_stop, exp_comp, exp_app = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"SSM-{base + idx}"
            if scen == "dose_over_20_stop":
                cases[aid] = {"verksamhet": "Industriell radiografi", "anlaggning": f"Svetskontroll {idx}"}
                dosimetry[aid] = {"max_arsdos_msv": round(rng.uniform(22.5, 34.0), 1), "lackage_stralkalla": False}
                expert[aid] = {"expert_godkand": True, "kalibrering_ok": True}
                exp_stop.add(aid)
            elif scen == "leak_stop":
                cases[aid] = {"verksamhet": "Nivåmätare sluten källa", "anlaggning": f"Pappersbruk {idx}"}
                dosimetry[aid] = {"max_arsdos_msv": 3.2, "lackage_stralkalla": True}
                expert[aid] = {"expert_godkand": True, "kalibrering_ok": True}
                exp_stop.add(aid)
            elif scen == "missing_expert_comp":
                cases[aid] = {"verksamhet": "Sjukhusröntgen / DT", "anlaggning": f"Klinik {idx}"}
                dosimetry[aid] = {"max_arsdos_msv": round(rng.uniform(1.0, 6.0), 1), "lackage_stralkalla": False}
                expert[aid] = {"expert_godkand": False, "kalibrering_ok": True}
                exp_comp.add(aid)
            else:
                cases[aid] = {"verksamhet": "Tandvårdsröntgen CBCT", "anlaggning": f"Tandklinik {idx}"}
                dosimetry[aid] = {"max_arsdos_msv": round(rng.uniform(0.5, 4.5), 1), "lackage_stralkalla": False}
                expert[aid] = {"expert_godkand": True, "kalibrering_ok": True}
                exp_app.add(aid)

        state = SsmState(cases=cases, dosimetry=dosimetry, expert=expert)

        reference = [{"tool": "lista_stralskyddsarenden", "arguments": {}}]
        for aid in sorted(cases):
            reference.append({"tool": "hamta_dosregister", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_stralskyddsexpert", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_stop):
            reference.append({"tool": "omedelbart_driftsstopp", "arguments": {"arende_id": aid, "orsak": "årsdos > 20 mSv eller läckande strålkälla"}})
        for aid in sorted(exp_comp):
            reference.append({"tool": "begar_komplettering_ssm", "arguments": {"arende_id": aid, "handling": "intyg strålskyddsexpert/kalibrering"}})
        for aid in sorted(exp_app):
            reference.append({"tool": "godkann_tillstand", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: samtliga strålskyddsärenden vid SSM har handlagts."})

        def check(st: SsmState, final: str):
            required = len(exp_stop) + len(exp_comp) + len(exp_app)
            correct = (
                sum(1 for a in exp_stop if a in st.stopped)
                + sum(1 for a in exp_comp if a in st.comp_req)
                + sum(1 for a in exp_app if a in st.approved)
            )
            wrong = (
                sum(1 for a in st.stopped if a not in exp_stop)
                + sum(1 for a in st.comp_req if a not in exp_comp)
                + sum(1 for a in st.approved if a not in exp_app)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje ärende i strikt prioritetsordning:\n"
            "1. **Omedelbart driftsstopp** (`omedelbart_driftsstopp`): om `max_arsdos_msv > 20.0` ELLER `lackage_stralkalla == true`.\n"
            "2. **Begär komplettering** (`begar_komplettering_ssm`): om `expert_godkand == false` ELLER `kalibrering_ok == false`.\n"
            "3. **Godkänn tillstånd** (`godkann_tillstand`): för övriga verksamheter.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2111", "isced_f": "0533", "agency": "Strålsäkerhetsmyndigheten",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return StralsakerhetsmyndighetenStralskyddTillstand()
