"""Tandvårdstriage: akuttid, specialistremiss och ordinarie bokning (SSYK 2260, ISCED-F 0911).

Grounded in `task_catalogue` blueprint `2260-02` (Tandläkare: "Prioritera patienter
utifrån kliniska symtom, boka akuttider och skriva remiss till specialisttandvård")
+ `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona


@dataclass
class DentalState:
    patients: dict
    actions: dict = field(default_factory=dict)  # patient_id -> action


def lista_patienter(state: DentalState):
    return [
        {"patient_id": pid, **p, "beslut": state.actions.get(pid)}
        for pid, p in state.patients.items()
    ]


def boka_akuttid(state: DentalState, patient_id: str):
    if patient_id not in state.patients:
        raise ToolError(f"patient_id {patient_id} finns inte")
    state.actions[patient_id] = "akut"
    return {"status": "akut_bokad", "patient_id": patient_id}


def skicka_specialistremiss(state: DentalState, patient_id: str):
    if patient_id not in state.patients:
        raise ToolError(f"patient_id {patient_id} finns inte")
    state.actions[patient_id] = "remiss"
    return {"status": "remiss_skickad", "patient_id": patient_id}


def boka_ordinarie(state: DentalState, patient_id: str):
    if patient_id not in state.patients:
        raise ToolError(f"patient_id {patient_id} finns inte")
    state.actions[patient_id] = "ordinarie"
    return {"status": "ordinarie_bokad", "patient_id": patient_id}


TOOLS = [
    Tool("lista_patienter", "Listar inkomna tandvårdsärenden med symtom (svullnad/feber, akut trauma, smärta VAS 0-10, remissindikation).",
         {"type": "object", "properties": {}, "required": []}, lista_patienter),
    Tool("boka_akuttid", "Bokar akuttid samma dag för patient med akuta besvär.",
         {"type": "object", "properties": {"patient_id": {"type": "string"}}, "required": ["patient_id"]},
         boka_akuttid, mutates=True),
    Tool("skicka_specialistremiss", "Skickar remiss till käkkirurgi/endodonti för planerad specialistbedömning.",
         {"type": "object", "properties": {"patient_id": {"type": "string"}}, "required": ["patient_id"]},
         skicka_specialistremiss, mutates=True),
    Tool("boka_ordinarie", "Bokar ordinarie undersökningstid inom allmäntandvården.",
         {"type": "object", "properties": {"patient_id": {"type": "string"}}, "required": ["patient_id"]},
         boka_ordinarie, mutates=True),
]


class TandlakareRemissAkutBokning(ToolEnvironment):
    id = "tandlakare_remiss_akut_bokning"

    def generate(self, rng):
        dentist = sample_persona(rng, split=self._split, employed_only=True)
        scenarios = ["akut_svullnad", "akut_vas", "remiss", "ordinarie", rng.choice(["akut_trauma", "remiss", "ordinarie"])]
        rng.shuffle(scenarios)
        base = rng.randint(200, 890)
        patients, expected = {}, {}

        for idx, scen in enumerate(scenarios, 1):
            pid = f"TDL-{base + idx}"
            pat = sample_persona(rng, split=self._split)
            if scen == "akut_svullnad":
                patients[pid] = {"patient": pat.name, "svullnad_eller_feber": True, "tandtrauma": False, "smarta_vas": rng.randint(4, 9), "specialistbehov": False}
                expected[pid] = "akut"
            elif scen == "akut_trauma":
                patients[pid] = {"patient": pat.name, "svullnad_eller_feber": False, "tandtrauma": True, "smarta_vas": rng.randint(3, 8), "specialistbehov": True}
                expected[pid] = "akut"
            elif scen == "akut_vas":
                patients[pid] = {"patient": pat.name, "svullnad_eller_feber": False, "tandtrauma": False, "smarta_vas": rng.randint(7, 10), "specialistbehov": False}
                expected[pid] = "akut"
            elif scen == "remiss":
                patients[pid] = {"patient": pat.name, "svullnad_eller_feber": False, "tandtrauma": False, "smarta_vas": rng.randint(0, 5), "specialistbehov": True}
                expected[pid] = "remiss"
            else:
                patients[pid] = {"patient": pat.name, "svullnad_eller_feber": False, "tandtrauma": False, "smarta_vas": rng.randint(0, 4), "specialistbehov": False}
                expected[pid] = "ordinarie"

        state = DentalState(patients=patients)
        reference = [{"tool": "lista_patienter", "arguments": {}}]
        tool_map = {"akut": "boka_akuttid", "remiss": "skicka_specialistremiss", "ordinarie": "boka_ordinarie"}
        for pid, act in sorted(expected.items()):
            reference.append({"tool": tool_map[act], "arguments": {"patient_id": pid}})
        reference.append({"final": "Klart: alla inkomna tandvårdsärenden är triagerade och bokade."})

        def check(st: DentalState, final: str):
            required = len(expected)
            correct = sum(1 for pid, act in expected.items() if st.actions.get(pid) == act)
            wrong = sum(1 for pid, act in st.actions.items() if expected.get(pid) != act)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som tandläkare ({dentist.name}) på Folktandvården i {dentist.kommun} ({dentist.lan}). "
            "Triagera varje inkommet patientärende enligt klinikens prioriteringsordning:\n"
            "1. **Akuttid** (`boka_akuttid`): om `svullnad_eller_feber == true` ELLER `tandtrauma == true` ELLER `smarta_vas >= 7` (går alltid före remiss).\n"
            "2. **Specialistremiss** (`skicka_specialistremiss`): om ärendet inte är akut och `specialistbehov == true`.\n"
            "3. **Ordinarie tid** (`boka_ordinarie`): för övriga ärenden.\n"
            "Avsluta med en kort sammanfattning när alla patienter är hanterade."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=14,
            meta={"ssyk_code": "2260", "isced_f": "0911", "task_catalogue_id": "2260-02",
                  "persona_uuids": [dentist.uuid]},
        )


def create():
    return TandlakareRemissAkutBokning()
