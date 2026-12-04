"""Kontroll av tillsynsintervall i psykiatrisk slutenvård (SSYK 5341, ISCED-F 0921).

Grounded in `task_catalogue` blueprint `5341-02` (Skötare, 188 SCB personas:
"Dokumenterar patientens mående, händelser och observationer i den elektroniska
patientjournalen") + `naiss-se/swedish-personas-v3`.
Checks consecutive ward observation timestamps against the ordered monitoring interval
(15 min or 30 min), counting any overdue gaps and reporting the longest gap in minutes.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

TILLSYN_RULES = """Regler för tillsynslogg (psykiatrisk slutenvård):
1. Beräkna tidsavståndet i minuter mellan varje par av på varandra följande tillsynstidpunkter i loggen.
2. `max_gap_min` = längsta tidsavståndet i minuter mellan två på varandra följande tillsynstillfällen.
3. `antal_overskridna` = antal intervall där tidsavståndet strikt överstiger ordinerat tillsynsintervall (`gap > ordinerat_intervall_min`).
Returnera ett JSON-objekt med nycklarna `"max_gap_min"` (heltal) och `"antal_overskridna"` (heltal).
"""


class SkotareSuicidTillsynIntervall(TypedEnvironment):
    id = "skotare_suicid_tillsyn_intervall"
    abstention = True

    def generate(self, rng):
        aid = sample_persona(rng, split=self._split, ssyk_prefix=("534", "532"))
        patient = sample_persona(rng, split=self._split, min_age=20, exclude_uuids={aid.uuid})

        interval = rng.choice([15, 30])
        start_m = rng.choice([8 * 60, 10 * 60, 14 * 60, 18 * 60])
        n_obs = 6
        times = [start_m]
        gaps = []
        for _ in range(n_obs - 1):
            g = rng.choice([interval - 3, interval, interval, interval + 5, interval + 12])
            gaps.append(g)
            times.append(times[-1] + g)

        max_gap = max(gaps)
        over = sum(1 for g in gaps if g > interval)

        missing = rng.random() < 0.12
        omitted = rng.randrange(1, n_obs - 1) if missing else None

        t_strs = [
            "tidpunkt ej signerad" if i == omitted else f"{m // 60:02d}:{m % 60:02d}"
            for i, m in enumerate(times)
        ]
        prompt = (
            f"Du arbetar som skötare ({aid.name}) på en psykiatrisk vårdavdelning i {aid.kommun} ({aid.lan}) "
            f"och granskar tillsynsloggen för {patient.first_name}.\n"
            f"- Ordinerad tillsynsgrad: var **{interval}:e minut**.\n\n"
            "Signerade tillsynstidpunkter:\n"
            + "\n".join(f"- Tillsyn {i + 1}: {t}" for i, t in enumerate(t_strs))
            + "\n\n"
            + TILLSYN_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"max_gap_min": max_gap, "antal_overskridna": over}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5341", "isced_f": "0921", "task_catalogue_id": "5341-02",
             "persona_uuids": [aid.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return SkotareSuicidTillsynIntervall()
