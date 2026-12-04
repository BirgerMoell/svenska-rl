"""Kvartalsvis budgetavvikelse för marknads- och säljavdelning (SSYK 1252, ISCED-F 0413).

Grounded in `task_catalogue` blueprint `1252-02` (Försäljnings- och marknadschefer,
241 SCB personas: "Upprätta och förvalta årliga budgetar för marknadsföring och
försäljning") + `naiss-se/swedish-personas-v3`.
Computes total budget variance (`avvikelse = utfall - budget`, positive = overspend),
remaining annual budget, and count of cost lines exceeding their budget by > 10%.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

BUDGET_RULES = """Regler för budgetuppföljning (avdelningsbudget):
1. `total_avvikelse` = `totalt_utfall - total_budget` (positivt belopp betyder överskriden budget, negativt betyder under budget).
2. `kvar_av_arsbudget` = `arsbudget - totalt_utfall`.
3. `antal_overskridna_10pct` = antal kostnadsposter där `utfall > budget × 1,10` (strikt mer än 10 % över radens budget).
Returnera ett JSON-objekt med nycklarna `"total_avvikelse"` (kronor), `"kvar_av_arsbudget"` (kronor) och `"antal_overskridna_10pct"` (heltal).
"""

POSTS = ["Digital annonsering", "Mässor och event", "Byrå och produktion", "CRM- och analyslicenser", "Säljresor"]


class MarknadschefBudgetAvvikelse(TypedEnvironment):
    id = "marknadschef_budget_avvikelse"
    abstention = True

    def generate(self, rng):
        mgr = sample_persona(rng, split=self._split, ssyk_prefix=("125", "122", "243"))
        chosen = rng.sample(POSTS, k=4)
        tot_b, tot_a, over10 = 0, 0, 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        for i, name in enumerate(chosen):
            b = rng.randint(60, 240) * 100000  # 60k - 240k kr in öre
            factor = rng.choice([85, 95, 100, 108, 115, 125])
            a = b * factor // 100
            tot_b += b
            tot_a += a
            if a * 100 > b * 110:
                over10 += 1
            a_str = "bokföringsutfall saknas" if i == omitted else fmt.money(a)
            rows.append(f"| {name} | {fmt.money(b)} | {a_str} |")

        annual_budget = tot_b * 4
        variance = tot_a - tot_b
        rem_annual = annual_budget - tot_a

        prompt = (
            f"Du arbetar som marknads- och försäljningschef ({mgr.name}) i {mgr.kommun} ({mgr.lan}) "
            "och gör Q1-uppföljning mot avdelningsbudgeten.\n"
            f"- Total årsbudget (Q1–Q4): **{fmt.money(annual_budget)}**.\n\n"
            "| Kostnadspost | Budget Q1 | Utfall Q1 |\n|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + BUDGET_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "total_avvikelse": {"money": variance},
                    "kvar_av_arsbudget": {"money": rem_annual},
                    "antal_overskridna_10pct": over10,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "1252", "isced_f": "0413", "task_catalogue_id": "1252-02",
             "persona_uuids": [mgr.uuid], "unanswerable": missing},
        )


def create():
    return MarknadschefBudgetAvvikelse()
