"""Beräkning av EU:s gårdsstöd och ekologiskt stöd (SSYK 6130, ISCED-F 0811).

Grounded in `task_catalogue` blueprint `6130-06` (Växtodlare och djuruppfödare, blandad
drift, 62 SCB personas: "Administrera gårdens ekonomi genom bokföring, budgetering och
ansökan om jordbruksstöd") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

CAP_RULES = """Regler för SAM-ansökan (Jordbruksverket):
1. Alla godkända skiften (både `akermark` och `betesmark`) ger grundläggande **gårdsstöd** per hektar.
2. Skiften märkta `ekologisk == "ja"` ger dessutom **ekologiskt ersättningsstöd** per hektar (olika belopp för åkermark respektive betesmark).
3. Skiften märkta `ej_stodberattigad` (t.ex. impediment/skogsbacke) ger **0,00 kr**.
4. Beräkna `total_stodberattigad_ha` (heltal) och `totalt_stod` (kronor).
Returnera ett JSON-objekt med nycklarna `"total_stodberattigad_ha"` (heltal) och `"totalt_stod"` (belopp i kronor).
"""


class VaxtodlareEuGardsstod(TypedEnvironment):
    id = "vaxtodlare_eu_gardsstod"
    abstention = True

    def generate(self, rng):
        farmer = sample_persona(rng, split=self._split, ssyk_prefix=("613", "611", "612"))
        base_rate = rng.choice([145000, 155000, 165000])    # öre/ha (1 450-1 650 kr)
        eco_arable = rng.choice([160000, 180000, 200000])
        eco_pasture = rng.choice([90000, 105000, 120000])

        parcels = []
        tot_ha = 0
        tot_kr = 0
        for i in range(1, rng.randint(4, 5) + 1):
            kind = rng.choices(["akermark", "betesmark", "ej_stodberattigad"], weights=[5, 3, 2])[0]
            ha = rng.randint(5, 35)
            eco = (kind != "ej_stodberattigad") and (rng.random() < 0.55)
            if kind != "ej_stodberattigad":
                tot_ha += ha
                tot_kr += ha * base_rate
                if eco:
                    tot_kr += ha * (eco_arable if kind == "akermark" else eco_pasture)
            parcels.append((f"Skifte {i}", kind, ha, eco))

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(parcels)) if missing else None

        rows = [
            f"| {name} | `{kind}` | {'areal ej inmätt' if i == omitted else f'{ha} ha'} | `{'ja' if eco else 'nej'}` |"
            for i, (name, kind, ha, eco) in enumerate(parcels)
        ]
        prompt = (
            f"Du driver ett lantbruk ({farmer.name}) i {farmer.kommun} ({farmer.lan}) och sammanställer "
            "årets SAM-ansökan om jordbruksstöd till Jordbruksverket.\n\n"
            f"- Gårdsstöd (alla stödberättigade skiften): {fmt.money(base_rate)}/ha\n"
            f"- Ekologiskt stöd åkermark: +{fmt.money(eco_arable)}/ha\n"
            f"- Ekologiskt stöd betesmark: +{fmt.money(eco_pasture)}/ha\n\n"
            "| Skifte | Markslag | Areal | Ekologisk odling |\n|---|---|---:|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + CAP_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_stodberattigad_ha": tot_ha, "totalt_stod": {"money": tot_kr}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "6130", "isced_f": "0811", "task_catalogue_id": "6130-06",
             "persona_uuids": [farmer.uuid], "unanswerable": missing},
        )


def create():
    return VaxtodlareEuGardsstod()
