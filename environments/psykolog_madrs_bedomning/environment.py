"""Poängberäkning och svårighetsgrad för MADRS-S i svensk psykiatri (SSYK 2241, ISCED-F 0915).

Grounded in `task_catalogue` blueprint `2241-03` (Psykologer, 116 SCB personas: "Dokumenterar
patientmöten, bedömningar och insatser i patientjournalen") + `naiss-se/swedish-personas-v3`.
Computes total MADRS-S score (9 items, 0–6 each, total 0–54), clinical depression severity
tier (`ingen`, `lindrig`, `mattlig`, `svar`), and mandatory suicide-risk assessment flag
(`suicidriskbedomning`: `"ja"` if item 9 Livslust >= 4).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

ITEMS = [
    "1. Sinnesstämning",
    "2. Oroskänslor",
    "3. Sömn",
    "4. Matlust",
    "5. Koncentrationsförmåga",
    "6. Initiativförmåga",
    "7. Känslomässigt engagemang",
    "8. Pessimism",
    "9. Livslust",
]

MADRS_RULES = """Regler för MADRS-S (svensk klinisk riktlinje):
1. `totalpoang` = summan av samtliga 9 delpoäng (0–54).
2. Svårighetsgrad (`svarighetsgrad`):
   - `0–12`: `"ingen"`
   - `13–19`: `"lindrig"`
   - `20–34`: `"mattlig"`
   - `>= 35`: `"svar"`
3. Akut suicidriskbedömning (`suicidriskbedomning`): `"ja"` om delpoängen på **fråga 9 (Livslust) >= 4**; annars `"nej"`.
Returnera ett JSON-objekt med nycklarna `"totalpoang"` (heltal), `"svarighetsgrad"` och `"suicidriskbedomning"`.
"""


class PsykologMadrsBedomning(TypedEnvironment):
    id = "psykolog_madrs_bedomning"
    abstention = True

    def generate(self, rng):
        psych = sample_persona(rng, split=self._split, ssyk_prefix=("224", "266", "221"))
        patient = sample_persona(rng, split=self._split, min_age=18, exclude_uuids={psych.uuid})

        tier = rng.choice(["low", "mild", "mod", "sev"])
        if tier == "low":
            scores = [rng.randint(0, 2) for _ in range(9)]
        elif tier == "mild":
            scores = [rng.randint(1, 3) for _ in range(9)]
        elif tier == "mod":
            scores = [rng.randint(2, 4) for _ in range(9)]
        else:
            scores = [rng.randint(3, 6) for _ in range(9)]

        total = sum(scores)
        if total <= 12:
            sev = "ingen"
        elif total <= 19:
            sev = "lindrig"
        elif total <= 34:
            sev = "mattlig"
        else:
            sev = "svar"
        suic = "ja" if scores[8] >= 4 else "nej"

        missing = rng.random() < 0.12
        omitted = rng.randrange(9) if missing else None

        rows = [
            f"| {label} | {'obesvarad' if i == omitted else f'{sc} p'} |"
            for i, (label, sc) in enumerate(zip(ITEMS, scores))
        ]
        prompt = (
            f"Du arbetar som legitimerad psykolog ({psych.name}) i {psych.kommun} ({psych.lan}) och sammanställer "
            f"ett ifyllt MADRS-S-formulär för patienten {patient.name}, {patient.age} år.\n\n"
            "| Fråga | Skattad poäng (0–6) |\n|---|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + MADRS_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"totalpoang": total, "svarighetsgrad": sev, "suicidriskbedomning": suic}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2241", "isced_f": "0915", "task_catalogue_id": "2241-03",
             "persona_uuids": [psych.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return PsykologMadrsBedomning()
