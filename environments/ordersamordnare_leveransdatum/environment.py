"""Leveransdatum i svenska arbetsdagar för ordersamordnare (SSYK 3324, ISCED-F 0416).

Grounded in `task_catalogue` blueprint `3324-01` (Ordersamordnare m.fl., 195 SCB personas:
"Mottaga och registrera kundorder i affärssystemet för att initiera leveransprocessen")
+ `svrl.kontoret.kalender` + `naiss-se/swedish-personas-v3`.
Computes promised delivery date (`leveransdatum`) by adding production lead time +
freight transit days in Swedish working days (skipping weekends & Swedish holidays).
"""
from __future__ import annotations

import datetime as dt

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import kalender
from svrl.kontoret.personas import sample_persona

ORDER_RULES = """Regler för leveransbekräftelse (svenska arbetsdagar):
1. Om beställningen kom in efter bryttiden kl. `14:00` räknas ordermottagningsdagen som **nästa svenska arbetsdag**; annars räknas beställningsdagen (om den är en arbetsdag, annars nästa arbetsdag).
2. Total ledtid = `produktion_arbetsdagar + frakt_arbetsdagar`.
3. `leveransdatum` = `start_arbetsdag` + total ledtid räknat i **svenska arbetsdagar** (måndag–fredag exkl. svenska helgdagar, midsommarafton, julafton och nyårsafton).
Vilket leveransdatum ska bekräftas till kunden?
"""


class OrdersamordnareLeveransdatum(TypedEnvironment):
    id = "ordersamordnare_leveransdatum"
    abstention = True

    def generate(self, rng):
        coord = sample_persona(rng, split=self._split, ssyk_prefix=("332", "432", "411"))
        customer = sample_persona(rng, split=self._split, exclude_uuids={coord.uuid})

        order_date = dt.date(2026, 1, 5) + dt.timedelta(days=rng.randint(0, 340))
        while not kalender.is_working_day(order_date):
            order_date += dt.timedelta(days=1)
        hour = rng.choice([9, 11, 13, 14, 15, 16])
        minute = rng.choice([0, 15, 30, 45])
        after_cutoff = (hour, minute) > (14, 0)

        start_day = kalender.add_working_days(order_date, 1) if after_cutoff else order_date
        prod_days = rng.randint(2, 8)
        ship_days = rng.randint(1, 4)
        delivery = kalender.add_working_days(start_day, prod_days + ship_days).isoformat()

        missing = rng.random() < 0.12
        omitted = rng.choice(["time", "prod"]) if missing else None

        prompt = (
            f"Du arbetar som ordersamordnare ({coord.name}) i {coord.kommun} ({coord.lan}) och bekräftar "
            f"leveransdatum till kunden {customer.name} ({customer.kommun}).\n\n"
            f"- Orderdatum: {order_date.isoformat()}\n"
            f"- Klockslag då ordern togs emot: {'tidsstämpel saknas' if omitted == 'time' else f'{hour:02d}:{minute:02d}'}\n"
            f"- Produktionsledtid: {'saknas från produktion' if omitted == 'prod' else f'{prod_days} svenska arbetsdagar'}\n"
            f"- Frakttid: {ship_days} svenska arbetsdagar\n\n"
            + ORDER_RULES
        )
        spec = {"type": "abstain"} if missing else {"type": "date", "value": delivery}
        return TypedTask(
            prompt, spec, "date",
            {"ssyk_code": "3324", "isced_f": "0416", "task_catalogue_id": "3324-01",
             "persona_uuids": [coord.uuid, customer.uuid], "unanswerable": missing},
        )


def create():
    return OrdersamordnareLeveransdatum()
