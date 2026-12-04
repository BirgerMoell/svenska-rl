"""Betygssättning enligt Skolverkets kriterieregler (SSYK 2341, ISCED-F 0113).

Grounded in `task_catalogue` blueprint `2341-04` (Grundskollärare: "Sätta betyg och skriva
omdömen för eleverna baserat på uppnådda mål") and `naiss-se/swedish-personas-v3`.
Determines final Swedish grades (A, B, C, D, E, F, or "-") for 4-6 students across 5
assessment criteria; ~12% of tasks omit one student's criterion row -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona, sample_personas

SUBJECTS = [
    ("Matematik", ["Begrepp", "Metod", "Problemlösning", "Resonemang", "Kommunikation"]),
    ("Svenska", ["Läsförståelse", "Skrivande", "Språkbruk", "Muntlig framställning", "Källkritik"]),
    ("Samhällskunskap", ["Samhällsanalys", "Källgranskning", "Demokrati och rätt", "Ekonomi", "Argumentation"]),
    ("Biologi", ["Systematiska undersökningar", "Ekologi", "Kropp och hälsa", "Genetik", "Källkritik"]),
    ("Engelska", ["Hörförståelse", "Läsförståelse", "Skriftlig produktion", "Muntlig interaktion", "Språklig säkerhet"]),
]

GRADE_RULES = """Regler för betygssättning (Skolverkets betygssteg):
Varje kriterium bedöms som `ej uppnått`, `E`, `C`, `A` eller `saknar underlag`.
- Om minst ett kriterium har `saknar underlag` (t.ex. p.g.a. frånvaro): betyget blir `"-"` (streck).
- Annars om minst ett kriterium är `ej uppnått`: betyget blir `"F"`.
- Annars om samtliga kriterier är `A`: betyget blir `"A"`.
- Annars om samtliga kriterier är minst `C` och fler än hälften (minst 3 av 5) är `A`: betyget blir `"B"`.
- Annars om samtliga kriterier är minst `C`: betyget blir `"C"`.
- Annars om samtliga kriterier är minst `E` och fler än hälften (minst 3 av 5) är minst `C` (dvs. `C` eller `A`): betyget blir `"D"`.
- Annars (samtliga kriterier är minst `E`): betyget blir `"E"`.
"""


def compute_grade(levels: list[str]) -> str:
    if any(x == "saknar underlag" for x in levels):
        return "-"
    if any(x == "ej uppnått" for x in levels):
        return "F"
    n = len(levels)
    if all(x == "A" for x in levels):
        return "A"
    if all(x in ("C", "A") for x in levels):
        if sum(x == "A" for x in levels) > n / 2:
            return "B"
        return "C"
    if sum(x in ("C", "A") for x in levels) > n / 2:
        return "D"
    return "E"


class SkolaBetygsbedomning(TypedEnvironment):
    id = "skola_betygsbedomning"
    abstention = True

    def generate(self, rng):
        teacher = sample_persona(rng, split=self._split, ssyk_prefix=("234", "233", "232"))
        n_students = rng.randint(4, 6)
        students = sample_personas(rng, n_students, split=self._split, exclude_uuids={teacher.uuid})
        subject, criteria = rng.choice(SUBJECTS)

        # Ensure diverse grade outcomes across students
        profiles = [
            ["A", "A", "A", "A", "A"],
            ["A", "A", "A", "C", "C"],
            ["C", "C", "C", "A", "C"],
            ["C", "C", "A", "E", "E"],
            ["E", "E", "C", "E", "E"],
            ["E", "C", "ej uppnått", "E", "C"],
            ["C", "A", "saknar underlag", "C", "E"],
        ]

        missing_doc = rng.random() < 0.12
        omitted_idx = rng.randrange(n_students) if missing_doc else None

        rows = []
        expected = {}
        used_names = set()
        for i, st in enumerate(students):
            label = st.name
            if label in used_names:
                label = f"{st.name} ({i + 1})"
            used_names.add(label)

            base = list(rng.choice(profiles))
            rng.shuffle(base)
            # Slight random perturbation
            if rng.random() < 0.35 and "saknar underlag" not in base:
                idx = rng.randrange(len(base))
                base[idx] = rng.choice(["ej uppnått", "E", "C", "A"])

            if i == omitted_idx:
                cells = ["*bedömningsmatris saknas*"] + ["—"] * (len(criteria) - 1)
            else:
                cells = base
                expected[label] = compute_grade(base)
            rows.append(f"| {label} | " + " | ".join(cells) + " |")

        header = "| Elev | " + " | ".join(criteria) + " |"
        sep = "|---|" + "|".join(["---"] * len(criteria)) + "|"
        prompt = (
            f"Du arbetar som grundskollärare ({teacher.name}) i {teacher.kommun} ({teacher.lan}) "
            f"och ska sätta terminsbetyg i ämnet **{subject}**.\n\n"
            f"{header}\n{sep}\n" + "\n".join(rows) + "\n\n"
            + GRADE_RULES
            + '\nReturnera ett JSON-objekt som mappar varje elevs exakta namn till terminsbetyget '
            '(`"A"`, `"B"`, `"C"`, `"D"`, `"E"`, `"F"` eller `"-"`).'
        )

        spec = {"type": "abstain"} if missing_doc else {"type": "mapping", "value": expected}
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "2341",
                "isced_f": "0113",
                "subject": subject,
                "students": n_students,
                "persona_uuids": [teacher.uuid, *(s.uuid for s in students)],
                "unanswerable": missing_doc,
            },
        )


def create():
    return SkolaBetygsbedomning()
