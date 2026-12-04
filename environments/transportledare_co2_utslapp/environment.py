"""Klimatberäkning (CO2e) för godstransporter (SSYK 4323, ISCED-F 1041).

Grounded in `task_catalogue` blueprint `4323-01` (Transportledare och transportsamordnare,
125 SCB personas: "Planera och schemalägga transporter för gods eller passagerare")
+ `naiss-se/swedish-personas-v3`.
Computes total freight ton-km and CO2e emissions (kg) across transport legs using Swedish
emission factors (diesel truck, HVO100 truck, electric rail) and % reduction vs. all-diesel.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

CO2_FACTORS = {
    "diesel_lastbil": 70,   # g CO2e / ton-km
    "hvo100_lastbil": 14,   # g CO2e / ton-km
    "el_godstag": 5,        # g CO2e / ton-km
}

CO2_RULES = """Regler för klimatrapport (godstransport, emissionsfaktorer i g CO2e per tonkilometer):
- `diesel_lastbil`: **70 g** CO2e / ton-km
- `hvo100_lastbil`: **14 g** CO2e / ton-km
- `el_godstag`: **5 g** CO2e / ton-km
1. För varje sträcka: `ton_km = vikt_ton × avstand_km` och `utslapp_g = ton_km × faktor`.
2. `total_co2_kg` = `summa(utslapp_g) / 1000`, avrundat till närmaste heltal kg (0,5 kg uppåt).
3. Jämförelse mot 100 % diesel (`minskning_procent`): om alla sträckor i stället körts med `diesel_lastbil` vore utsläppet `diesel_g = summa(ton_km) × 70`. Beräkna `((diesel_g - summa(utslapp_g)) / diesel_g) × 100`, avrundat till närmaste heltal (0,5 uppåt).
Returnera ett JSON-objekt med nycklarna `"total_co2_kg"` (heltal) och `"minskning_procent"` (heltal).
"""


class TransportledareCo2Utslapp(TypedEnvironment):
    id = "transportledare_co2_utslapp"
    abstention = True

    def generate(self, rng):
        planner = sample_persona(rng, split=self._split, ssyk_prefix=("432", "833"))
        legs = []
        tot_tkm = 0
        tot_g = 0
        for i in range(1, rng.randint(3, 4) + 1):
            tons = rng.choice([8, 12, 16, 20, 24])
            km = rng.choice([120, 180, 250, 340, 480, 620])
            mode = rng.choice(list(CO2_FACTORS))
            tkm = tons * km
            tot_tkm += tkm
            tot_g += tkm * CO2_FACTORS[mode]
            legs.append((f"Sträcka {i}", tons, km, mode))

        co2_kg = round_half_up(tot_g, 1000)
        diesel_g = tot_tkm * 70
        red_pct = round_half_up((diesel_g - tot_g) * 100, diesel_g)

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(legs)) if missing else None

        rows = [
            f"| {name} | {tons} ton | {'avstånd saknas' if i == omitted else f'{km} km'} | `{mode}` |"
            for i, (name, tons, km, mode) in enumerate(legs)
        ]
        prompt = (
            f"Du arbetar som transportledare ({planner.name}) i {planner.kommun} ({planner.lan}) och tar fram "
            "en klimatrapport för kundens godstransporter.\n\n"
            "| Sträcka | Godsvikt | Avstånd | Transportslag |\n|---|---:|---:|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + CO2_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_co2_kg": co2_kg, "minskning_procent": red_pct}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "4323", "isced_f": "1041", "task_catalogue_id": "4323-01",
             "persona_uuids": [planner.uuid], "unanswerable": missing},
        )


def create():
    return TransportledareCo2Utslapp()
