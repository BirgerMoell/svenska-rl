"""Virkesvolym och rotnetto i svenskt skogsbruk (SSYK 6210, ISCED-F 0821).

Inspired by `RenaissanceLabsEU/practice` (`stand-inventory`) and grounded in
`naiss-se/swedish-personas-v3`.
Computes total stand volume (m3fub), assortment split (timmer vs massaved based on
minimum top diameter), and net stumpage value (rotnetto in SEK after harvesting &
forwarding costs). ~12% omit a required stand/price figure -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

FOREST_RULES = """Regler för avverkningskalkyl (svenskt skogsbruk):
- För varje provyta/bestånd gäller: om medeldiameter i brösthöjd (DBH) >= 20 cm klassas volymen som **timmer**; om DBH < 20 cm klassas volymen som **massaved**.
- Beståndets volym = areal (ha) × volym per hektar (m³fub/ha).
- Bruttointäkt = (total timmervolym × timmerpris) + (total massavedsvolym × massavedspris).
- Avverkningskostnad = total volym (timmer + massaved) × avverkningskostnad per m³fub.
- Rotnetto = Bruttointäkt - Avverkningskostnad.
- Returnera ett JSON-objekt med nycklarna `"timmer_m3"` (heltal), `"massaved_m3"` (heltal) och `"rotnetto"` (belopp i kronor).
"""


class SkogsbrukVirkesvolym(TypedEnvironment):
    id = "skogsbruk_virkesvolym"
    abstention = True

    def generate(self, rng):
        forester = sample_persona(rng, split=self._split, ssyk_prefix=("621", "213", "611"))
        owner = sample_persona(rng, split=self._split, exclude_uuids={forester.uuid})

        n_stands = rng.randint(3, 5)
        timmer_price = rng.choice([72000, 78000, 84000, 91000])   # öre per m3fub (720-910 kr)
        massa_price = rng.choice([41000, 46000, 52000, 56000])    # öre per m3fub (410-560 kr)
        harvest_cost = rng.choice([14500, 16500, 18500, 21000])   # öre per m3fub (145-210 kr)

        stands = []
        timmer_m3 = 0
        massa_m3 = 0
        for i in range(1, n_stands + 1):
            species = rng.choice(["Gran", "Tall", "Björk"])
            area_ha = rng.randint(2, 12)
            vol_per_ha = rng.choice([140, 165, 190, 210, 240, 275])
            dbh = rng.choice([14, 16, 18, 19, 20, 22, 25, 28])
            vol = area_ha * vol_per_ha
            if dbh >= 20:
                timmer_m3 += vol
            else:
                massa_m3 += vol
            stands.append({"id": f"Avd {i}", "species": species, "ha": area_ha, "vha": vol_per_ha, "dbh": dbh})

        rotnetto = timmer_m3 * timmer_price + massa_m3 * massa_price - (timmer_m3 + massa_m3) * harvest_cost

        missing = rng.random() < 0.12
        omitted_stand = rng.randrange(n_stands) if missing else None

        rows = []
        for idx, s in enumerate(stands):
            v_str = "ej inventerad" if idx == omitted_stand else f"{s['vha']} m³fub/ha"
            rows.append(f"| {s['id']} | {s['species']} | {s['ha']} ha | {v_str} | {s['dbh']} cm |")

        prompt = (
            f"Du arbetar som skoglig rådgivare ({forester.name}) i {forester.kommun} ({forester.lan}) "
            f"och gör en avverkningskalkyl åt skogsägaren {owner.name}.\n\n"
            "| Avdelning | Trädslag | Areal | Volym/ha | Medeldiameter (DBH) |\n"
            "|---|---|---:|---:|---:|\n"
            + "\n".join(rows)
            + "\n\nPriser och kostnader:\n"
            f"- Timmerpris: {fmt.money(timmer_price)} per m³fub\n"
            f"- Massavedspris: {fmt.money(massa_price)} per m³fub\n"
            f"- Avverknings- och skotningskostnad: {fmt.money(harvest_cost)} per m³fub\n\n"
            + FOREST_RULES
        )

        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"timmer_m3": timmer_m3, "massaved_m3": massa_m3, "rotnetto": {"money": rotnetto}}}
        )
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "6210",
                "isced_f": "0821",
                "persona_uuids": [forester.uuid, owner.uuid],
                "stands": n_stands,
                "unanswerable": missing,
            },
        )


def create():
    return SkogsbrukVirkesvolym()
