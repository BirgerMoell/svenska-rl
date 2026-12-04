"""Spädningsberäkning (C1·V1 = C2·V2) i kemilabb (SSYK 3215, ISCED-F 0914).

Grounded in `task_catalogue` blueprint `3215-03` (Laboratorieingenjörer, 123 SCB personas:
"Registrerar analysdata och dokumenterar arbetsförlopp i LIMS") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

LAB_DIL_RULES = """Regler för spädning av stamlösning (C1 × V1 = C2 × V2):
1. `stamlosning_ml` (`V1`) = `(C2 × V2) / C1` (alltid exakt heltal mL i dessa beredningar).
2. `buffert_ml` (spädningsvätska som tillsätts) = `V2 - V1`.
Returnera ett JSON-objekt med nycklarna `"stamlosning_ml"` och `"buffert_ml"` (heltal).
"""

REAGENTS = ["NaCl-stamlösning", "Tris-HCl-buffert", "EDTA-stamlösning", "PBS-koncentrat", "Glukosstandard"]


class LabbingenjorSpadningKonc(TypedEnvironment):
    id = "labbingenjor_spadning_konc"
    abstention = True

    def generate(self, rng):
        eng = sample_persona(rng, split=self._split, ssyk_prefix=("321", "213"))
        reagent = rng.choice(REAGENTS)
        # Guarantee exact integer V1
        c2 = rng.choice([10, 20, 25, 40, 50, 100])
        factor = rng.choice([2, 4, 5, 10, 20])
        c1 = c2 * factor
        v1 = rng.randint(5, 80)
        v2 = v1 * factor
        buf = v2 - v1

        missing = rng.random() < 0.12
        omitted = rng.choice(["c1", "v2"]) if missing else None

        prompt = (
            f"Du arbetar som laboratorieingenjör ({eng.name}) i {eng.kommun} ({eng.lan}) och bereder "
            f"arbetslösning av **{reagent}**.\n\n"
            f"- Stamlösningens koncentration (`C1`): {'saknas på flaskans etikett' if omitted == 'c1' else f'{c1} mM'}\n"
            f"- Önskad slutkoncentration (`C2`): {c2} mM\n"
            f"- Önskad total slutvolym (`V2`): {'volym ej angiven i metodblad' if omitted == 'v2' else f'{v2} mL'}\n\n"
            + LAB_DIL_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"stamlosning_ml": v1, "buffert_ml": buf}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3215", "isced_f": "0914", "task_catalogue_id": "3215-03",
             "persona_uuids": [eng.uuid], "unanswerable": missing},
        )


def create():
    return LabbingenjorSpadningKonc()
