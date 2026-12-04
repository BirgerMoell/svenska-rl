"""Bemannings- och timbudget för svensk butikschef (SSYK 5221, ISCED-F 0416).

Grounded in `task_catalogue` blueprint `5221-01` (Säljande butikschefer, 153 SCB personas:
"Planera och schemalägga personalens arbetstider för att säkerställa rätt bemanning")
+ `naiss-se/swedish-personas-v3`.
Computes total scheduled hours (subtracting unpaid 30-min lunch break on shifts >= 6h),
variance against weekly hour budget, and count of staff exceeding 40h/week.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona, sample_personas

STORE_RULES = """Regler för bemanningsplan (Handels kollektivavtal):
1. För varje anställds pass som är minst 6 timmar långt dras **0,5 timme** obetald lunchrast bort (anges här direkt som antal pass >= 6 h).
2. `betalda_timmar` för en anställd = `bruttotimmar - (antal_lunchpass × 0,5)` (alla värden i tabellen ger jämna heltal eller .5; totalen avrundas ej utan anges i halva timmar: räkna i **minuter** för enkelhet eller multiplicera med 60 -> i denna uppgift har varje anställd ett jämnt antal lunchpass så alla timmar är heltal!).
3. `totala_betalda_timmar` = summan av alla anställdas betalda timmar (heltal).
4. `timavvikelse` = `totala_betalda_timmar - timbudget` (positivt = över budget).
5. `antal_overtid_40h` = antal anställda vars egna `betalda_timmar > 40`.
Returnera ett JSON-objekt med nycklarna `"totala_betalda_timmar"`, `"timavvikelse"` och `"antal_overtid_40h"` (heltal).
"""


class ButikschefBemanningTimbudget(TypedEnvironment):
    id = "butikschef_bemanning_timbudget"
    abstention = True

    def generate(self, rng):
        mgr = sample_persona(rng, split=self._split, ssyk_prefix=("522", "172"))
        staff = sample_personas(rng, 5, split=self._split, exclude_uuids={mgr.uuid})
        budget = rng.choice([150, 165, 180, 195])

        tot_paid = 0
        over40 = 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(5) if missing else None

        for i, p in enumerate(staff):
            lunches = rng.choice([2, 4, 4, 4])  # even -> lunch*0.5 is integer hours
            gross = rng.choice([24, 32, 38, 40, 42, 44, 46])
            paid = gross - (lunches // 2)
            tot_paid += paid
            if paid > 40:
                over40 += 1
            g_str = "schema saknas" if i == omitted else f"{gross} h"
            rows.append(f"| {p.name} | {g_str} | {lunches} st |")

        diff = tot_paid - budget
        prompt = (
            f"Du arbetar som butikschef ({mgr.name}) i {mgr.kommun} ({mgr.lan}) och stämmer av "
            f"veckans bemanningsschema mot timbudgeten (**{budget} betalda timmar**).\n\n"
            "| Anställd | Schemalagda bruttotimmar | Antal pass >= 6 h (0,5 h obetald lunch/pass) |\n|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + STORE_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"totala_betalda_timmar": tot_paid, "timavvikelse": diff, "antal_overtid_40h": over40}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5221", "isced_f": "0416", "task_catalogue_id": "5221-01",
             "persona_uuids": [mgr.uuid, *(p.uuid for p in staff)], "unanswerable": missing},
        )


def create():
    return ButikschefBemanningTimbudget()
