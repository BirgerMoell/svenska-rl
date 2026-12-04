"""Pallvikt och ställagesäkerhet för truckförare (SSYK 8344, ISCED-F 1041).

Grounded in `task_catalogue` blueprint `8344-06` (Truckförare, 120 SCB personas:
"Registrerar godsmottagning och lagerförflyttningar i lagersystemet") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

RACK_RULES = """Regler för pallställage (Arbetsmiljöverket / lagersäkerhet):
1. En EUR-palls totalvikt = `25 kg` (pallen själv) + `antal_kartonger × vikt_per_kartong`.
2. `total_balklast_kg` = summan av totalvikterna för alla pallar som står på samma bärbalk.
3. `status`: `"godkand"` om `total_balklast_kg <= max_balklast_kg`; annars `"overlast"`.
Returnera ett JSON-objekt med nycklarna `"total_balklast_kg"` (heltal) och `"status"` (`"godkand"` eller `"overlast"`).
"""


class TruckforarePallviktHylla(TypedEnvironment):
    id = "truckforare_pallvikt_hylla"
    abstention = True

    def generate(self, rng):
        driver = sample_persona(rng, split=self._split, ssyk_prefix=("834", "432"))
        max_beam = rng.choice([2000, 2400, 2700, 3000])
        n_pallets = 3
        tot_kg = 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(n_pallets) if missing else None

        for i in range(1, n_pallets + 1):
            boxes = rng.randint(20, 60)
            w_box = rng.choice([12, 15, 18, 20, 22])
            tot_kg += 25 + boxes * w_box
            w_str = "kartongvikt saknas" if (i - 1) == omitted else f"{w_box} kg"
            rows.append(f"| Pall {i} (EUR 25 kg) | {boxes} st | {w_str} |")

        st = "godkand" if tot_kg <= max_beam else "overlast"
        prompt = (
            f"Du arbetar som truckförare ({driver.name}) på en terminal i {driver.kommun} ({driver.lan}) "
            f"och kontrollerar balkbelastningen för en bärbalk märkt **max {max_beam} kg**.\n\n"
            "| Pallplats | Antal kartonger | Vikt per kartong |\n|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + RACK_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_balklast_kg": tot_kg, "status": st}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "8344", "isced_f": "1041", "task_catalogue_id": "8344-06",
             "persona_uuids": [driver.uuid], "unanswerable": missing},
        )


def create():
    return TruckforarePallviktHylla()
