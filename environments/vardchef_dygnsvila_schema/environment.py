"""Kontroll av 11-timmars dygnsvila i vårdschema (SSYK 1512, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `1512-01` (Avdelnings- och enhetschefer inom hälsa
och sjukvård, 110 SCB personas: "Planera och schemalägga personalresurser för att säkerställa
lagstadgad bemanning och dygnsvila") + `naiss-se/swedish-personas-v3`.
Checks each nurse's consecutive shift pair (Day 1 end time -> Day 2 start time) against
Swedish *Arbetstidslagen* / SKR 11-hour daily rest rule (`vila_min >= 660`).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona, sample_personas

VILA_RULES = """Regler för dygnsvila (Arbetstidslagen / SKR:s 11-timmarsregel):
- Mellan slutet av dag 1:s pass och starten av dag 2:s pass måste varje medarbetare ha minst **11 timmar (660 minuter)** sammanhängande dygnsvila.
- Räkna vilan mellan `slut_dag1` och `start_dag2` (t.ex. `21:30` till `07:00` nästa morgon = `9 tim 30 min = 570 min` -> **brott**).
- Returnera ett JSON-objekt som mappar varje medarbetares exakta namn till `"godkand"` (vila >= 11 h) eller `"brott"` (vila < 11 h).
"""


class VardchefDygnsvilaSchema(TypedEnvironment):
    id = "vardchef_dygnsvila_schema"
    abstention = True

    def generate(self, rng):
        mgr = sample_persona(rng, split=self._split, ssyk_prefix=("151", "222"))
        n_staff = rng.randint(4, 5)
        nurses = sample_personas(rng, n_staff, split=self._split, exclude_uuids={mgr.uuid})

        pairs = [
            ("16:00", "07:00", True),   # 15h
            ("20:00", "07:00", True),   # 11h exact -> ok
            ("20:30", "07:30", True),   # 11h exact -> ok
            ("21:00", "07:00", False),  # 10h -> brott
            ("21:30", "07:00", False),  # 9.5h -> brott
            ("21:30", "08:30", True),   # 11h exact -> ok
            ("22:00", "08:00", False),  # 10h -> brott
            ("15:30", "07:00", True),   # 15.5h
        ]

        missing = rng.random() < 0.12
        omitted = rng.randrange(n_staff) if missing else None

        rows, expected = [], {}
        used = set()
        for i, p in enumerate(nurses):
            label = p.name if p.name not in used else f"{p.name} ({i + 1})"
            used.add(label)
            end1, start2, ok = rng.choice(pairs)
            expected[label] = "godkand" if ok else "brott"
            s2 = "ej schemalagd" if i == omitted else start2
            rows.append(f"| {label} | {end1} | {s2} |")

        prompt = (
            f"Du arbetar som avdelningschef ({mgr.name}) på en vårdavdelning i {mgr.kommun} ({mgr.lan}) "
            "och granskar morgondagens schema mot 11-timmarsregeln för dygnsvila.\n\n"
            "| Medarbetare | Sluttid dag 1 | Starttid dag 2 |\n|---|---|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + VILA_RULES
        )
        spec = {"type": "abstain"} if missing else {"type": "mapping", "value": expected}
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "1512", "isced_f": "0913", "task_catalogue_id": "1512-01",
             "persona_uuids": [mgr.uuid, *(p.uuid for p in nurses)], "unanswerable": missing},
        )


def create():
    return VardchefDygnsvilaSchema()
