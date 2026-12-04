"""Barthel ADL-index för arbetsterapeutisk funktionsbedömning (SSYK 2273, ISCED-F 0915).

Grounded in `task_catalogue` blueprint `2273-02` (Arbetsterapeuter, 88 SCB personas:
"Upprättar och dokumenterar individuella rehabiliteringsplaner i patientjournalen")
+ `naiss-se/swedish-personas-v3`.
Computes the 10-item Barthel ADL score (0–100) and Swedish dependency classification.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

BARTHEL_ITEMS = [
    ("Födointag", [0, 5, 10]),
    ("Bad/dusch", [0, 5]),
    ("Personlig hygien", [0, 5]),
    ("På- och avklädning", [0, 5, 10]),
    ("Tarmkontroll", [0, 5, 10]),
    ("Blåskontroll", [0, 5, 10]),
    ("Toalettbesök", [0, 5, 10]),
    ("Förflyttning säng–stol", [0, 5, 10, 15]),
    ("Förflyttning plan mark", [0, 5, 10, 15]),
    ("Trappgång", [0, 5, 10]),
]

BARTHEL_RULES = """Regler för Barthel ADL-index (svensk arbetsterapi):
1. `barthel_poang` = summan av samtliga 10 delmoment (0–100).
2. Beroendegrad (`beroendegrad`):
   - `95–100`: `"oberoende"`
   - `60–90`: `"lindrigt_beroende"`
   - `25–55`: `"mattligt_beroende"`
   - `0–20`: `"stort_beroende"`
Returnera ett JSON-objekt med nycklarna `"barthel_poang"` (heltal) och `"beroendegrad"`.
"""


class ArbetsterapeutBarthelAdl(TypedEnvironment):
    id = "arbetsterapeut_barthel_adl"
    abstention = True

    def generate(self, rng):
        ot = sample_persona(rng, split=self._split, ssyk_prefix=("227", "222"))
        patient = sample_persona(rng, split=self._split, min_age=55, exclude_uuids={ot.uuid})

        scores = [rng.choice(opts) for _, opts in BARTHEL_ITEMS]
        total = sum(scores)
        if total >= 95:
            tier = "oberoende"
        elif total >= 60:
            tier = "lindrigt_beroende"
        elif total >= 25:
            tier = "mattligt_beroende"
        else:
            tier = "stort_beroende"

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(BARTHEL_ITEMS)) if missing else None

        rows = [
            f"| {name} | {'ej bedömt' if i == omitted else f'{sc} p'} |"
            for i, ((name, _), sc) in enumerate(zip(BARTHEL_ITEMS, scores))
        ]
        prompt = (
            f"Du arbetar som legitimerad arbetsterapeut ({ot.name}) i {ot.kommun} ({ot.lan}) och dokumenterar "
            f"Barthel ADL-index för patienten {patient.name}, {patient.age} år.\n\n"
            "| ADL-moment | Poäng |\n|---|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + BARTHEL_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"barthel_poang": total, "beroendegrad": tier}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2273", "isced_f": "0915", "task_catalogue_id": "2273-02",
             "persona_uuids": [ot.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return ArbetsterapeutBarthelAdl()
