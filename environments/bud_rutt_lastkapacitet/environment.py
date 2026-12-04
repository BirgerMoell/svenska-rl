"""Lastplanering för budbil under vikt- och prioritetskrav (SSYK 8329, ISCED-F 1041).

Grounded in `task_catalogue` blueprint `8329-01` (Bud- och paketförare, 186 SCB personas:
"Planera dagens körrutt för leveranser av varor eller paket") + `naiss-se/swedish-personas-v3`.

Multi-turn ToolEnvironment: the courier inspects parcels waiting at the terminal and loads
the van (`lasta_paket`) in strict deterministic priority order:
1. All `express` parcels first (sorted by `paket_id`),
2. Then `standard` parcels (sorted by `paket_id`) that fit within remaining `max_vikt_kg`.
Parcels that do not fit must be deferred with `skjut_till_nasta_tur`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona


@dataclass
class VanState:
    max_kg: int
    parcels: dict
    loaded: set = field(default_factory=set)
    deferred: set = field(default_factory=set)

    def used_kg(self) -> int:
        return sum(self.parcels[pid]["vikt_kg"] for pid in self.loaded)


def lista_paket(state: VanState):
    return {
        "max_lastvikt_kg": state.max_kg,
        "lastad_vikt_kg": state.used_kg(),
        "paket": [
            {"paket_id": pid, **p, "status": "lastat" if pid in state.loaded else "nasta_tur" if pid in state.deferred else "vantar"}
            for pid, p in state.parcels.items()
        ],
    }


def lasta_paket(state: VanState, paket_id: str):
    if paket_id not in state.parcels:
        raise ToolError(f"paket {paket_id} finns inte")
    if paket_id in state.loaded:
        raise ToolError(f"paket {paket_id} är redan lastat")
    w = state.parcels[paket_id]["vikt_kg"]
    if state.used_kg() + w > state.max_kg:
        raise ToolError(f"överskrider max lastvikt ({state.used_kg() + w} > {state.max_kg} kg)")
    state.deferred.discard(paket_id)
    state.loaded.add(paket_id)
    return {"status": "lastat", "lastad_vikt_kg": state.used_kg(), "kvar_kg": state.max_kg - state.used_kg()}


def skjut_till_nasta_tur(state: VanState, paket_id: str):
    if paket_id not in state.parcels:
        raise ToolError(f"paket {paket_id} finns inte")
    state.loaded.discard(paket_id)
    state.deferred.add(paket_id)
    return {"status": "nasta_tur", "paket_id": paket_id}


TOOLS = [
    Tool("lista_paket", "Listar väntande paket på terminalen samt bilens max lastvikt.",
         {"type": "object", "properties": {}, "required": []}, lista_paket),
    Tool("lasta_paket", "Lastar ett paket i budbilen om vikten ryms.",
         {"type": "object", "properties": {"paket_id": {"type": "string"}}, "required": ["paket_id"]},
         lasta_paket, mutates=True),
    Tool("skjut_till_nasta_tur", "Lägger över ett paket till nästa utkörningstur när det inte ryms.",
         {"type": "object", "properties": {"paket_id": {"type": "string"}}, "required": ["paket_id"]},
         skjut_till_nasta_tur, mutates=True),
]


class BudRuttLastkapacitet(ToolEnvironment):
    id = "bud_rutt_lastkapacitet"

    def generate(self, rng):
        driver = sample_persona(rng, split=self._split, employed_only=True)
        max_kg = rng.choice([120, 150, 180, 200])
        base = rng.randint(10, 70)
        n_parcels = rng.randint(5, 6)

        parcels = {}
        for i in range(1, n_parcels + 1):
            pid = f"PKT-{base + i:02d}"
            prio = "express" if i <= 2 else "standard"
            w = rng.randint(25, 65)
            parcels[pid] = {"prioritet": prio, "vikt_kg": w}

        # Deterministic greedy rule: express first by paket_id, then standard by paket_id
        order = sorted(parcels, key=lambda pid: (0 if parcels[pid]["prioritet"] == "express" else 1, pid))
        exp_loaded, exp_deferred = set(), set()
        used = 0
        for pid in order:
            w = parcels[pid]["vikt_kg"]
            if used + w <= max_kg:
                used += w
                exp_loaded.add(pid)
            else:
                exp_deferred.add(pid)

        state = VanState(max_kg=max_kg, parcels=parcels)
        reference = [{"tool": "lista_paket", "arguments": {}}]
        for pid in sorted(exp_loaded):
            reference.append({"tool": "lasta_paket", "arguments": {"paket_id": pid}})
        for pid in sorted(exp_deferred):
            reference.append({"tool": "skjut_till_nasta_tur", "arguments": {"paket_id": pid}})
        reference.append({"final": "Klart: budbilen är lastad enligt prioritets- och viktregler."})

        def check(st: VanState, final: str):
            required = len(parcels)
            correct = sum(1 for pid in exp_loaded if pid in st.loaded) + sum(1 for pid in exp_deferred if pid in st.deferred)
            wrong = sum(1 for pid in st.loaded if pid not in exp_loaded) + sum(1 for pid in st.deferred if pid not in exp_deferred)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som paketförare ({driver.name}) i {driver.kommun} ({driver.lan}). "
            "Lasta din budbil inför dagens utkörning enligt följande strikta lastningsordning:\n"
            "1. Gå igenom alla `express`-paket först (i stigande ordning efter `paket_id`), därefter alla "
            "`standard`-paket (i stigande ordning efter `paket_id`).\n"
            "2. För varje paket i den ordningen: om paketet ryms inom bilens kvarvarande `max_lastvikt_kg`, "
            "anropa `lasta_paket`; annars anropa `skjut_till_nasta_tur`.\n"
            "3. Avsluta med ett kort meddelande utan verktygsanrop när alla paket har hanterats."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=6 + 2 * n_parcels,
            meta={"ssyk_code": "8329", "isced_f": "1041", "task_catalogue_id": "8329-01", "persona_uuids": [driver.uuid]},
        )


def create():
    return BudRuttLastkapacitet()
