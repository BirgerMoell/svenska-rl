"""Beställning och svinnberäkning i svensk dagligvaruhandel (SSYK 5222, ISCED-F 0416).

Grounded in `task_catalogue` blueprint `5222-03` (Butikssäljare, dagligvaror: "Beställa varor
via datoriserade system för att säkerställa rätt lagernivåer i butiken") + `naiss-se/swedish-personas-v3`.
Computes usable stock (current stock minus expiring waste), net unit deficit against
forecast sales + safety stock, and whole case packs (`kollin`) to order per SKU.
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

GROCERY_RULES = """Regler för automatisk varubeställning (dagligvarubutik):
- För varje artikel: `anvandbart_lager = nuvarande_lager - utgaende_svinn` (kan inte bli mindre än 0).
- `behov_st = max(0, (prognos_forsaljning + sakerhetslager) - anvandbart_lager - inkommande_leverans)`.
- Beställning sker i hela kollin: `bestall_kollin = ceil(behov_st / st_per_kolli)`.
Returnera ett JSON-objekt som mappar varje artikels exakta namn till antal kollin att beställa (heltal).
"""

SKUS = [
    ("Mellanmjölk 1 L", 10),
    ("Ägg frigående 12-pack", 12),
    ("Bregott 500 g", 8),
    ("Kaffe brygg 450 g", 12),
    ("Rågbröd skivat", 6),
    ("Naturell yoghurt 1 kg", 8),
]


class DagligvaruSvinnBestallning(TypedEnvironment):
    id = "dagligvaru_svinn_bestallning"
    abstention = True

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, ssyk_prefix=("522", "432"))
        chosen = rng.sample(SKUS, k=rng.randint(3, 5))
        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        rows, expected = [], {}
        for idx, (name, pack) in enumerate(chosen):
            stock = rng.randint(10, 60)
            waste = rng.randint(0, min(15, stock))
            incoming = rng.choice([0, 0, pack, 2 * pack])
            forecast = rng.randint(25, 95)
            safety = rng.randint(8, 20)
            usable = max(0, stock - waste)
            need = max(0, (forecast + safety) - usable - incoming)
            order_packs = math.ceil(need / pack)
            expected[name] = order_packs
            f_str = "prognos saknas" if idx == omitted else f"{forecast} st"
            rows.append(f"| {name} | {stock} st | {waste} st | {incoming} st | {f_str} | {safety} st | {pack} st/kolli |")

        prompt = (
            f"Du arbetar som butikssäljare ({clerk.name}) i en dagligvarubutik i {clerk.kommun} ({clerk.lan}) "
            "och ska lägga dagens varubeställning.\n\n"
            "| Artikel | Lager | Svinn (utgår idag) | Inkommande | Prognos | Säkerhetslager | Kollistorlek |\n"
            "|---|---:|---:|---:|---:|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + GROCERY_RULES
        )
        spec = {"type": "abstain"} if missing else {"type": "mapping", "value": expected}
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5222", "isced_f": "0416", "task_catalogue_id": "5222-03",
             "persona_uuids": [clerk.uuid], "unanswerable": missing},
        )


def create():
    return DagligvaruSvinnBestallning()
