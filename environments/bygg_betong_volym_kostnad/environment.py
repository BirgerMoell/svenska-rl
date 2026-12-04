"""Betongvolym och gjutningskalkyl för byggprojekt (SSYK 3112, ISCED-F 0715).

Grounded in `task_catalogue` blueprint `3112-01` (Ingenjörer och tekniker inom bygg och
anläggning) + `naiss-se/swedish-personas-v3`.
Computes concrete slab volume (m³) with 10% spill factor rounded up to whole cubic meters,
number of mixer truck loads (max 7 m³/truck), and total concrete + pump delivery cost ex VAT.
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

BETONG_RULES = """Regler för betongbeställning (byggkonstruktion):
1. Teoretisk volym (m³) = `langd (m) × bredd (m) × tjocklek (m)` (observera att tjocklek anges i **cm**, så dela med 100).
2. Lägg till **10 % spill** (`volym_med_spill = teoretisk_volym × 1,10`) och avrunda **uppåt till närmaste hel kubikmeter** (`bestalld_m3 = ceil(volym_med_spill)`).
3. Antal betongbilar (`antal_bilar`) = `ceil(bestalld_m3 / 7)` (varje bil lastar högst 7 m³).
4. Total kostnad exkl. moms (`kostnad`) = `(bestalld_m3 × pris_per_m3) + (antal_bilar × transportavgift_per_bil) + pumpavgift`.
Returnera ett JSON-objekt med nycklarna `"bestalld_m3"` (heltal), `"antal_bilar"` (heltal) och `"kostnad"` (kronor exkl. moms).
"""


class ByggBetongVolymKostnad(TypedEnvironment):
    id = "bygg_betong_volym_kostnad"
    abstention = True

    def generate(self, rng):
        eng = sample_persona(rng, split=self._split, ssyk_prefix=("311", "214", "711"))
        length = rng.randint(6, 20)
        width = rng.randint(4, 14)
        thick_cm = rng.choice([10, 12, 15, 20, 25])

        # Exact integer numerator for vol * 1.10: (length * width * thick_cm * 11) / 1000
        num = length * width * thick_cm * 11
        ordered_m3 = (num + 999) // 1000
        trucks = math.ceil(ordered_m3 / 7)

        price_m3 = rng.choice([165000, 185000, 205000, 225000])
        truck_fee = rng.choice([180000, 220000, 260000])
        pump_fee = rng.choice([450000, 550000, 650000])
        total_cost = ordered_m3 * price_m3 + trucks * truck_fee + pump_fee

        missing = rng.random() < 0.12
        omitted = rng.choice(["thick", "price"]) if missing else None

        prompt = (
            f"Du arbetar som byggingenjör ({eng.name}) i {eng.kommun} ({eng.lan}) och beräknar betongbeställning "
            "för en gjuten bottenplatta.\n\n"
            f"- Platta: längd {length} m, bredd {width} m, tjocklek "
            f"{'ej angiven på konstruktionsritning' if omitted == 'thick' else f'{thick_cm} cm'}\n"
            f"- Betongpris exkl. moms: {'offert saknas' if omitted == 'price' else fmt.money(price_m3) + '/m³'}\n"
            f"- Transportavgift per betongbil (max 7 m³/bil): {fmt.money(truck_fee)}\n"
            f"- Fast pumpavgift: {fmt.money(pump_fee)}\n\n"
            + BETONG_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"bestalld_m3": ordered_m3, "antal_bilar": trucks, "kostnad": {"money": total_cost}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3112", "isced_f": "0715", "task_catalogue_id": "3112-01",
             "persona_uuids": [eng.uuid], "unanswerable": missing},
        )


def create():
    return ByggBetongVolymKostnad()
