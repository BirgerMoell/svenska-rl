"""Anmälan, åldersgräns och köplats på kommunal fritidsgård (SSYK 3423, ISCED-F 0415).

Grounded in `task_catalogue` blueprint `3423-04` (Fritidsledare m.fl., 188 SCB personas:
"Administrera anmälningar och bokningar för fritidsaktiviteter och kurser")
+ `naiss-se/swedish-personas-v3`.

Multi-turn ToolEnvironment: the youth leader processes activity registrations in arrival
order (`anmalningsordning`):
- Reject (`avsla_alder`) applicants outside `[min_alder, max_alder]`,
- Confirm (`bekrafta_plats`) eligible applicants while spots remain,
- Place remaining eligible applicants on the waitlist (`placera_i_ko`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona, sample_personas


@dataclass
class ActivityState:
    max_spots: int
    min_age: int
    max_age: int
    apps: dict
    confirmed: set = field(default_factory=set)
    waitlist: set = field(default_factory=set)
    rejected_age: set = field(default_factory=set)


def lista_anmalningar(state: ActivityState):
    return {
        "max_platser": state.max_spots,
        "bekraftade": len(state.confirmed),
        "min_alder": state.min_age,
        "max_alder": state.max_age,
        "anmalningar": [
            {"anmalan_id": aid, **a} for aid, a in state.apps.items()
        ],
    }


def bekrafta_plats(state: ActivityState, anmalan_id: str):
    if anmalan_id not in state.apps:
        raise ToolError(f"anmälan {anmalan_id} finns inte")
    if len(state.confirmed) >= state.max_spots and anmalan_id not in state.confirmed:
        raise ToolError("inga lediga platser kvar")
    state.waitlist.discard(anmalan_id)
    state.rejected_age.discard(anmalan_id)
    state.confirmed.add(anmalan_id)
    return {"status": "bekraftad", "anmalan_id": anmalan_id}


def placera_i_ko(state: ActivityState, anmalan_id: str):
    if anmalan_id not in state.apps:
        raise ToolError(f"anmälan {anmalan_id} finns inte")
    state.confirmed.discard(anmalan_id)
    state.rejected_age.discard(anmalan_id)
    state.waitlist.add(anmalan_id)
    return {"status": "koplats", "anmalan_id": anmalan_id}


def avsla_alder(state: ActivityState, anmalan_id: str):
    if anmalan_id not in state.apps:
        raise ToolError(f"anmälan {anmalan_id} finns inte")
    state.confirmed.discard(anmalan_id)
    state.waitlist.discard(anmalan_id)
    state.rejected_age.add(anmalan_id)
    return {"status": "avslagen_alder", "anmalan_id": anmalan_id}


TOOLS = [
    Tool("lista_anmalningar", "Listar inkomna anmälningar i turordning samt åldersintervall och max antal platser.",
         {"type": "object", "properties": {}, "required": []}, lista_anmalningar),
    Tool("bekrafta_plats", "Bekräftar en ordinarie plats för en behörig deltagare.",
         {"type": "object", "properties": {"anmalan_id": {"type": "string"}}, "required": ["anmalan_id"]},
         bekrafta_plats, mutates=True),
    Tool("placera_i_ko", "Placerar en behörig deltagare i reservkö när platserna är slut.",
         {"type": "object", "properties": {"anmalan_id": {"type": "string"}}, "required": ["anmalan_id"]},
         placera_i_ko, mutates=True),
    Tool("avsla_alder", "Avslår en anmälan p.g.a. att deltagaren ligger utanför åldersintervallet.",
         {"type": "object", "properties": {"anmalan_id": {"type": "string"}}, "required": ["anmalan_id"]},
         avsla_alder, mutates=True),
]


class FritidsledareAnmalanKo(ToolEnvironment):
    id = "fritidsledare_anmalan_ko"

    def generate(self, rng):
        leader = sample_persona(rng, split=self._split, employed_only=True)
        n_apps = rng.randint(5, 6)
        applicants = sample_personas(rng, n_apps, split=self._split, exclude_uuids={leader.uuid})

        min_age, max_age = rng.choice([(10, 14), (12, 16), (13, 17)])
        max_spots = rng.choice([2, 3])
        base = rng.randint(10, 60)

        apps = {}
        exp_conf, exp_wait, exp_rej = set(), set(), set()
        for i, p in enumerate(applicants, 1):
            aid = f"ANM-{base + i:02d}"
            # Mix valid and out-of-range ages
            if i == rng.randint(1, n_apps) or rng.random() < 0.25:
                age = rng.choice([min_age - 2, min_age - 1, max_age + 1, max_age + 2])
            else:
                age = rng.randint(min_age, max_age)
            apps[aid] = {"namn": p.first_name, "alder": age, "turordning": i}
            if not (min_age <= age <= max_age):
                exp_rej.add(aid)
            elif len(exp_conf) < max_spots:
                exp_conf.add(aid)
            else:
                exp_wait.add(aid)

        state = ActivityState(max_spots=max_spots, min_age=min_age, max_age=max_age, apps=apps)
        reference = [{"tool": "lista_anmalningar", "arguments": {}}]
        for aid in sorted(exp_conf):
            reference.append({"tool": "bekrafta_plats", "arguments": {"anmalan_id": aid}})
        for aid in sorted(exp_wait):
            reference.append({"tool": "placera_i_ko", "arguments": {"anmalan_id": aid}})
        for aid in sorted(exp_rej):
            reference.append({"tool": "avsla_alder", "arguments": {"anmalan_id": aid}})
        reference.append({"final": "Klart: platser, reservkö och åldersavslag är hanterade."})

        def check(st: ActivityState, final: str):
            required = len(apps)
            correct = (
                sum(1 for a in exp_conf if a in st.confirmed)
                + sum(1 for a in exp_wait if a in st.waitlist)
                + sum(1 for a in exp_rej if a in st.rejected_age)
            )
            wrong = (
                sum(1 for a in st.confirmed if a not in exp_conf)
                + sum(1 for a in st.waitlist if a not in exp_wait)
                + sum(1 for a in st.rejected_age if a not in exp_rej)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som fritidsledare ({leader.name}) i {leader.kommun} ({leader.lan}) och fördelar platser "
            "till en kommunal lovaktivitet.\n"
            "Gå igenom anmälningarna i **turordning** (`turordning` 1, 2, 3, ...):\n"
            "1. Om deltagarens ålder ligger utanför `[min_alder, max_alder]`: anropa `avsla_alder`.\n"
            "2. Annars, om lediga platser finns kvar (`< max_platser`): anropa `bekrafta_plats`.\n"
            "3. Annars (behörig ålder men fullt): anropa `placera_i_ko`.\n"
            "4. Avsluta med ett kort meddelande utan verktygsanrop när alla anmälningar är hanterade."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=6 + 2 * n_apps,
            meta={"ssyk_code": "3423", "isced_f": "0415", "task_catalogue_id": "3423-04",
                  "persona_uuids": [leader.uuid, *(p.uuid for p in applicants)]},
        )


def create():
    return FritidsledareAnmalanKo()
