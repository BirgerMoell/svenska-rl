"""Blodtrycks- och BMI-klassning på svensk vårdcentral (SSYK 2224, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `2224-05` (Distriktssköterskor, 75 SCB personas:
"Dokumenterar patientmöten, insatser och medicinska observationer") + `naiss-se/swedish-personas-v3`.
Computes BMI (`vikt_kg / (langd_m^2)` rounded to 1 decimal) and classifies ESC blood
pressure grade (`normalt`, `grad1_hypertoni`, `grad2_hypertoni`, `hypertensiv_kris`).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

BP_RULES = """Regler för hälsokontroll (primärvård):
1. `bmi` = `vikt_kg / (langd_m × langd_m)`, avrundat till 1 decimal med punkt (t.ex. `"24.6"`, 0,05 uppåt).
2. Blodtrycksklass (`blodtrycksklass`, högsta uppfyllda nivå gäller):
   - Systoliskt `>= 180` ELLER diastoliskt `>= 110`: `"hypertensiv_kris"`
   - Annars systoliskt `>= 160` ELLER diastoliskt `>= 100`: `"grad2_hypertoni"`
   - Annars systoliskt `>= 140` ELLER diastoliskt `>= 90`: `"grad1_hypertoni"`
   - Annars: `"normalt"`
Returnera ett JSON-objekt med nycklarna `"bmi"` (sträng med 1 decimal) och `"blodtrycksklass"`.
"""


class DistriktsskoterskaBmiBlodtryck(TypedEnvironment):
    id = "distriktsskoterska_bmi_blodtryck"
    abstention = True

    def generate(self, rng):
        nurse = sample_persona(rng, split=self._split, ssyk_prefix=("222", "532"))
        patient = sample_persona(rng, split=self._split, min_age=30, exclude_uuids={nurse.uuid})

        height_cm = rng.randint(155, 195)
        weight_kg = rng.randint(52, 118)
        sbp = rng.choice([118, 128, 136, 144, 154, 166, 174, 186])
        dbp = rng.choice([72, 80, 86, 92, 98, 104, 112])

        # BMI * 10 = (weight_kg * 100000) / (height_cm * height_cm)
        bmi_x10 = round_half_up(weight_kg * 100000, height_cm * height_cm)
        if sbp >= 180 or dbp >= 110:
            cls = "hypertensiv_kris"
        elif sbp >= 160 or dbp >= 100:
            cls = "grad2_hypertoni"
        elif sbp >= 140 or dbp >= 90:
            cls = "grad1_hypertoni"
        else:
            cls = "normalt"

        missing = rng.random() < 0.12
        omitted = rng.choice(["height", "bp"]) if missing else None

        prompt = (
            f"Du arbetar som distriktssköterska ({nurse.name}) på vårdcentralen i {nurse.kommun} ({nurse.lan}) "
            f"och journalför årskontrollen för {patient.name}, {patient.age} år.\n\n"
            f"- Längd: {'ej mätt' if omitted == 'height' else f'{height_cm} cm ({height_cm / 100:.2f} m)'}\n"
            f"- Vikt: {weight_kg} kg\n"
            f"- Blodtryck (sittande vila): {'ej uppmätt' if omitted == 'bp' else f'{sbp}/{dbp} mmHg'}\n\n"
            + BP_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"bmi": f"{bmi_x10 / 10:.1f}", "blodtrycksklass": cls}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2224", "isced_f": "0913", "task_catalogue_id": "2224-05",
             "persona_uuids": [nurse.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return DistriktsskoterskaBmiBlodtryck()
