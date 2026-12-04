"""Service- och reservdelsoffert på svensk bilverkstad (SSYK 7231, ISCED-F 0732).

Grounded in `task_catalogue` blueprint `7231-08` (Motorfordonsmekaniker: "Hanterar
beställning, lagerhållning och försäljning av reservdelar och tillbehör till kunder")
+ `naiss-se/swedish-personas-v3`.
Computes customer quote incl. 25% VAT with spare-parts markup, hourly labor, fixed
environmental fee, and optional warranty-covered parts exclusion.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

AUTO_RULES = """Regler för verkstadsoffert:
1. Reservdelar som omfattas av garanti (`garanti == "ja"`) debiteras kunden **0,00 kr**.
2. Övriga reservdelar debiteras kunden med inköpspris + angivet procentuellt påslag (avrundas per rad till hela ören, 0,5 öre uppåt).
3. Arbetskostnad = antal timmar × timpris exkl. moms. Miljöavgift läggs till exkl. moms.
4. Lägg på **25 % moms** på totalsumman exkl. moms (avrundas till hela ören, 0,5 öre uppåt).
Vad blir kundens totalbelopp inklusive moms?
"""

PARTS = [
    ("Bromsskivor fram (par)", 115000),
    ("Bromsbelägg sats", 54000),
    ("Oljefilter", 18500),
    ("Motorolja 5W-30 (5 L)", 62000),
    ("Tändstift (4 st)", 48000),
    ("Batteri 12V 70Ah", 139000),
]


class BilverkstadReservdelOffert(TypedEnvironment):
    id = "bilverkstad_reservdel_offert"
    abstention = True

    def generate(self, rng):
        mech = sample_persona(rng, split=self._split, ssyk_prefix=("723", "722"))
        owner = sample_persona(rng, split=self._split, exclude_uuids={mech.uuid})

        chosen = rng.sample(PARTS, k=rng.randint(3, 4))
        markup_pct = rng.choice([20, 25, 30, 35])
        hours = rng.choice([1, 2, 3, 4])
        hourly_ex = rng.choice([98000, 108000, 118000, 125000])
        env_fee_ex = rng.choice([15000, 19500, 25000])

        part_rows = []
        parts_ex = 0
        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        for i, (name, buy_price) in enumerate(chosen):
            warranty = i == 0 and rng.random() < 0.45
            if not warranty:
                parts_ex += buy_price + round_half_up(buy_price * markup_pct, 100)
            p_str = "leverantörspris saknas" if i == omitted else fmt.money(buy_price)
            part_rows.append(f"| {name} | {p_str} | {'ja' if warranty else 'nej'} |")

        total_ex = parts_ex + hours * hourly_ex + env_fee_ex
        total_inc = total_ex + round_half_up(total_ex * 25, 100)

        prompt = (
            f"Du arbetar som bilmekaniker/servicerådgivare ({mech.name}) på en verkstad i {mech.kommun} ({mech.lan}) "
            f"och räknar ut en offert åt bilägaren {owner.name}.\n\n"
            f"- Reservdelspåslag: {markup_pct} %\n"
            f"- Arbetstid: {hours} timmar à {fmt.money(hourly_ex)} exkl. moms\n"
            f"- Miljö- och förbrukningsavgift: {fmt.money(env_fee_ex)} exkl. moms\n\n"
            "| Reservdel | Inköpspris exkl. moms | Garanti |\n|---|---:|---|\n"
            + "\n".join(part_rows)
            + "\n\n"
            + AUTO_RULES
        )
        spec = {"type": "abstain"} if missing else {"type": "money", "value": total_inc}
        return TypedTask(
            prompt, spec, "money",
            {"ssyk_code": "7231", "isced_f": "0732", "task_catalogue_id": "7231-08",
             "persona_uuids": [mech.uuid, owner.uuid], "unanswerable": missing},
        )


def create():
    return BilverkstadReservdelOffert()
