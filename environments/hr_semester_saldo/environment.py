"""Beräkning av semestersaldo enligt Semesterlagen (SSYK 2423/4416, ISCED-F 0413).

Grounded in `svenska-rl` starter task `hr-leave_balance` and `naiss-se/swedish-personas-v3`.
Tracks Swedish paid vacation days (`betalda_kvar`) and saved vacation days (`sparade_kvar`)
from a chronological event log: opening balances, vacation withdrawals (current-year days
consumed first, then saved days), sick leave during vacation (restores vacation days),
VAB during vacation (restores vacation days), and approved cancellation/rescheduling.
~12% omit the opening balance -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

import datetime as dt

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

HR_RULES = """Regler för semestersaldo (Semesterlagen):
1. Vid semesteruttag förbrukas alltid **årets betalda semesterdagar** först. Först när årets betalda dagar är slut (0) tas **sparade semesterdagar** i anspråk.
2. Om den anställde anmäler **sjukdom** eller **VAB** under pågående semester återförs exakt det angivna antalet dagar till semestersaldot: först återställs eventuellt förbrukade sparade dagar (upp till ingående sparat saldo), därefter årets betalda dagar.
3. En **avbokad semester** återför hela det avbokade uttaget på samma sätt.
4. En **extra tilldelning** (t.ex. avtalad semesterväxling) läggs till årets betalda semesterdagar.
"""


class HrSemesterSaldo(TypedEnvironment):
    id = "hr_semester_saldo"
    abstention = True

    def generate(self, rng):
        hr_staff = sample_persona(rng, split=self._split, ssyk_prefix=("242", "334", "411"))
        employee = sample_persona(rng, split=self._split, employed_only=True, exclude_uuids={hr_staff.uuid})

        opening_paid = rng.choice([25, 28, 30, 31])
        opening_saved = rng.randint(0, 12)
        paid = opening_paid
        saved = opening_saved

        def take(days: int):
            nonlocal paid, saved
            from_paid = min(paid, days)
            paid -= from_paid
            rem = days - from_paid
            from_saved = min(saved, rem)
            saved -= from_saved

        def restore(days: int):
            nonlocal paid, saved
            to_saved = min(opening_saved - saved, days)
            saved += to_saved
            paid += days - to_saved

        events = []
        cur_date = dt.date(2026, 4, 1)
        n_events = rng.randint(4, 6)
        last_take = 0
        for _ in range(n_events):
            cur_date += dt.timedelta(days=rng.randint(8, 32))
            kind = rng.choices(["uttag", "sjuk", "vab", "avbokning", "vaxling"], weights=[5, 2, 1, 1, 1])[0]
            total_avail = paid + saved
            if kind == "uttag" or last_take == 0:
                if total_avail <= 2:
                    kind = "vaxling"
                else:
                    d = rng.randint(2, min(15, total_avail))
                    take(d)
                    last_take = d
                    events.append(f"- {cur_date.isoformat()}: Semesteruttag godkänt, {d} dagar.")
                    continue
            if kind == "sjuk" and last_take >= 2:
                d = rng.randint(1, min(4, last_take))
                restore(d)
                last_take = max(0, last_take - d)
                events.append(f"- {cur_date.isoformat()}: Sjukanmälan under semester, {d} dagar återförs.")
            elif kind == "vab" and last_take >= 2:
                d = rng.randint(1, min(3, last_take))
                restore(d)
                last_take = max(0, last_take - d)
                events.append(f"- {cur_date.isoformat()}: VAB under semester, {d} dagar återförs.")
            elif kind == "avbokning" and last_take >= 2:
                d = rng.randint(1, min(5, last_take))
                restore(d)
                last_take = max(0, last_take - d)
                events.append(f"- {cur_date.isoformat()}: Avbokad semester (godkänd av chef), {d} dagar återförs.")
            else:
                d = rng.choice([3, 5, 6])
                paid += d
                events.append(f"- {cur_date.isoformat()}: Semesterväxling beviljad, +{d} betalda semesterdagar.")

        missing = rng.random() < 0.12
        opening_line = (
            "- Ingående saldo 2026-04-01: *uppgift saknas efter lönesystembyte*"
            if missing
            else f"- Ingående saldo 2026-04-01: {opening_paid} betalda semesterdagar, {opening_saved} sparade semesterdagar."
        )

        prompt = (
            f"Du arbetar som personaladministratör ({hr_staff.name}) i {hr_staff.kommun} ({hr_staff.lan}).\n"
            f"Anställd: {employee.name} ({employee.job_title or employee.occupation}).\n\n"
            "Händelselogg för semesterår 2026/2027:\n"
            f"{opening_line}\n"
            + "\n".join(events)
            + "\n\n"
            + HR_RULES
            + '\nBeräkna återstående saldo. Returnera ett JSON-objekt med nycklarna `"betalda_kvar"` '
            'och `"sparade_kvar"` (heltal).'
        )

        spec = {"type": "abstain"} if missing else {"type": "mapping", "value": {"betalda_kvar": paid, "sparade_kvar": saved}}
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "2423",
                "isced_f": "0413",
                "persona_uuids": [hr_staff.uuid, employee.uuid],
                "events": len(events),
                "unanswerable": missing,
            },
        )


def create():
    return HrSemesterSaldo()
