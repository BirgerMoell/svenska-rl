"""Faktureringsunderlag för anläggningsmaskinförare (SSYK 8342, ISCED-F 1041).

Grounded in `task_catalogue` blueprint `8342-09` (Anläggningsmaskinförare m.fl., 245 SCB
personas: "Dokumenterar utförda arbetstimmar och maskintimmar i tidrapporteringssystem
för fakturering och projektuppföljning") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

MASKIN_RULES = """Regler för faktureringsunderlag (entreprenadmaskin):
1. Summera ordinarie maskintimmar och övertidstimmar över samtliga arbetsdagar.
2. Maskinkostnad exkl. moms = `(ordinarie_timmar × timpris) + (overtid_timmar × timpris × 1,50)` (avrundat till hela ören, 0,5 öre uppåt).
3. Lägg till drivmedelstillägg (angiven procent på maskinkostnaden, avrundat till hela ören, 0,5 öre uppåt) samt fast etableringsavgift (exkl. moms).
4. Vad blir totalbeloppet **exklusive moms** att fakturera projektet?
"""


class AnlaggningsmaskinTidrapport(TypedEnvironment):
    id = "anlaggningsmaskin_tidrapport"
    abstention = True

    def generate(self, rng):
        op = sample_persona(rng, split=self._split, ssyk_prefix=("834", "833", "711"))
        machine = rng.choice(["Grävmaskin 14 ton", "Hjullastare L70", "Bandgrävare 22 ton", "Dumper 25 ton"])
        rate = rng.choice([95000, 105000, 118000, 132000])  # öre/tim
        diesel_pct = rng.choice([4, 6, 8, 10])
        setup_fee = rng.choice([350000, 480000, 620000])

        days = ["Måndag", "Tisdag", "Onsdag", "Torsdag", "Fredag"]
        n_days = rng.randint(3, 5)
        reg_tot, ot_tot = 0, 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(n_days) if missing else None

        for i in range(n_days):
            reg = rng.choice([6, 7, 8])
            ot = rng.choice([0, 0, 1, 2])
            reg_tot += reg
            ot_tot += ot
            r_str = "ej attesterat" if i == omitted else f"{reg} h"
            rows.append(f"| {days[i]} | {r_str} | {ot} h |")

        base_cost = reg_tot * rate + round_half_up(ot_tot * rate * 150, 100)
        diesel = round_half_up(base_cost * diesel_pct, 100)
        total_ex = base_cost + diesel + setup_fee

        prompt = (
            f"Du arbetar som anläggningsmaskinförare ({op.name}) i {op.kommun} ({op.lan}) och sammanställer "
            f"veckans faktureringsunderlag för **{machine}**.\n\n"
            f"- Ordinarie maskintimpris exkl. moms: {fmt.money(rate)}/tim\n"
            f"- Drivmedelstillägg: {diesel_pct} % på maskinkostnaden\n"
            f"- Fast etableringsavgift (transport av maskin): {fmt.money(setup_fee)} exkl. moms\n\n"
            "| Dag | Ordinarie timmar | Övertidstimmar |\n|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + MASKIN_RULES
        )
        spec = {"type": "abstain"} if missing else {"type": "money", "value": total_ex}
        return TypedTask(
            prompt, spec, "money",
            {"ssyk_code": "8342", "isced_f": "1041", "task_catalogue_id": "8342-09",
             "persona_uuids": [op.uuid], "unanswerable": missing},
        )


def create():
    return AnlaggningsmaskinTidrapport()
