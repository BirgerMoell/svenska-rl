"""Portionskalkyl och livsmedelsbudget i svenskt storkök (SSYK 5120, ISCED-F 1013).

Grounded in `task_catalogue` blueprint `5120-01` (Kockar och kallskänkor, 526 SCB personas:
"Planerar månadens matsedlar baserat på säsong, kostbehov och budget") + `naiss-se/swedish-personas-v3`.
Computes total ingredient cost for N portions (scaling grams/mL per portion to kg/L),
cost per portion (rounded half-up to öre), and whether the dish stays within budget cap.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

KOCK_RULES = """Regler för portionskalkyl (storkök/skolkök):
1. För varje råvara: `total_mangd_kg = (gram_per_portion × antal_portioner) / 1000`.
2. Råvarukostnad = `total_mangd_kg × pris_per_kg` (avrundas per rad till hela ören, 0,5 öre uppåt).
3. `totalkostnad` = summan av alla råvarukostnader.
4. `kostnad_per_portion` = `totalkostnad / antal_portioner` (avrundat till hela ören, 0,5 öre uppåt).
5. `inom_budget`: `"ja"` om `kostnad_per_portion <= budget_per_portion`; annars `"nej"`.
Returnera ett JSON-objekt med nycklarna `"totalkostnad"`, `"kostnad_per_portion"` (kronor) och `"inom_budget"` (`"ja"` eller `"nej"`).
"""

INGREDIENTS = [
    ("Kycklingfilé svensk", 120, 11500),
    ("Potatis fast", 200, 1800),
    ("Morötter", 80, 1600),
    ("Matlagningsgrädde", 60, 4200),
    ("Nötfärs svensk", 110, 13200),
    ("Pasta fullkorn", 90, 2900),
    ("Laxfilé", 115, 19500),
    ("Krossade tomater", 100, 2400),
]


class KockPortionKostnad(TypedEnvironment):
    id = "kock_portion_kostnad"
    abstention = True

    def generate(self, rng):
        chef = sample_persona(rng, split=self._split, ssyk_prefix=("512", "513"))
        portions = rng.choice([80, 120, 150, 200, 250, 300])
        chosen = rng.sample(INGREDIENTS, k=rng.randint(3, 4))
        budget = rng.choice([1800, 2200, 2600, 3200, 3800])  # öre/portion (18-38 kr)

        tot_cost = 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        for i, (name, g_per_p, price_kg) in enumerate(chosen):
            price = price_kg + rng.choice([-200, 0, 300])
            line_cost = round_half_up(g_per_p * portions * price, 1000)
            tot_cost += line_cost
            p_str = "grossistpris saknas" if i == omitted else f"{fmt.money(price)}/kg"
            rows.append(f"| {name} | {g_per_p} g | {p_str} |")

        per_p = round_half_up(tot_cost, portions)
        ok = "ja" if per_p <= budget else "nej"

        prompt = (
            f"Du arbetar som kock ({chef.name}) i ett skolkök/storkök i {chef.kommun} ({chef.lan}) "
            f"och kalkylerar dagens lunchrätt för **{portions} portioner**.\n"
            f"- Budgettak per portion: **{fmt.money(budget)}**.\n\n"
            "| Råvara | Mängd per portion | Inköpspris per kg |\n|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + KOCK_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"totalkostnad": {"money": tot_cost}, "kostnad_per_portion": {"money": per_p}, "inom_budget": ok}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5120", "isced_f": "1013", "task_catalogue_id": "5120-01",
             "persona_uuids": [chef.uuid], "unanswerable": missing},
        )


def create():
    return KockPortionKostnad()
