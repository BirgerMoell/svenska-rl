"""Sjuklön och karensavdrag enligt svensk Sjuklönelag (SSYK 4112, ISCED-F 0415).

Grounded in `task_catalogue` blueprint `4112-01` (Löne- och personaladministratörer, 160 SCB
personas: "Genomföra lönekörningar och utbetalningar") + `naiss-se/swedish-personas-v3`.
Computes Swedish sick-leave payroll for 1–10 sick days: gross deduction, 80% sick pay,
20% *karensavdrag* on an average workweek's sick pay, and net sick pay paid out.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

SJUK_RULES = """Regler för sjuklön och karensavdrag (Sjuklönelagen, 40 h/vecka heltid):
1. `timlon` = `manadslon / 160` (alla månadslöner i dessa uppgifter är jämnt delbara med 160).
2. `brutto_sjuklon` = `80 % × sjuktimmar × timlon` (avrundat till hela ören, 0,5 öre uppåt).
3. `karensavdrag` = `20 %` av en genomsnittlig veckas sjuklön (`20 % × (80 % × 40 × timlon)` = `6,4 × timlon`, avrundat till hela ören, 0,5 öre uppåt), men **aldrig mer än `brutto_sjuklon`**.
4. `utbetald_sjuklon` = `brutto_sjuklon - karensavdrag`.
Returnera ett JSON-objekt med nycklarna `"karensavdrag"` och `"utbetald_sjuklon"` (belopp i kronor).
"""


class LoneadminSjuklonKarens(TypedEnvironment):
    id = "loneadmin_sjuklon_karens"
    abstention = True

    def generate(self, rng):
        payroll = sample_persona(rng, split=self._split, ssyk_prefix=("411", "242"))
        emp = sample_persona(rng, split=self._split, employed_only=True, exclude_uuids={payroll.uuid})

        hourly_kr = rng.choice([180, 200, 225, 250, 275, 300, 325, 350])
        monthly_ore = hourly_kr * 160 * 100
        hourly_ore = hourly_kr * 100
        sick_hours = rng.choice([4, 8, 16, 24, 32, 40, 48, 56])

        gross_sick = round_half_up(sick_hours * hourly_ore * 80, 100)
        raw_karens = round_half_up(40 * hourly_ore * 80 * 20, 10000)  # 6.4 * hourly_ore
        karens = min(raw_karens, gross_sick)
        net_sick = gross_sick - karens

        missing = rng.random() < 0.12
        omitted = rng.choice(["salary", "hours"]) if missing else None

        prompt = (
            f"Du arbetar som löneadministratör ({payroll.name}) i {payroll.kommun} ({payroll.lan}) och beräknar "
            f"sjuklön för den heltidsanställde {emp.name}.\n\n"
            f"- Månadslön (heltid 40 h/vecka): {'löneuppgift saknas' if omitted == 'salary' else fmt.money(monthly_ore)}\n"
            f"- Sjukfrånvaro under perioden (dag 1–14): {'timmar ej rapporterade' if omitted == 'hours' else f'{sick_hours} timmar'}\n\n"
            + SJUK_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"karensavdrag": {"money": karens}, "utbetald_sjuklon": {"money": net_sick}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "4112", "isced_f": "0415", "task_catalogue_id": "4112-01",
             "persona_uuids": [payroll.uuid, emp.uuid], "unanswerable": missing},
        )


def create():
    return LoneadminSjuklonKarens()
