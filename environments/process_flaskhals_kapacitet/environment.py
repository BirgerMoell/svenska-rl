"""Flaskhalsanalys och processkapacitet i verksamhetsutveckling (SSYK 2421, ISCED-F 0413).

Grounded in `task_catalogue` blueprint `2421-02` (Lednings- och organisationsutvecklare,
482 SCB personas: "Kartlägger och designar affärsprocesser och arbetsflöden")
+ `naiss-se/swedish-personas-v3`.
Given 4 sequential workflow stages (each with staff count and cycle time per case in minutes)
over an 8-hour (480 min) shift, computes each stage's daily capacity (`floor(staff * 480 / cycle_min)`),
identifies the bottleneck stage (`flaskhals`), and returns maximum daily throughput.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

PROC_RULES = """Regler för process- och flaskhalsanalys (8-timmars arbetsdag = 480 minuter):
1. För varje processteg gäller: `kapacitet_per_dag = floor((antal_handlaggare × 480) / handlaggningstid_min)`.
2. Eftersom varje ärende måste passera samtliga 4 steg i serie begränsas hela processens maxkapacitet (`max_arenden_per_dag`) av det steg som har **lägst** `kapacitet_per_dag`.
3. `flaskhals` = namnet på det processteg som har lägst kapacitet.
Returnera ett JSON-objekt med nycklarna `"flaskhals"` (stegets exakta namn) och `"max_arenden_per_dag"` (heltal).
"""

STAGES = ["Mottagning", "Komplettering", "Utredning", "Beslut"]


class ProcessFlaskhalsKapacitet(TypedEnvironment):
    id = "process_flaskhals_kapacitet"
    abstention = True

    def generate(self, rng):
        dev = sample_persona(rng, split=self._split, ssyk_prefix=("242", "121", "241"))

        # Ensure a unique strict minimum capacity so bottleneck is unambiguous
        while True:
            rows_data = []
            caps = []
            for st in STAGES:
                staff = rng.randint(1, 5)
                cyc = rng.choice([8, 10, 12, 15, 16, 20, 24, 30, 40])
                cap = (staff * 480) // cyc
                rows_data.append((st, staff, cyc, cap))
                caps.append(cap)
            min_cap = min(caps)
            if caps.count(min_cap) == 1:
                break

        bottleneck = next(st for st, _, _, c in rows_data if c == min_cap)

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(rows_data)) if missing else None

        rows = [
            f"| {st} | {staff} st | {'tidsmätning saknas' if i == omitted else f'{cyc} min/ärende'} |"
            for i, (st, staff, cyc, _) in enumerate(rows_data)
        ]
        prompt = (
            f"Du arbetar som verksamhetsutvecklare ({dev.name}) i {dev.kommun} ({dev.lan}) och analyserar "
            "kapaciteten i en seriell ärendeprocess (480 arbetsminuter per handläggare och dag).\n\n"
            "| Processteg | Antal handläggare | Handläggningstid |\n|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + PROC_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"flaskhals": bottleneck, "max_arenden_per_dag": min_cap}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2421", "isced_f": "0413", "task_catalogue_id": "2421-02",
             "persona_uuids": [dev.uuid], "unanswerable": missing},
        )


def create():
    return ProcessFlaskhalsKapacitet()
