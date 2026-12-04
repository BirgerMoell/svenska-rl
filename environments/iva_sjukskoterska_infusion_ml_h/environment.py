"""Infusionshastighet på intensivvårdsavdelning (SSYK 2228, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `2228-04` (Intensivvårdssjuksköterskor:
"Beräkna och ställa in läkemedelsinfusioner i sprutpump efter kroppsvikt och
koncentration samt kontrollera maxdos") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

INFUSION_RULES = """Beräkningsregler för sprutpump på IVA:
1. Dos per timme i mikrogram: `dos_mcg_h = ordinerad_dos_mcg_kg_min × vikt_kg × 60`.
2. Koncentration i mikrogram per ml: `konc_mcg_ml = koncentration_mg_ml × 1000`.
3. `infusionshastighet_ml_h = round(dos_mcg_h / konc_mcg_ml, 2)`.
4. `overskrider_maxhastighet` (bool): `true` om `infusionshastighet_ml_h > max_ml_h`, annars `false`.
Returnera ett JSON-objekt med nycklarna `"infusionshastighet_ml_h"` (tal) och `"overskrider_maxhastighet"` (bool).
"""


class IvaSjukskoterskaInfusionMlH(TypedEnvironment):
    id = "iva_sjukskoterska_infusion_ml_h"
    abstention = True

    def generate(self, rng):
        nurse = sample_persona(rng, split=self._split, ssyk_prefix=("222", "223"))
        patient = sample_persona(rng, split=self._split)
        weight_kg = rng.randint(52, 110)
        dose_mcg_kg_min = rng.choice([0.05, 0.08, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50])
        conc_mg_ml = rng.choice([0.1, 0.2, 0.4, 1.0])
        max_ml_h = rng.choice([10.0, 15.0, 20.0, 25.0])

        rate = round((dose_mcg_kg_min * weight_kg * 60.0) / (conc_mg_ml * 1000.0), 2)
        exceeds = rate > max_ml_h

        missing = rng.random() < 0.12
        omitted = rng.choice(["weight", "conc"]) if missing else None

        prompt = (
            f"Du arbetar som intensivvårdssjuksköterska ({nurse.name}) i {nurse.kommun} ({nurse.lan}) "
            f"och ställer in sprutpumpen för patienten {patient.name}.\n\n"
            f"- Patientens kroppsvikt: {'ej dokumenterad i journal' if omitted == 'weight' else f'{weight_kg} kg'}\n"
            f"- Ordinerad dos: {dose_mcg_kg_min} mcg/kg/min\n"
            f"- Läkemedelskoncentration i sprutan: {'saknas på etikett' if omitted == 'conc' else f'{conc_mg_ml} mg/ml'}\n"
            f"- Avdelningens maxgräns för infusionshastighet: {max_ml_h} ml/h\n\n"
            + INFUSION_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"infusionshastighet_ml_h": rate, "overskrider_maxhastighet": exceeds}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2228", "isced_f": "0913", "task_catalogue_id": "2228-04",
             "persona_uuids": [nurse.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return IvaSjukskoterskaInfusionMlH()
