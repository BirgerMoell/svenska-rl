"""Energiförbrukning vid mätarbyte och energiklass (SSYK 3112/5153, ISCED-F 0732).

Grounded in `svenska-rl` facilities workflows and `naiss-se/swedish-personas-v3`.
Computes total annual energy use across a mid-year meter swap (old meter end - start
+ new meter end - start), specific energy use (kWh/m² Atemp, rounded to nearest integer,
0.5 rounds up), and Boverket energy class (A-G). ~12% omit an intermediate reading -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

ENERGY_RULES = """Regler för energiberäkning och energiklass (Boverket):
1. Total årsförbrukning (kWh) = (gammal mätare slutställning - gammal mätare startställning) + (ny mätare slutställning - ny mätare startställning).
2. Specifik energianvändning (`kwh_per_m2`) = total årsförbrukning / uppvärmd area (`Atemp`), avrundat till närmaste heltal (exakt 0,5 avrundas uppåt).
3. Energiklass (baserat på avrundad `kwh_per_m2`):
   - `A`: <= 50 | `B`: 51–75 | `C`: 76–100 | `D`: 101–135 | `E`: 136–180 | `F`: 181–235 | `G`: >= 236.
Returnera ett JSON-objekt med nycklarna `"total_kwh"` (heltal), `"kwh_per_m2"` (heltal) och `"energiklass"` (`"A"`–`"G"`).
"""


def energy_class(kwh_m2: int) -> str:
    if kwh_m2 <= 50:
        return "A"
    if kwh_m2 <= 75:
        return "B"
    if kwh_m2 <= 100:
        return "C"
    if kwh_m2 <= 135:
        return "D"
    if kwh_m2 <= 180:
        return "E"
    if kwh_m2 <= 235:
        return "F"
    return "G"


class FastighetEnergiMatarbyte(TypedEnvironment):
    id = "fastighet_energi_matarbyte"
    abstention = True

    def generate(self, rng):
        tech = sample_persona(rng, split=self._split, ssyk_prefix=("515", "311", "711"))
        atemp = rng.choice([450, 620, 800, 1050, 1250, 1600, 2000])
        target_kwh_m2 = rng.randint(40, 260)
        total_kwh = target_kwh_m2 * atemp + rng.randint(-atemp // 2, atemp // 2)
        total_kwh = max(10000, total_kwh)

        part1 = rng.randint(int(total_kwh * 0.25), int(total_kwh * 0.75))
        part2 = total_kwh - part1

        old_start = rng.randint(120000, 680000)
        old_end = old_start + part1
        new_start = rng.choice([0, 0, 12, 45, 120])
        new_end = new_start + part2

        kwh_m2 = round_half_up(total_kwh, atemp)
        eclass = energy_class(kwh_m2)

        missing = rng.random() < 0.12
        omitted = rng.choice(["old_end", "new_start"]) if missing else None

        prompt = (
            f"Du arbetar som fastighetstekniker ({tech.name}) i {tech.kommun} ({tech.lan}) "
            f"och sammanställer årets fjärrvärme- och elrapport för en fastighet med uppvärmd area `Atemp = {atemp} m²`.\n\n"
            "Mätaravläsningar (mätarbyte genomfördes under året):\n"
            f"- Gammal mätare, startställning 1 jan: {old_start} kWh\n"
            f"- Gammal mätare, slutställning vid byte: {'avläsning saknas i bytesprotokoll' if omitted == 'old_end' else f'{old_end} kWh'}\n"
            f"- Ny mätare, startställning vid byte: {'avläsning saknas i bytesprotokoll' if omitted == 'new_start' else f'{new_start} kWh'}\n"
            f"- Ny mätare, slutställning 31 dec: {new_end} kWh\n\n"
            + ENERGY_RULES
        )

        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_kwh": total_kwh, "kwh_per_m2": kwh_m2, "energiklass": eclass}}
        )
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "5153",
                "isced_f": "0732",
                "persona_uuids": [tech.uuid],
                "atemp": atemp,
                "energiklass": eclass,
                "unanswerable": missing,
            },
        )


def create():
    return FastighetEnergiMatarbyte()
