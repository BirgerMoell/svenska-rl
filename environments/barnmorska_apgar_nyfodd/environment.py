"""APGAR-bedömning av nyfött barn på svensk förlossning (SSYK 2222, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `2222-06` (Barnmorskor, 50 SCB personas:
"Dokumenterar patientmöten, medicinska åtgärder och vårdplaner i journalsystem")
+ `naiss-se/swedish-personas-v3`.
Computes standard 5-criterion APGAR score (0–10) and Swedish clinical classification.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

APGAR_CRITERIA = [
    ("Hjärtfrekvens", [("ingen puls", 0), ("< 100 slag/min", 1), (">= 100 slag/min", 2)]),
    ("Andning", [("ingen andning", 0), ("långsam/oregelbunden", 1), ("god, kraftigt skrik", 2)]),
    ("Muskeltonus", [("slapp", 0), ("viss flexion i extremiteter", 1), ("aktiva rörelser", 2)]),
    ("Retbarhet", [("ingen reaktion", 0), ("grimas", 1), ("skrik/hosta", 2)]),
    ("Hudfärg", [("blek/blå över hela kroppen", 0), ("rosa kropp, blå extremiteter", 1), ("helt rosa", 2)]),
]

APGAR_RULES = """Regler för APGAR-poäng (svensk förlossningsvård):
- Hjärtfrekvens: `ingen puls` = 0 p | `< 100 slag/min` = 1 p | `>= 100 slag/min` = 2 p
- Andning: `ingen andning` = 0 p | `långsam/oregelbunden` = 1 p | `god, kraftigt skrik` = 2 p
- Muskeltonus: `slapp` = 0 p | `viss flexion i extremiteter` = 1 p | `aktiva rörelser` = 2 p
- Retbarhet: `ingen reaktion` = 0 p | `grimas` = 1 p | `skrik/hosta` = 2 p
- Hudfärg: `blek/blå över hela kroppen` = 0 p | `rosa kropp, blå extremiteter` = 1 p | `helt rosa` = 2 p
- Klinisk bedömning (`bedomning`): `7–10 p` -> `"normal"`, `4–6 p` -> `"behover_stod"`, `0–3 p` -> `"akut_aterupplivning"`.
Returnera ett JSON-objekt med nycklarna `"apgar_poang"` (heltal) och `"bedomning"`.
"""


class BarnmorskaApgarNyfodd(TypedEnvironment):
    id = "barnmorska_apgar_nyfodd"
    abstention = True

    def generate(self, rng):
        midwife = sample_persona(rng, split=self._split, ssyk_prefix=("222", "532"))
        tier = rng.choice(["normal", "support", "acute"])
        chosen = []
        for name, opts in APGAR_CRITERIA:
            if tier == "normal":
                chosen.append((name, rng.choice(opts[1:])))
            elif tier == "support":
                chosen.append((name, rng.choice(opts)))
            else:
                chosen.append((name, rng.choice(opts[:2])))

        total = sum(pts for _, (_, pts) in chosen)
        cls = "normal" if total >= 7 else ("behover_stod" if total >= 4 else "akut_aterupplivning")

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        rows = [
            f"- {name}: {'ej bedömd' if i == omitted else desc}"
            for i, (name, (desc, _)) in enumerate(chosen)
        ]
        prompt = (
            f"Du arbetar som legitimerad barnmorska ({midwife.name}) på förlossningsavdelningen i {midwife.kommun} ({midwife.lan}) "
            "och gör en 5-minuters APGAR-bedömning av ett nyfött barn.\n\n"
            + "\n".join(rows)
            + "\n\n"
            + APGAR_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"apgar_poang": total, "bedomning": cls}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2222", "isced_f": "0913", "task_catalogue_id": "2222-06",
             "persona_uuids": [midwife.uuid], "unanswerable": missing},
        )


def create():
    return BarnmorskaApgarNyfodd()
