"""Gymnasiebetyg: jämförelsetal och meritvärde till högskolan (SSYK 2330, ISCED-F 0114).

Grounded in `task_catalogue` blueprint `2330-04` (Gymnasielärare: "Sätta betyg för eleverna
baserat på samlad bedömning av måluppfyllelse") + `naiss-se/swedish-personas-v3`.
Computes Swedish *jämförelsetal* (weighted GPA: A=20, B=17.5, C=15, D=12.5, E=10, F=0 by
gymnasiepoäng, rounded to 2 decimal places half-up) plus capped *meritpoäng* (max 2.50).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

GRADE_VAL_X10 = {"A": 200, "B": 175, "C": 150, "D": 125, "E": 100, "F": 0}

MERIT_RULES = """Regler för svenskt gymnasiebetyg (UHR / Antagning.se):
- Betygsvärden: `A = 20,0` | `B = 17,5` | `C = 15,0` | `D = 12,5` | `E = 10,0` | `F = 0,0`.
- Betygspoäng per kurs = kursens poäng (`gymnasiepoang`) × betygsvärde.
- Jämförelsetal = `summa(betygspoang) / summa(gymnasiepoang)`, avrundat till 2 decimaler (0,005 uppåt).
- Meritvärde = `jamforelsetal + min(2,50, meritpoang)`, angett med exakt 2 decimaler och punkt (t.ex. `"17.85"`).
Returnera ett JSON-objekt med nycklarna `"jamforelsetal"` och `"meritvarde"` (strängar med 2 decimaler och punkt, t.ex. `"16.25"`).
"""

COURSES = [
    ("Svenska 1", 100), ("Svenska 2", 100), ("Svenska 3", 100),
    ("Engelska 5", 100), ("Engelska 6", 100), ("Matematik 1b", 100),
    ("Matematik 2b", 100), ("Matematik 3b", 100), ("Samhällskunskap 1b", 100),
    ("Historia 1b", 100), ("Fysik 1a", 150), ("Kemi 1", 100), ("Idrott och hälsa 1", 100),
]


class GymnasiumMeritvarde(TypedEnvironment):
    id = "gymnasium_meritvarde"
    abstention = True

    def generate(self, rng):
        teacher = sample_persona(rng, split=self._split, ssyk_prefix=("233", "234"))
        student = sample_persona(rng, split=self._split, exclude_uuids={teacher.uuid})

        chosen = rng.sample(COURSES, k=rng.randint(5, 7))
        grades = [rng.choice(["A", "B", "C", "D", "E", "F"]) for _ in chosen]
        merit_raw_x100 = rng.choice([0, 50, 100, 150, 200, 250, 300])  # in hundredths

        num_x10 = sum(pts * GRADE_VAL_X10[g] for (_, pts), g in zip(chosen, grades))
        den = sum(pts for _, pts in chosen)
        # jamforelsetal in hundredths: (num_x10 * 10) / den
        jft_x100 = round_half_up(num_x10 * 10, den)
        mv_x100 = jft_x100 + min(250, merit_raw_x100)

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        rows = [
            f"| {name} | {pts} p | {'betyg ej inrapporterat' if i == omitted else g} |"
            for i, ((name, pts), g) in enumerate(zip(chosen, grades))
        ]
        prompt = (
            f"Du arbetar som gymnasielärare/studievägledare ({teacher.name}) i {teacher.kommun} ({teacher.lan}) "
            f"och räknar ut jämförelsetal och meritvärde för eleven {student.name}.\n\n"
            f"- Tillgodoräknade meritpoäng före maxtak: `{merit_raw_x100 / 100:.2f}`\n\n"
            "| Kurs | Gymnasiepoäng | Betyg |\n|---|---:|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + MERIT_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"jamforelsetal": f"{jft_x100 / 100:.2f}", "meritvarde": f"{mv_x100 / 100:.2f}"}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2330", "isced_f": "0114", "task_catalogue_id": "2330-04",
             "persona_uuids": [teacher.uuid, student.uuid], "unanswerable": missing},
        )


def create():
    return GymnasiumMeritvarde()
