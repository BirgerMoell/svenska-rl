"""Schaktmassor, svällfaktor och lastbilstransporter (SSYK 7114, ISCED-F 0732).

Grounded in `task_catalogue` blueprint `7114-08` (Anläggningsarbetare, 205 SCB personas)
+ `naiss-se/swedish-personas-v3`.
Computes solid trench excavation volume (m³), loose volume after soil swell factor
(1.25 for sand/gravel, 1.30 for clay, 1.40 for blasted rock), rounded up to whole m³,
and number of dump-truck loads (max 12 m³/load).
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

SCHAKT_RULES = """Regler för schakt- och masshantering (anläggning):
1. Fast schaktvolym (m³) = `langd (m) × bredd (m) × djup (m)`.
2. Lös volym vid borttransport (`los_volym_m3`) = `ceil(fast_volym × svallfaktor)` (avrundas uppåt till hel m³):
   - `sand_grus`: svällfaktor **1,25**
   - `lera`: svällfaktor **1,30**
   - `sprangsten`: svällfaktor **1,40**
3. Antal lastbilslass (`antal_lass`) = `ceil(los_volym_m3 / 12)` (varje lastbil tar högst 12 lösa m³).
Returnera ett JSON-objekt med nycklarna `"los_volym_m3"` (heltal) och `"antal_lass"` (heltal).
"""

SOILS = [("sand_grus", 125), ("lera", 130), ("sprangsten", 140)]


class AnlaggningSchaktMassor(TypedEnvironment):
    id = "anlaggning_schakt_massor"
    abstention = True

    def generate(self, rng):
        worker = sample_persona(rng, split=self._split, ssyk_prefix=("711", "834"))
        length = rng.randint(15, 80)
        width_dm = rng.choice([8, 10, 12, 15, 20])    # 0.8 - 2.0 m
        depth_dm = rng.choice([10, 12, 15, 18, 22])   # 1.0 - 2.2 m
        soil, factor_x100 = rng.choice(SOILS)

        # Exact integer numerator for loose volume: (length * width_dm * depth_dm * factor_x100) / 10000
        num = length * width_dm * depth_dm * factor_x100
        loose_m3 = (num + 9999) // 10000
        loads = math.ceil(loose_m3 / 12)

        missing = rng.random() < 0.12
        omitted = rng.choice(["depth", "soil"]) if missing else None

        prompt = (
            f"Du arbetar som anläggningsarbetare ({worker.name}) på ett VA-schakt i {worker.kommun} ({worker.lan}).\n\n"
            "Schaktmått och markförhållanden:\n"
            f"- Schaktlängd: {length} m\n"
            f"- Schaktbredd: {width_dm / 10:.1f} m\n"
            f"- Schaktdjup: {'ej utsatt på ritning' if omitted == 'depth' else f'{depth_dm / 10:.1f} m'}\n"
            f"- Jordart / material: {'geoteknisk klassning saknas' if omitted == 'soil' else f'`{soil}`'}\n\n"
            + SCHAKT_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"los_volym_m3": loose_m3, "antal_lass": loads}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "7114", "isced_f": "0732", "task_catalogue_id": "7114-08",
             "persona_uuids": [worker.uuid], "unanswerable": missing},
        )


def create():
    return AnlaggningSchaktMassor()
