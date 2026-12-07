"""Open-Data Analytiker (SCB TAB638): befolkningsutveckling 2022–2024 och skolkapacitetsplan (SSYK 2422, ISCED-F 0413).

Archetype 7 (Swedish Open-Data Analyst — Real SCB PxWebAPI 2.0):
Uses our frozen official SCB `TAB638` municipal population dataset (`svrl.kontoret.open_data`, CC0).
The planner queries real 2022 and 2024 population totals for 4 Swedish municipalities,
computes exact 2-year percentage growth, and classifies each municipality into:
- `utbyggnad_skola` (growth >= +1.0%)
- `oforandrad_kapacitet` (0.0% <= growth < +1.0%)
- `omstrukturering_minskning` (growth < 0.0%).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.open_data import load_open_data
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Demografianalys SCB #{batch_no} ({kommun}, {lan}), strateg {clerk}: hämta verklig SCB-befolkningsstatistik (TAB638, 2022–2024) för {n} kommuner och besluta skolkapacitetsstrategi.",
    "Skolplanering SCB #{batch_no} ({clerk}): beräkna 2-årig befolkningstillväxt från SCB och klassificera varje kommun (utbyggnad, oförändrad eller omstrukturering).",
    "Regional prognos #{batch_no} ({clerk}, {kommun}): analysera SCB TAB638-data och fastställ kapacitetsbeslut per kommun.",
]


@dataclass
class ScbPlanState:
    munis: dict
    pop: dict
    plans: dict = field(default_factory=dict)  # kommun_id -> strategy


def lista_kommuner(state: ScbPlanState):
    return [{"kommun_id": mid, "namn": name, "beslutad_strategi": state.plans.get(mid)} for mid, name in state.munis.items()]


def hamta_scb_befolkning(state: ScbPlanState, kommun_id: str):
    if kommun_id not in state.pop:
        raise ToolError(f"okänt kommun_id: {kommun_id}")
    return {"kommun_id": kommun_id, "namn": state.munis[kommun_id], **state.pop[kommun_id], "kalla": "SCB TAB638"}


def faststall_skolstrategi(state: ScbPlanState, kommun_id: str, strategi: str):
    if kommun_id not in state.munis:
        raise ToolError(f"okänt kommun_id: {kommun_id}")
    if strategi not in {"utbyggnad_skola", "oforandrad_kapacitet", "omstrukturering_minskning"}:
        raise ToolError("strategi måste vara 'utbyggnad_skola', 'oforandrad_kapacitet' eller 'omstrukturering_minskning'")
    state.plans[kommun_id] = strategi
    return {"status": "faststalld", "kommun_id": kommun_id, "strategi": strategi}


TOOLS = [
    Tool("lista_kommuner", "Listar de 4 kommunerna i årets demografiurval.",
         {"type": "object", "properties": {}, "required": []}, lista_kommuner),
    Tool("hamta_scb_befolkning", "Hämtar officiell SCB-befolkning (totalt) för åren 2022 och 2024.",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}}, "required": ["kommun_id"]}, hamta_scb_befolkning),
    Tool("faststall_skolstrategi", "Fastställer strategi: 'utbyggnad_skola' (>= +1,0 %), 'oforandrad_kapacitet' (0,0 % till < +1,0 %) eller 'omstrukturering_minskning' (< 0,0 %).",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}, "strategi": {"type": "string"}},
          "required": ["kommun_id", "strategi"]}, faststall_skolstrategi, mutates=True),
]


class OpenDataScbDemografiSkolplanering(ToolEnvironment):
    id = "open_data_scb_demografi_skolplanering"

    def generate(self, rng):
        data = load_open_data()
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        muni_names = data["municipalities"]
        pop_all = data["scb_population"]

        eligible = [m for m, ym in pop_all.items() if "2022" in ym and "2024" in ym and m in muni_names]
        chosen = rng.sample(eligible, 4)

        munis = {m: muni_names[m] for m in chosen}
        pop = {}
        expected = {}
        for m in chosen:
            p22 = int(pop_all[m]["2022"]["totalt"])
            p24 = int(pop_all[m]["2024"]["totalt"])
            pct = (p24 - p22) / p22 * 100.0
            pop[m] = {"befolkning_2022": p22, "befolkning_2024": p24}
            if pct >= 1.0:
                expected[m] = "utbyggnad_skola"
            elif pct >= 0.0:
                expected[m] = "oforandrad_kapacitet"
            else:
                expected[m] = "omstrukturering_minskning"

        state = ScbPlanState(munis=munis, pop=pop)

        reference = [{"tool": "lista_kommuner", "arguments": {}}]
        for m in sorted(chosen):
            reference.append({"tool": "hamta_scb_befolkning", "arguments": {"kommun_id": m}})
        for m, strat in sorted(expected.items()):
            reference.append({"tool": "faststall_skolstrategi", "arguments": {"kommun_id": m, "strategi": strat}})
        reference.append({"final": "Klart: skolkapacitetsstrategi fastställd för samtliga 4 kommuner utifrån SCB TAB638."})

        def check(st: ScbPlanState, final: str):
            correct = sum(1 for m, s in expected.items() if st.plans.get(m) == s)
            wrong = sum(1 for m, s in st.plans.items() if expected.get(m) != s)
            score = max(0.0, (correct - wrong) / 4)
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=4, batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Hämta SCB-data med `hamta_scb_befolkning` och beräkna `tillvaxt_pct = (befolkning_2024 - befolkning_2022) / befolkning_2022 × 100`:\n"
            "- `tillvaxt_pct >= 1.0` -> `utbyggnad_skola`\n"
            "- `0.0 <= tillvaxt_pct < 1.0` -> `oforandrad_kapacitet`\n"
            "- `tillvaxt_pct < 0.0` -> `omstrukturering_minskning`\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=16,
            meta={"ssyk_code": "2422", "isced_f": "0413", "agency": "Open-Data Analys (SCB)",
                  "archetype": "open_data_analyst", "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return OpenDataScbDemografiSkolplanering()
