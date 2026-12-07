"""Regional samhällsplanering: kapacitetsutbyggnad på officiell SCB-befolkningsdata (SSYK 2163, ISCED-F 0731).

Grounded in `task_catalogue` blueprint `2163-04` (Planeringsarkitekter m.fl.) +
live official SCB PxWebAPI 2.0 population statistics (`TAB638`, CC0, `Källa: SCB`)
+ `naiss-se/swedish-personas-v3`.

Deep 7-tool regional-planning workflow:
- Lists candidate municipalities (`lista_kommuner`)
- Queries official SCB population 2022 & 2024 (`hamta_scb_befolkning`)
- Queries existing public-service capacity utilization (`hamta_kapacitetsplan`)
- Queries regional investment criteria (`hamta_investeringskriterier`)
- Allocates expansion grants (`bevilja_utbyggnad`), approves reallocation (`godkann_omfordelning`),
  or denies expansion (`avsla_utbyggnad`) based on real SCB population growth % + utilization!
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.open_data import load_open_data
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Regional investeringsprövning #{batch_no} ({kommun}, {lan}), planeringsarkitekt {planner}: fördela utbyggnadsstöd för skola och vård baserat på officiell SCB-befolkningsutveckling 2022–2024.",
    "Samhällsplanering #{batch_no} ({planner}, {kommun}): korsgranska SCB TAB638 (Källa: SCB, CC0) mot lokal kapacitetsbeläggning för {n} kommuner.",
    "Kapacitetsplan region {lan} ({planner}): avgör vilka kommuner som ska beviljas nybyggnation, omfördelning eller avslag utifrån faktisk befolkningstillväxt.",
]


@dataclass
class RegionalPlanState:
    munis: dict
    scb_pop: dict                                  # kommun_id -> {"2022": int, "2024": int}
    capacity: dict                                 # kommun_id -> {"belaggning_pct": int}
    criteria: dict
    expanded: set = field(default_factory=set)
    reallocated: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_kommuner(state: RegionalPlanState):
    return [
        {
            "kommun_id": mid,
            "namn": name,
            "beviljad_utbyggnad": mid in state.expanded,
            "omfordelning": mid in state.reallocated,
            "avslagen": mid in state.denied,
        }
        for mid, name in state.munis.items()
    ]


def hamta_scb_befolkning(state: RegionalPlanState, kommun_id: str):
    if kommun_id not in state.scb_pop:
        raise ToolError(f"okänd kommun_id: {kommun_id}")
    return {"kommun_id": kommun_id, "kommun": state.munis[kommun_id], **state.scb_pop[kommun_id], "kalla": "Källa: SCB (TAB638, CC0)"}


def hamta_kapacitetsplan(state: RegionalPlanState, kommun_id: str):
    if kommun_id not in state.capacity:
        raise ToolError(f"okänd kommun_id: {kommun_id}")
    return {"kommun_id": kommun_id, **state.capacity[kommun_id]}


def hamta_investeringskriterier(state: RegionalPlanState):
    return dict(state.criteria)


def bevilja_utbyggnad(state: RegionalPlanState, kommun_id: str):
    if kommun_id not in state.munis:
        raise ToolError(f"okänd kommun_id: {kommun_id}")
    state.expanded.add(kommun_id)
    state.reallocated.discard(kommun_id)
    state.denied.discard(kommun_id)
    return {"status": "utbyggnad_beviljad", "kommun_id": kommun_id}


def godkann_omfordelning(state: RegionalPlanState, kommun_id: str):
    if kommun_id not in state.munis:
        raise ToolError(f"okänd kommun_id: {kommun_id}")
    state.reallocated.add(kommun_id)
    state.expanded.discard(kommun_id)
    state.denied.discard(kommun_id)
    return {"status": "omfordelning_godkand", "kommun_id": kommun_id}


def avsla_utbyggnad(state: RegionalPlanState, kommun_id: str, orsak: str):
    if kommun_id not in state.munis:
        raise ToolError(f"okänd kommun_id: {kommun_id}")
    state.denied.add(kommun_id)
    state.expanded.discard(kommun_id)
    state.reallocated.discard(kommun_id)
    return {"status": "avslagen", "kommun_id": kommun_id, "orsak": orsak}


TOOLS = [
    Tool("lista_kommuner", "Listar kommuner som ansökt om regionalt investeringsstöd för kapacitetsutbyggnad.",
         {"type": "object", "properties": {}, "required": []}, lista_kommuner),
    Tool("hamta_scb_befolkning", "Hämtar officiell SCB-folkmängd för 2022 och 2024 (Källa: SCB, TAB638, CC0).",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}}, "required": ["kommun_id"]}, hamta_scb_befolkning),
    Tool("hamta_kapacitetsplan", "Hämtar kommunens nuvarande beläggningsgrad (%) i skola/omsorg.",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}}, "required": ["kommun_id"]}, hamta_kapacitetsplan),
    Tool("hamta_investeringskriterier", "Hämtar regionala gränsvärden för tillväxt (%) och beläggning (%).",
         {"type": "object", "properties": {}, "required": []}, hamta_investeringskriterier),
    Tool("bevilja_utbyggnad", "Beviljar nybyggnadsstöd när BÅDE befolkningstillväxt >= min_tillvaxt_pct OCH beläggning >= min_belaggning_pct.",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}}, "required": ["kommun_id"]},
         bevilja_utbyggnad, mutates=True),
    Tool("godkann_omfordelning", "Godkänner intern omfördelning när beläggning >= min_belaggning_pct men befolkningstillväxten är under gränsen.",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}}, "required": ["kommun_id"]},
         godkann_omfordelning, mutates=True),
    Tool("avsla_utbyggnad", "Avslår utbyggnadsstöd när beläggningsgraden understiger min_belaggning_pct.",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["kommun_id", "orsak"]}, avsla_utbyggnad, mutates=True),
]


class RegionalPlaneringScbKapacitetVerktyg(ToolEnvironment):
    id = "regional_planering_scb_kapacitet_verktyg"

    def generate(self, rng):
        data = load_open_data()
        planner = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        muni_names = data["municipalities"]
        pop = data["scb_population"]

        # Split municipalities into positive growth (>= 1.0%) vs slow/negative (< 1.0%)
        fast = [m for m, ym in pop.items() if "2022" in ym and "2024" in ym and (ym["2024"]["totalt"] - ym["2022"]["totalt"]) / ym["2022"]["totalt"] >= 0.01]
        slow = [m for m, ym in pop.items() if "2022" in ym and "2024" in ym and (ym["2024"]["totalt"] - ym["2022"]["totalt"]) / ym["2022"]["totalt"] < 0.01]

        chosen = rng.sample(fast, 2) + rng.sample(slow, 2)
        rng.shuffle(chosen)

        munis = {m: muni_names[m] for m in chosen}
        scb_pop = {m: {"folkmangd_2022": pop[m]["2022"]["totalt"], "folkmangd_2024": pop[m]["2024"]["totalt"]} for m in chosen}
        criteria = {"min_tillvaxt_pct": 1.0, "min_belaggning_pct": 90}

        capacity = {}
        exp_exp, exp_real, exp_den = set(), set(), set()
        # Assign utilization so all 3 outcomes appear
        fast_seen, slow_seen = 0, 0
        for m in chosen:
            g_pct = 100.0 * (scb_pop[m]["folkmangd_2024"] - scb_pop[m]["folkmangd_2022"]) / scb_pop[m]["folkmangd_2022"]
            if g_pct >= 1.0:
                util = rng.randint(92, 99) if fast_seen == 0 else rng.randint(74, 86)
                fast_seen += 1
            else:
                util = rng.randint(91, 97) if slow_seen == 0 else rng.randint(72, 85)
                slow_seen += 1
            capacity[m] = {"belaggning_pct": util}
            if util < 90:
                exp_den.add(m)
            elif g_pct >= 1.0:
                exp_exp.add(m)
            else:
                exp_real.add(m)

        state = RegionalPlanState(munis=munis, scb_pop=scb_pop, capacity=capacity, criteria=criteria)

        reference = [
            {"tool": "lista_kommuner", "arguments": {}},
            {"tool": "hamta_investeringskriterier", "arguments": {}},
        ]
        for m in sorted(chosen):
            reference.append({"tool": "hamta_scb_befolkning", "arguments": {"kommun_id": m}})
            reference.append({"tool": "hamta_kapacitetsplan", "arguments": {"kommun_id": m}})
        for m in sorted(exp_exp):
            reference.append({"tool": "bevilja_utbyggnad", "arguments": {"kommun_id": m}})
        for m in sorted(exp_real):
            reference.append({"tool": "godkann_omfordelning", "arguments": {"kommun_id": m}})
        for m in sorted(exp_den):
            reference.append({"tool": "avsla_utbyggnad", "arguments": {"kommun_id": m, "orsak": "beläggning under 90 %"}})
        reference.append({"final": "Klart: investeringsprövningen utifrån officiell SCB-befolkningsdata är slutförd."})

        def check(st: RegionalPlanState, final: str):
            required = len(exp_exp) + len(exp_real) + len(exp_den)
            correct = (
                sum(1 for m in exp_exp if m in st.expanded)
                + sum(1 for m in exp_real if m in st.reallocated)
                + sum(1 for m in exp_den if m in st.denied)
            )
            wrong = (
                sum(1 for m in st.expanded if m not in exp_exp)
                + sum(1 for m in st.reallocated if m not in exp_real)
                + sum(1 for m in st.denied if m not in exp_den)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(planner=planner.name, kommun=planner.kommun, lan=planner.lan, n=len(chosen), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje kommuns ansökan mot SCB:s folkmängdsdata (2022–2024) och kapacitetsplanen:\n"
            "1. Beräkna kommunens befolkningstillväxt i procent: `100 × (folkmangd_2024 - folkmangd_2022) / folkmangd_2022`.\n"
            "2. **Avslag** (`avsla_utbyggnad`): om `belaggning_pct < min_belaggning_pct`.\n"
            "3. **Bevilja utbyggnad** (`bevilja_utbyggnad`): om `belaggning_pct >= min_belaggning_pct` OCH `tillvaxt_pct >= min_tillvaxt_pct`.\n"
            "4. **Godkänn omfördelning** (`godkann_omfordelning`): om `belaggning_pct >= min_belaggning_pct` men `tillvaxt_pct < min_tillvaxt_pct`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=22,
            meta={
                "ssyk_code": "2163",
                "isced_f": "0731",
                "task_catalogue_id": "2163-04",
                "data_source": "Källa: SCB",
                "persona_uuids": [planner.uuid],
                "level": "hard",
            },
        )


def create():
    return RegionalPlaneringScbKapacitetVerktyg()
