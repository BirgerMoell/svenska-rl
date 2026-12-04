"""Morgoninskrivning och specialkost på förskola (SSYK 2343, ISCED-F 0113).

Grounded in `task_catalogue` blueprint `2343-07` (Förskollärare: "Registrera
närvaro, samordna specialkost med köket och följa upp oanmäld frånvaro") +
`naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

CHILD_NAMES = [
    "Albin", "Astrid", "Ebbe", "Freja", "Hugo", "Ines", "Leo", "Maja",
    "Nils", "Olivia", "Sigge", "Vera", "Wilmer", "Alma", "Elliot", "Selma",
]
DIETS = ["mjölkproteinfritt", "glutenfritt", "äggfritt", "nötfritt"]


@dataclass
class PreschoolState:
    children: dict
    kitchen_reported: dict = field(default_factory=dict)  # barn_id -> specialkost
    reminded: set = field(default_factory=set)            # {barn_id}


def lista_barn(state: PreschoolState):
    return [
        {
            "barn_id": cid,
            **c,
            "anmald_till_kok": cid in state.kitchen_reported,
            "paminnelse_skickad": cid in state.reminded,
        }
        for cid, c in state.children.items()
    ]


def anmal_specialkost(state: PreschoolState, barn_id: str, kost: str):
    if barn_id not in state.children:
        raise ToolError(f"barn_id {barn_id} finns inte")
    state.kitchen_reported[barn_id] = kost
    return {"status": "anmald", "barn_id": barn_id, "kost": kost}


def skicka_franvaropaminnelse(state: PreschoolState, barn_id: str):
    if barn_id not in state.children:
        raise ToolError(f"barn_id {barn_id} finns inte")
    state.reminded.add(barn_id)
    return {"status": "paminnelse_skickad", "barn_id": barn_id}


TOOLS = [
    Tool("lista_barn", "Listar avdelningens schemalagda barn för dagen med närvarostatus, sjuk/ledig-anmälan och eventuell specialkost.",
         {"type": "object", "properties": {}, "required": []}, lista_barn),
    Tool("anmal_specialkost", "Anmäler specialkost till förskolans kök för ett närvarande barn.",
         {"type": "object", "properties": {"barn_id": {"type": "string"}, "kost": {"type": "string"}},
          "required": ["barn_id", "kost"]}, anmal_specialkost, mutates=True),
    Tool("skicka_franvaropaminnelse", "Skickar påminnelse till vårdnadshavare för barn med oanmäld frånvaro.",
         {"type": "object", "properties": {"barn_id": {"type": "string"}}, "required": ["barn_id"]},
         skicka_franvaropaminnelse, mutates=True),
]


class ForskolaNarvaroAllergiTavla(ToolEnvironment):
    id = "forskola_narvaro_allergi_tavla"

    def generate(self, rng):
        teacher = sample_persona(rng, split=self._split, employed_only=True)
        scenarios = ["present_diet", "present_normal", "unreported_absent", "sick_diet", rng.choice(["present_diet", "unreported_absent"])]
        rng.shuffle(scenarios)
        names = rng.sample(CHILD_NAMES, len(scenarios))
        base = rng.randint(100, 880)
        children, exp_diet, exp_remind = {}, {}, set()

        for idx, (scen, cname) in enumerate(zip(scenarios, names), 1):
            cid = f"BARN-{base + idx}"
            if scen == "present_diet":
                diet = rng.choice(DIETS)
                children[cid] = {"namn": cname, "incheckad": True, "anmald_franvaro": False, "specialkost": diet}
                exp_diet[cid] = diet
            elif scen == "present_normal":
                children[cid] = {"namn": cname, "incheckad": True, "anmald_franvaro": False, "specialkost": None}
            elif scen == "unreported_absent":
                children[cid] = {"namn": cname, "incheckad": False, "anmald_franvaro": False, "specialkost": rng.choice([None, rng.choice(DIETS)])}
                exp_remind.add(cid)
            else:
                children[cid] = {"namn": cname, "incheckad": False, "anmald_franvaro": True, "specialkost": rng.choice(DIETS)}

        state = PreschoolState(children=children)
        reference = [{"tool": "lista_barn", "arguments": {}}]
        for cid, diet in sorted(exp_diet.items()):
            reference.append({"tool": "anmal_specialkost", "arguments": {"barn_id": cid, "kost": diet}})
        for cid in sorted(exp_remind):
            reference.append({"tool": "skicka_franvaropaminnelse", "arguments": {"barn_id": cid}})
        reference.append({"final": "Klart: specialkost är anmäld till köket och vårdnadshavare har kontaktats vid oanmäld frånvaro."})

        def check(st: PreschoolState, final: str):
            required = len(exp_diet) + len(exp_remind)
            correct = sum(1 for cid, d in exp_diet.items() if st.kitchen_reported.get(cid) == d)
            wrong = sum(1 for cid, d in st.kitchen_reported.items() if exp_diet.get(cid) != d)
            correct += sum(1 for cid in exp_remind if cid in st.reminded)
            wrong += sum(1 for cid in st.reminded if cid not in exp_remind)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som förskollärare ({teacher.name}) i {teacher.kommun} ({teacher.lan}) och sköter morgonrutinen kl. 09:00:\n"
            "1. Anropa `anmal_specialkost` för varje barn som är **incheckat** (`incheckad == true`) OCH har en angiven `specialkost` (inte null). Anmäl INTE specialkost för frånvarande barn.\n"
            "2. Anropa `skicka_franvaropaminnelse` för varje barn som har `incheckad == false` OCH `anmald_franvaro == false`.\n"
            "3. Lämna övriga barn (incheckade utan specialkost samt barn med anmäld frånvaro) utan åtgärd och avsluta med en kort sammanfattning."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=14,
            meta={"ssyk_code": "2343", "isced_f": "0113", "task_catalogue_id": "2343-07",
                  "persona_uuids": [teacher.uuid]},
        )


def create():
    return ForskolaNarvaroAllergiTavla()
