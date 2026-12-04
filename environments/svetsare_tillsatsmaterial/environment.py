"""Beräkning av svetstråd och rullbehov vid MAG-svetsning (SSYK 7212, ISCED-F 0732).

Grounded in `task_catalogue` blueprint `7212-07` (Svetsare och gasskärare, 167 SCB personas:
"Dokumenterar utförda svetsar och registrerar tidsåtgång i produktionssystem")
+ `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

WELD_RULES = """Regler för tillsatsmaterial (MAG-svetsning):
1. Total svetslängd (m) = summan av `antal_fogar × foglangd_m` för samtliga svetsfogar.
2. Bruttovikt svetstråd i gram (`trad_gram`) = `total_svetslangd_m × avsmaltning_g_per_m × (1 + spill_procent / 100)`, avrundat uppåt till heltal gram.
3. Antal trådrullar att hämta ut (`antal_rullar`) = `ceil(trad_gram / rullvikt_gram)`.
Returnera ett JSON-objekt med nycklarna `"trad_gram"` (heltal) och `"antal_rullar"` (heltal).
"""


class SvetsareTillsatsmaterial(TypedEnvironment):
    id = "svetsare_tillsatsmaterial"
    abstention = True

    def generate(self, rng):
        welder = sample_persona(rng, split=self._split, ssyk_prefix=("721", "722"))
        seams = [
            ("Kälsvets a=5 mm", rng.randint(8, 25), rng.choice([2, 3, 4])),
            ("Stumsvets s=8 mm", rng.randint(4, 15), rng.choice([2, 3, 5])),
            ("Förstärkningsfog", rng.randint(6, 20), rng.choice([1, 2, 3])),
        ]
        tot_m = sum(cnt * ln for _, cnt, ln in seams)
        g_per_m = rng.choice([180, 220, 260, 320])
        spill_pct = rng.choice([10, 15, 20])
        spool_g = rng.choice([15000, 18000])  # 15 kg or 18 kg spool

        # Exact integer ceiling: ceil(tot_m * g_per_m * (100 + spill_pct) / 100)
        num = tot_m * g_per_m * (100 + spill_pct)
        wire_g = (num + 99) // 100
        spools = math.ceil(wire_g / spool_g)

        missing = rng.random() < 0.12
        omitted = rng.choice(["g_per_m", "spill"]) if missing else None

        rows = [f"| {name} | {cnt} st | {ln} m |" for name, cnt, ln in seams]
        prompt = (
            f"Du arbetar som svetsare ({welder.name}) på en stålverkstad i {welder.kommun} ({welder.lan}) "
            "och räknar ut behovet av svetstråd (MAG) för en svetsorder.\n\n"
            f"- Avsmältning: {'saknas i WPS' if omitted == 'g_per_m' else f'{g_per_m} g/m'}\n"
            f"- Sprut- och ställspill: {'saknas i WPS' if omitted == 'spill' else f'{spill_pct} %'}\n"
            f"- Trådrullens nettovikt: {spool_g} g ({spool_g // 1000} kg)\n\n"
            "| Svetsfog | Antal fogar | Längd per fog |\n|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + WELD_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"trad_gram": wire_g, "antal_rullar": spools}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "7212", "isced_f": "0732", "task_catalogue_id": "7212-07",
             "persona_uuids": [welder.uuid], "unanswerable": missing},
        )


def create():
    return SvetsareTillsatsmaterial()
