"""Marknadsanalys: ROAS, CAC och kanalprioritering (SSYK 2431, ISCED-F 0414).

Grounded in `task_catalogue` blueprint `2431-01` (Marknadsanalytiker och marknadsförare,
270 SCB personas) + `naiss-se/swedish-personas-v3`.
Computes total ad spend, total revenue, blended ROAS (rounded to 2 decimals), and identifies
the channel with highest ROAS.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

MKT_RULES = """Regler för kampanjanalys (digital marknadsföring):
1. `total_roas` = `total_intakt / total_annonskostnad`, avrundat till 2 decimaler med punkt (t.ex. `"3.45"`, 0,005 uppåt).
2. `basta_kanal` = namnet på den kanal som har högst egen ROAS (`intakt / annonskostnad`).
3. `total_cac` = `total_annonskostnad / totalt_antal_nya_kunder`, avrundat till hela kronor (0,50 kr uppåt).
Returnera ett JSON-objekt med nycklarna `"total_roas"` (sträng med 2 decimaler), `"basta_kanal"` och `"total_cac"` (kronor).
"""

CHANNELS = ["Google Ads", "Meta Ads", "LinkedIn Ads", "TikTok Ads", "Nyhetsbrev"]


class MarknadKampanjRoas(TypedEnvironment):
    id = "marknad_kampanj_roas"
    abstention = True

    def generate(self, rng):
        analyst = sample_persona(rng, split=self._split, ssyk_prefix=("243", "332"))
        chosen = rng.sample(CHANNELS, k=rng.randint(3, 4))

        rows = []
        tot_spend = 0
        tot_rev = 0
        tot_cust = 0
        best_ch, best_ratio = None, -1.0
        used_ratios = set()

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        for i, ch in enumerate(chosen):
            while True:
                spend_kr = rng.randint(15, 85) * 1000
                mult_x10 = rng.randint(15, 65)
                if mult_x10 not in used_ratios:
                    used_ratios.add(mult_x10)
                    break
            rev_kr = spend_kr * mult_x10 // 10
            cust = rng.randint(12, 90)
            tot_spend += spend_kr
            tot_rev += rev_kr
            tot_cust += cust
            if mult_x10 > best_ratio:
                best_ratio = mult_x10
                best_ch = ch
            r_str = "spårning saknas" if i == omitted else fmt.money(rev_kr * 100)
            rows.append(f"| {ch} | {fmt.money(spend_kr * 100)} | {r_str} | {cust} st |")

        roas_x100 = round_half_up(tot_rev * 100, tot_spend)
        cac_kr = round_half_up(tot_spend, tot_cust)

        prompt = (
            f"Du arbetar som marknadsanalytiker ({analyst.name}) i {analyst.kommun} ({analyst.lan}) "
            "och analyserar månadens digitala kampanjdata.\n\n"
            "| Kanal | Annonskostnad | Genererad intäkt | Nya kunder |\n|---|---:|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + MKT_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_roas": f"{roas_x100 / 100:.2f}", "basta_kanal": best_ch, "total_cac": {"money": cac_kr * 100}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2431", "isced_f": "0414", "task_catalogue_id": "2431-01",
             "persona_uuids": [analyst.uuid], "unanswerable": missing},
        )


def create():
    return MarknadKampanjRoas()
