"""Tandteknisk produktionskalkyl för kronor och broar (SSYK 3214, ISCED-F 0914).

Grounded in `task_catalogue` blueprint `3214-01` (Tandtekniker och
ortopedingenjörer m.fl.: "Beräkna materialåtgång, fräs- och ugnstid samt
leveransdatum för tandtekniska konstruktioner") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

MATERIALS = {
    "zirkonia": {"material_kr": 680, "tid_min": 45},
    "litiumdisilikat": {"material_kr": 820, "tid_min": 55},
    "kobolt_krom": {"material_kr": 540, "tid_min": 40},
}

LAB_RULES = """Kalkylregler på tandtekniskt laboratorium:
- Materialkostnad och arbetstid per led:
  - `zirkonia`: 680 kr/led, 45 min/led
  - `litiumdisilikat`: 820 kr/led, 55 min/led
  - `kobolt_krom`: 540 kr/led, 40 min/led
- Fast ugnstid (sintring/bränning) per beställning: 90 minuter (oavsett antal led).
- Timdebitering (teknikertid inkl. fräs, exkl. obemannad ugnstid): 960 kr/timme (= 16 kr/minut).
1. `total_tid_min = antal_led × tid_min_per_led + 90`.
2. `totalkostnad_kr = antal_led × material_kr_per_led + antal_led × tid_min_per_led × 16` (heltal).
3. `hinner_leverans` (bool): `true` om `total_tid_min <= tillganglig_tid_min`, annars `false`.
Returnera ett JSON-objekt med nycklarna `"total_tid_min"` (heltal), `"totalkostnad_kr"` (heltal) och `"hinner_leverans"` (bool).
"""


class TandteknikerKronaMaterialTid(TypedEnvironment):
    id = "tandtekniker_krona_material_tid"
    abstention = True

    def generate(self, rng):
        tech = sample_persona(rng, split=self._split, ssyk_prefix=("321", "325", "226", "532"))
        order_id = f"LAB-{rng.randint(1000, 9999)}"
        mat = rng.choice(list(MATERIALS.keys()))
        units = rng.randint(1, 8)
        info = MATERIALS[mat]
        total_min = units * info["tid_min"] + 90
        total_kr = units * info["material_kr"] + units * info["tid_min"] * 16
        avail_min = rng.randrange(150, 540, 15)
        on_time = total_min <= avail_min

        missing = rng.random() < 0.12
        omitted = rng.choice(["units", "avail"]) if missing else None

        prompt = (
            f"Du arbetar som tandtekniker ({tech.name}) på ett tandtekniskt laboratorium i {tech.kommun} ({tech.lan}) "
            f"och kalkylerar beställning {order_id} från en tandläkarklinik.\n\n"
            f"- Valt material: `{mat}`\n"
            f"- Antal led i konstruktionen: {'saknas på beställningssedeln' if omitted == 'units' else f'{units} led'}\n"
            f"- Tillgänglig produktionstid före budhämtning: {'leveranstid ej angiven' if omitted == 'avail' else f'{avail_min} minuter'}\n\n"
            + LAB_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "total_tid_min": total_min,
                    "totalkostnad_kr": total_kr,
                    "hinner_leverans": on_time,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3214", "isced_f": "0914", "task_catalogue_id": "3214-01",
             "persona_uuids": [tech.uuid], "unanswerable": missing},
        )


def create():
    return TandteknikerKronaMaterialTid()
