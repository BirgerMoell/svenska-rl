"""Väktarrond, loggbok och larmeskaleringsrutin (SSYK 5413, ISCED-F 1032).

Grounded in `task_catalogue` blueprint `5413-09` (Väktare och ordningsvakter: "Dokumenterar
händelser, avvikelser och utförda kontroller i digitala loggböcker") + `naiss-se/swedish-personas-v3`.

Multi-turn ToolEnvironment: the security guard logs every checkpoint inspection (`logga_kontroll`)
and escalates incidents (`eskalera_larm`) to the exact right authority:
- `polisen` for forced entry / active burglary,
- `raddningstjanst` for smoke / fire alarm,
- `fastighetsjour` for unlocked door / broken window without intrusion / water leak,
- no escalation for normal checkpoints.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona


@dataclass
class PatrolState:
    checkpoints: dict
    logged: set = field(default_factory=set)
    escalated: dict = field(default_factory=dict)   # cp_id -> "polisen" | "raddningstjanst" | "fastighetsjour"


def lista_rondpunkter(state: PatrolState):
    return [
        {"punkt_id": pid, **p, "loggad": pid in state.logged, "eskalerad_till": state.escalated.get(pid)}
        for pid, p in state.checkpoints.items()
    ]


def logga_kontroll(state: PatrolState, punkt_id: str, status: str):
    if punkt_id not in state.checkpoints:
        raise ToolError(f"rondpunkt {punkt_id} finns inte")
    if status not in ("utan_anmarkning", "avvikelse"):
        raise ToolError("status måste vara 'utan_anmarkning' eller 'avvikelse'")
    state.logged.add((punkt_id, status))
    return {"status": "loggad", "punkt_id": punkt_id}


def eskalera_larm(state: PatrolState, punkt_id: str, mottagare: str):
    if punkt_id not in state.checkpoints:
        raise ToolError(f"rondpunkt {punkt_id} finns inte")
    if mottagare not in ("polisen", "raddningstjanst", "fastighetsjour"):
        raise ToolError("mottagare måste vara 'polisen', 'raddningstjanst' eller 'fastighetsjour'")
    state.escalated[punkt_id] = mottagare
    return {"status": "eskalerat", "punkt_id": punkt_id, "mottagare": mottagare}


TOOLS = [
    Tool("lista_rondpunkter", "Listar nattens rondpunkter med gjorda observationer.",
         {"type": "object", "properties": {}, "required": []}, lista_rondpunkter),
    Tool("logga_kontroll", "Loggar en rondpunkt som 'utan_anmarkning' eller 'avvikelse' i bevakningsloggen.",
         {"type": "object", "properties": {
             "punkt_id": {"type": "string"},
             "status": {"type": "string", "enum": ["utan_anmarkning", "avvikelse"]},
         }, "required": ["punkt_id", "status"]}, logga_kontroll, mutates=True),
    Tool("eskalera_larm", "Eskalerar en allvarlig avvikelse till polisen, raddningstjanst eller fastighetsjour.",
         {"type": "object", "properties": {
             "punkt_id": {"type": "string"},
             "mottagare": {"type": "string", "enum": ["polisen", "raddningstjanst", "fastighetsjour"]},
         }, "required": ["punkt_id", "mottagare"]}, eskalera_larm, mutates=True),
]


class VaktareRondAvvikelse(ToolEnvironment):
    id = "vaktare_rond_avvikelse"

    def generate(self, rng):
        guard = sample_persona(rng, split=self._split, employed_only=True)
        pool = [
            ("utan_anmarkning", None, "Huvudentré låst, larm tillkopplat, inga spår av åverkan."),
            ("utan_anmarkning", None, "Lastkaj kontrollerad, samtliga portar stängda och låsta."),
            ("avvikelse", "polisen", "Uppbruten bakdörr med brytmärken och pågående rörelselarm i lager."),
            ("avvikelse", "raddningstjanst", "Röklukt och aktiverat brandlarm i källarkorridor."),
            ("avvikelse", "fastighetsjour", "Vattenläcka från rör i fläktrum, ingen obehörig på plats."),
            ("avvikelse", "fastighetsjour", "Olåst kontorsfönster på bottenvåning, inga tecken på inbrott."),
        ]
        chosen = rng.sample(pool, k=rng.randint(4, 5))
        checkpoints, exp_log, exp_esc = {}, set(), {}
        prefix = rng.choice(["RP", "OBJ", "KT"])
        base = rng.randint(10, 80)

        for idx, (st, esc, obs) in enumerate(chosen, 1):
            pid = f"{prefix}-{base + idx}"
            checkpoints[pid] = {"plats": f"Objekt {idx}", "observation": obs}
            exp_log.add((pid, st))
            if esc:
                exp_esc[pid] = esc

        state = PatrolState(checkpoints=checkpoints)
        reference = [{"tool": "lista_rondpunkter", "arguments": {}}]
        for pid, st in sorted(exp_log):
            reference.append({"tool": "logga_kontroll", "arguments": {"punkt_id": pid, "status": st}})
        for pid, rec in sorted(exp_esc.items()):
            reference.append({"tool": "eskalera_larm", "arguments": {"punkt_id": pid, "mottagare": rec}})
        reference.append({"final": "Klart: samtliga rondpunkter är loggade och avvikelser eskalerade."})

        def check(st: PatrolState, final: str):
            required = len(exp_log) + len(exp_esc)
            correct = sum(1 for item in exp_log if item in st.logged)
            wrong = sum(1 for item in st.logged if item not in exp_log)
            correct += sum(1 for pid, rec in exp_esc.items() if st.escalated.get(pid) == rec)
            wrong += sum(1 for pid, rec in st.escalated.items() if exp_esc.get(pid) != rec)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som väktare ({guard.name}) i {guard.kommun} ({guard.lan}). "
            "Granska nattens rondpunkter och dokumentera i bevakningsloggen:\n"
            "1. Anropa `logga_kontroll` för **varje** rondpunkt med `utan_anmarkning` (om allt är i ordning) eller `avvikelse`.\n"
            "2. För rondpunkter med avvikelse, anropa `eskalera_larm` till rätt mottagare:\n"
            "   - `polisen`: uppbruten dörr / brytmärken / inbrottslarm.\n"
            "   - `raddningstjanst`: rökutveckling / brandlarm.\n"
            "   - `fastighetsjour`: vattenläcka eller olåst fönster/dörr utan tecken på inbrott.\n"
            "3. Eskalera INTE punkter utan anmärkning. Avsluta med ett kort meddelande utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=6 + 3 * len(checkpoints),
            meta={"ssyk_code": "5413", "isced_f": "1032", "task_catalogue_id": "5413-09", "persona_uuids": [guard.uuid]},
        )


def create():
    return VaktareRondAvvikelse()
