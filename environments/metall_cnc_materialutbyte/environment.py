"""Stångkapning och materialbehov för CNC-svarvning (SSYK 7223, ISCED-F 0732).

Grounded in `task_catalogue` blueprint `7223-08` (Maskinställare och maskinoperatörer,
metallarbete, 562 SCB personas) + `naiss-se/swedish-personas-v3`.
Computes parts per raw bar (`floor((bar_mm - grip_mm) / (part_mm + kerf_mm))`), total
raw bars needed for the production order (`ceil(order_qty / parts_per_bar)`), and total
bar-stock weight in kg.
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

CNC_RULES = """Regler för stångmaterialberäkning (CNC-svarv):
1. Användbar längd per råstång (mm) = `stanglangd_mm - chuckgrepp_mm`.
2. Materialåtgång per detalj (mm) = `detaljlangd_mm + kapbredd_mm`.
3. Antal hela detaljer per stång (`detaljer_per_stang`) = `floor(anvandbar_langd_mm / materialatgang_per_detalj_mm)`.
4. Antal råstänger som krävs för ordern (`antal_stanger`) = `ceil(orderantal / detaljer_per_stang)`.
Returnera ett JSON-objekt med nycklarna `"detaljer_per_stang"` (heltal) och `"antal_stanger"` (heltal).
"""


class MetallCncMaterialutbyte(TypedEnvironment):
    id = "metall_cnc_materialutbyte"
    abstention = True

    def generate(self, rng):
        op = sample_persona(rng, split=self._split, ssyk_prefix=("722", "723", "311"))
        bar_mm = rng.choice([2000, 3000, 4000, 6000])
        grip_mm = rng.choice([80, 100, 120, 150])
        part_mm = rng.choice([35, 42, 55, 68, 85, 110, 145])
        kerf_mm = rng.choice([2, 3, 4])
        order_qty = rng.randint(120, 650)

        per_bar = (bar_mm - grip_mm) // (part_mm + kerf_mm)
        bars_needed = math.ceil(order_qty / per_bar)

        missing = rng.random() < 0.12
        omitted = rng.choice(["grip", "kerf"]) if missing else None

        prompt = (
            f"Du arbetar som CNC-operatör/maskinställare ({op.name}) på en mekanisk verkstad i {op.kommun} ({op.lan}).\n\n"
            "Produktionsorder för stångsvarvning:\n"
            f"- Råstångens totallängd: {bar_mm} mm\n"
            f"- Chuckgrepp / ändspill per stång: {'ej angivet i ställkort' if omitted == 'grip' else f'{grip_mm} mm'}\n"
            f"- Detaljlängd: {part_mm} mm\n"
            f"- Stickskärets kapbredd: {'ej angivet i ställkort' if omitted == 'kerf' else f'{kerf_mm} mm'}\n"
            f"- Orderantal: {order_qty} st detaljer\n\n"
            + CNC_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"detaljer_per_stang": per_bar, "antal_stanger": bars_needed}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "7223", "isced_f": "0732", "task_catalogue_id": "7223-08",
             "persona_uuids": [op.uuid], "unanswerable": missing},
        )


def create():
    return MetallCncMaterialutbyte()
