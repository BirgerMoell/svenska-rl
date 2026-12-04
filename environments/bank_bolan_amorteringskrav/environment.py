"""Svenskt amorteringskrav för bolån enligt Finansinspektionen (SSYK 3312, ISCED-F 0412).

Grounded in `naiss-se/swedish-personas-v3`.
Applies Swedish *Finansinspektionen* mortgage amortization rules:
- LTV (*belåningsgrad* = loan / market_value): > 70% -> 2%/yr; > 50% and <= 70% -> 1%/yr; <= 50% -> 0%/yr.
- DTI (*skuldkvot* = loan / gross_annual_income): > 4.5 -> +1% extra per year.
- Monthly amortization = `loan * total_pct / 100 / 12` rounded half-up to whole kronor.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

BOLAN_RULES = """Regler för svenskt amorteringskrav (Finansinspektionen):
1. **Belåningsgrad** = `bolan / bostadens_marknadsvarde`:
   - Strikt över 70 % (`> 70 %`): **2 %** årlig grundamortering
   - Strikt över 50 % upp till och med 70 % (`50 % < belaningsgrad <= 70 %`): **1 %** årlig grundamortering
   - Upp till och med 50 % (`<= 50 %`): **0 %** grundamortering
2. **Skuldkvot** = `bolan / hushallets_bruttoarsinkomst`:
   - Strikt över 4,5 (`> 4,5`): **+1 %** extra årlig amortering (skärpt amorteringskrav)
   - Upp till och med 4,5 (`<= 4,5`): **0 %** extra amortering
3. Total årlig amorteringsprocent (`amortering_procent`) = grundamortering + extra amortering (heltal: `0`, `1`, `2` eller `3`).
4. Månadsamortering (`manadsamortering`) = `(bolan × amortering_procent / 100) / 12`, avrundat till hela kronor (0,50 kr uppåt).
Returnera ett JSON-objekt med nycklarna `"amortering_procent"` (heltal) och `"manadsamortering"` (belopp i kronor).
"""


class BankBolanAmorteringskrav(TypedEnvironment):
    id = "bank_bolan_amorteringskrav"
    abstention = True

    def generate(self, rng):
        advisor = sample_persona(rng, split=self._split, ssyk_prefix=("331", "241"))
        borrower = sample_persona(rng, split=self._split, min_age=25, exclude_uuids={advisor.uuid})

        value_kr = rng.choice([2000000, 2500000, 3000000, 3600000, 4200000, 5000000, 6000000])
        ltv_pct = rng.choice([45, 50, 55, 65, 70, 75, 80, 85])
        loan_kr = value_kr * ltv_pct // 100
        # Choose income to cover both <= 4.5 and > 4.5 cleanly
        dti_target = rng.choice([3.6, 4.2, 4.5, 4.8, 5.2])
        income_kr = int(round(loan_kr / dti_target / 10000.0) * 10000)

        # Exact integer comparisons: loan/value > 70/100 <-> loan*100 > value*70
        if loan_kr * 100 > value_kr * 70:
            base_pct = 2
        elif loan_kr * 100 > value_kr * 50:
            base_pct = 1
        else:
            base_pct = 0

        # loan/income > 4.5 <-> loan*2 > income*9
        extra_pct = 1 if loan_kr * 2 > income_kr * 9 else 0
        total_pct = base_pct + extra_pct
        monthly_kr = round_half_up(loan_kr * total_pct, 1200)
        monthly_ore = monthly_kr * 100

        missing = rng.random() < 0.12
        omitted = rng.choice(["value", "income"]) if missing else None

        prompt = (
            f"Du arbetar som bolånerådgivare ({advisor.name}) på en svensk bank i {advisor.kommun} ({advisor.lan}).\n"
            f"Låntagare: {borrower.name}, {borrower.age} år ({borrower.kommun}).\n\n"
            "Kreditunderlag:\n"
            f"- Bostadens marknadsvärde: {'värdering saknas' if omitted == 'value' else fmt.money(value_kr * 100)}\n"
            f"- Sökt bolån: {fmt.money(loan_kr * 100)}\n"
            f"- Hushållets bruttoårsinkomst: {'inkomstuppgift saknas' if omitted == 'income' else fmt.money(income_kr * 100)}\n\n"
            + BOLAN_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"amortering_procent": total_pct, "manadsamortering": {"money": monthly_ore}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3312", "isced_f": "0412", "persona_uuids": [advisor.uuid, borrower.uuid], "unanswerable": missing},
        )


def create():
    return BankBolanAmorteringskrav()
