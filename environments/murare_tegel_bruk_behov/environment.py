"""Tegel- och murbruksåtgång för murare (SSYK 7112, ISCED-F 0732).

Grounded in `task_catalogue` blueprint `7112-10` (Murare m.fl., 99 SCB personas:
"Dokumentera utfört arbete och tidsredovisa timmar") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

MUR_RULES = """Regler för materialåtgång vid tegelmurning:
1. `netto_muryta_m2` = `(vagg_langd × vagg_hojd) - oppningar_m2` (heltal m²).
2. `antal_tegelstenar` = `ceil(netto_muryta_m2 × sten_per_m2 × 1,05)` (inklusive 5 % spill, avrundat uppåt till heltal).
3. `antal_bruksackar` = `ceil((netto_muryta_m2 × bruk_kg_per_m2) / 25)` (25 kg per säck murbruk).
Returnera ett JSON-objekt med nycklarna `"netto_muryta_m2"`, `"antal_tegelstenar"` och `"antal_bruksackar"` (heltal).
"""


class MurareTegelBrukBehov(TypedEnvironment):
    id = "murare_tegel_bruk_behov"
    abstention = True

    def generate(self, rng):
        mason = sample_persona(rng, split=self._split, ssyk_prefix=("711", "712"))
        length = rng.randint(8, 20)
        height = rng.choice([3, 4, 5])
        openings = rng.randint(2, min(12, length * height // 3))
        net_m2 = length * height - openings
        bricks_per_m2 = rng.choice([50, 58, 64])
        mortar_kg_m2 = rng.choice([35, 40, 45])

        # Exact integer ceiling for 5% waste: ceil(net_m2 * bricks_per_m2 * 105 / 100)
        bricks = (net_m2 * bricks_per_m2 * 105 + 99) // 100
        bags = math.ceil(net_m2 * mortar_kg_m2 / 25)

        missing = rng.random() < 0.12
        omitted = rng.choice(["openings", "bricks"]) if missing else None

        prompt = (
            f"Du arbetar som murare ({mason.name}) i {mason.kommun} ({mason.lan}) och beräknar materialbehov "
            "för en tegelfasad.\n\n"
            f"- Väggens yttermått: längd {length} m, höjd {height} m\n"
            f"- Fönster- och dörröppningar (avdrag): {'ritning saknar öppningsmått' if omitted == 'openings' else f'{openings} m²'}\n"
            f"- Tegelåtgång (svenskt normalformat): {'format saknas' if omitted == 'bricks' else f'{bricks_per_m2} stenar/m²'}\n"
            f"- Murbruksåtgång: {mortar_kg_m2} kg/m² (levereras i 25 kg-säckar)\n\n"
            + MUR_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"netto_muryta_m2": net_m2, "antal_tegelstenar": bricks, "antal_bruksackar": bags}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "7112", "isced_f": "0732", "task_catalogue_id": "7112-10",
             "persona_uuids": [mason.uuid], "unanswerable": missing},
        )


def create():
    return MurareTegelBrukBehov()
