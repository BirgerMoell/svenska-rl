"""Skadereglering i svensk hemförsäkring med åldersavdrag och självrisk (SSYK 3312, ISCED-F 0412).

Grounded in `naiss-se/swedish-personas-v3`.
Computes Swedish home-insurance payout across damaged items: applies age-bracket
depreciation (*åldersavdrag*) per item, subtracts policy deductible (*självrisk*),
and caps at max policy payout (`maxbelopp`).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

INS_RULES = """Regler för skadereglering (svensk hemförsäkring):
1. Åldersavdrag på nypriset per skadat föremål (baserat på föremålets ålder i hela år):
   - `0–1 år`: **0 %** avdrag (ersättningsvärde = 100 % av nypris)
   - `2–3 år`: **20 %** avdrag (80 % av nypris)
   - `4–5 år`: **40 %** avdrag (60 % av nypris)
   - `6 år eller äldre`: **60 %** avdrag (40 % av nypris)
   Avrunda varje föremåls ersättningsvärde till hela ören (0,5 öre uppåt).
2. Summera ersättningsvärdet för alla föremål (`totalt_varde`), dra av grundsjälvrisken (`sjalvrisk`) och begränsa till försäkringens maxbelopp (`maxbelopp`):
   `utbetalning = min(maxbelopp, max(0, totalt_varde - sjalvrisk))`.
Vilket belopp ska betalas ut till försäkringstagaren?
"""

ITEMS = [
    ("Bärbar dator", 1290000),
    ("Elcykel", 1850000),
    ("Mobiltelefon", 990000),
    ("TV 55 tum", 850000),
    ("Systemkamera", 1450000),
    ("Diskmaskin", 720000),
]


def _age_pct(age: int) -> int:
    if age <= 1:
        return 0
    if age <= 3:
        return 20
    if age <= 5:
        return 40
    return 60


class ForsakringSkadereglering(TypedEnvironment):
    id = "forsakring_skadereglering"
    abstention = True

    def generate(self, rng):
        adjuster = sample_persona(rng, split=self._split, ssyk_prefix=("331", "241", "335"))
        holder = sample_persona(rng, split=self._split, exclude_uuids={adjuster.uuid})

        chosen = rng.sample(ITEMS, k=rng.randint(2, 4))
        deductible = rng.choice([150000, 180000, 200000, 300000])
        max_cap = rng.choice([2500000, 3500000, 5000000])

        total_val = 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        for i, (name, base_p) in enumerate(chosen):
            price = base_p + rng.choice([-100000, 0, 150000])
            age = rng.randint(0, 8)
            dep = _age_pct(age)
            val = price - round_half_up(price * dep, 100)
            total_val += val
            a_str = "inköpsår/ålder saknas" if i == omitted else f"{age} år"
            rows.append(f"| {name} | {fmt.money(price)} | {a_str} |")

        payout = min(max_cap, max(0, total_val - deductible))
        prompt = (
            f"Du arbetar som skadereglerare ({adjuster.name}) på ett svenskt försäkringsbolag i {adjuster.kommun} "
            f"och reglerar en hemförsäkringsskada för {holder.name} ({holder.kommun}).\n\n"
            f"- Grundsjälvrisk: {fmt.money(deductible)}\n"
            f"- Maxbelopp för skadetypen: {fmt.money(max_cap)}\n\n"
            "| Skadat föremål | Nypris | Ålder |\n|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + INS_RULES
        )
        spec = {"type": "abstain"} if missing else {"type": "money", "value": payout}
        return TypedTask(
            prompt, spec, "money",
            {"ssyk_code": "3312", "isced_f": "0412", "persona_uuids": [adjuster.uuid, holder.uuid], "unanswerable": missing},
        )


def create():
    return ForsakringSkadereglering()
