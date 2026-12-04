"""Materialberäkning och rörbeställning för VVS-projekt (SSYK 7125, ISCED-F 0732).

Grounded in `task_catalogue` blueprint `7125-08` (VVS-montörer m.fl.: "Planera materialbehov
och beställa komponenter för specifika projekt via inköpssystem") + `naiss-se/swedish-personas-v3`.
Computes pipe lengths needed with 10% waste margin rounded up to whole 5-meter standard
pipe lengths, plus press fittings and total ex-VAT material order cost.
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

VVS_RULES = """Regler för VVS-materialbeställning:
1. Summera total sträcka (meter) per rördimension (15 mm respektive 22 mm kopparrör).
2. Lägg till **10 % kapspill** på summan för respektive dimension (`meter_med_spill = sum_meter × 1,10`).
3. Rör levereras i hela **5-meterslängder**: antal längder per dimension = `ceil(meter_med_spill / 5)`.
4. Total materialkostnad exkl. moms = `(langder_15 × pris_5m_15) + (langder_22 × pris_5m_22) + (antal_kopplingar × pris_koppling)`.
Returnera ett JSON-objekt med nycklarna `"langder_15mm"` (heltal), `"langder_22mm"` (heltal) och `"materialkostnad"` (kronor exkl. moms).
"""


class VvsRorMaterialBehov(TypedEnvironment):
    id = "vvs_ror_material_behov"
    abstention = True

    def generate(self, rng):
        plumber = sample_persona(rng, split=self._split, ssyk_prefix=("712", "711", "741"))

        rooms = ["Kök", "Badrum", "Tvättstuga", "Teknikrum"]
        m15_list = [rng.randint(4, 18) for _ in rooms]
        m22_list = [rng.randint(2, 14) for _ in rooms]
        fittings = rng.randint(14, 38)

        p15 = rng.choice([24500, 27500, 31000])   # öre per 5m length
        p22 = rng.choice([38000, 42500, 47000])
        p_fit = rng.choice([4500, 5800, 6900])

        # Exact integer arithmetic for 10% waste: ceil(sum_m * 11 / 50)
        l15 = math.ceil(sum(m15_list) * 11 / 50)
        l22 = math.ceil(sum(m22_list) * 11 / 50)
        cost = l15 * p15 + l22 * p22 + fittings * p_fit

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(rooms)) if missing else None

        rows = [
            f"| {r} | {'ritning saknar mått' if i == omitted else f'{m15} m'} | {m22} m |"
            for i, (r, m15, m22) in enumerate(zip(rooms, m15_list, m22_list))
        ]
        prompt = (
            f"Du arbetar som VVS-montör ({plumber.name}) i {plumber.kommun} ({plumber.lan}) och lägger en "
            "materialbeställning till grossisten.\n\n"
            "| Utrymme | 15 mm kopparrör | 22 mm kopparrör |\n|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\nPriser exkl. moms:\n"
            f"- 15 mm kopparrör (5-meterslängd): {fmt.money(p15)}\n"
            f"- 22 mm kopparrör (5-meterslängd): {fmt.money(p22)}\n"
            f"- Presskopplingar: {fittings} st à {fmt.money(p_fit)}\n\n"
            + VVS_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"langder_15mm": l15, "langder_22mm": l22, "materialkostnad": {"money": cost}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "7125", "isced_f": "0732", "task_catalogue_id": "7125-08",
             "persona_uuids": [plumber.uuid], "unanswerable": missing},
        )


def create():
    return VvsRorMaterialBehov()
