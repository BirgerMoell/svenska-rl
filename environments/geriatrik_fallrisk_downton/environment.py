"""Fallriskbedömning enligt Downton Fall Risk Index i geriatrik (SSYK 2227, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `2227-05` (Geriatriksjuksköterskor, 103 SCB personas:
"Dokumenterar patientens hälsotillstånd, utförda åtgärder och observationer")
+ `naiss-se/swedish-personas-v3`.
Computes the Swedish Senior Alert / Downton Fall Risk Index (DFRI, 0–11 points) across
previous falls, 5 risk-medication classes, 3 sensory deficits, confusion, and unsafe gait;
score >= 3 indicates high fall risk (`hog_fallrisk`).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

DFRI_RULES = """Regler för Downton Fall Risk Index (DFRI – Senior Alert, Sverige):
- **Tidigare kända fall** (senaste året): `ja` = 1 p, `nej` = 0 p.
- **Läkemedel** (1 p per förekommande kategori av följande 5): lugnande/sömnmedel, diuretika, blodtryckssänkande (ej diuretika), antiparkinsonmedel, antidepressiva. (Övriga läkemedel ger 0 p.)
- **Sensoriska funktionsnedsättningar** (1 p per förekommande): synnedsättning, hörselnedsättning, nedsatt motorik/känsel i extremiteter.
- **Kognitiv funktionsnedsättning** (ej orienterad / konfusion): `ja` = 1 p, `nej` = 0 p.
- **Gångförmåga**: `säker utan hjälpmedel` eller `säker med hjälpmedel` = 0 p; `osäker` = 1 p.
- **Riskbedömning (`riskniva`)**: totalpoäng `>= 3` -> `"hog_fallrisk"`; annars `"lag_fallrisk"`.
Returnera ett JSON-objekt med nycklarna `"dfri_poang"` (heltal) och `"riskniva"` (`"hog_fallrisk"` eller `"lag_fallrisk"`).
"""

RISK_MEDS = ["lugnande/sömnmedel", "diuretika", "blodtryckssänkande", "antiparkinsonmedel", "antidepressiva"]
OTHER_MEDS = ["paracetamol", "vitamin B12", "omeprazol"]
SENSORY = ["synnedsättning", "hörselnedsättning", "nedsatt motorik i extremiteter"]


class GeriatrikFallriskDownton(TypedEnvironment):
    id = "geriatrik_fallrisk_downton"
    abstention = True

    def generate(self, rng):
        nurse = sample_persona(rng, split=self._split, ssyk_prefix=("222", "532"))
        patient = sample_persona(rng, split=self._split, min_age=72, exclude_uuids={nurse.uuid})

        prev_fall = rng.random() < 0.4
        meds_risk = rng.sample(RISK_MEDS, k=rng.randint(0, 3))
        meds_other = rng.sample(OTHER_MEDS, k=rng.randint(0, 2))
        all_meds = meds_risk + meds_other
        rng.shuffle(all_meds)
        sens = rng.sample(SENSORY, k=rng.randint(0, 2))
        confused = rng.random() < 0.25
        gait = rng.choice(["säker utan hjälpmedel", "säker med hjälpmedel", "osäker"])

        score = (1 if prev_fall else 0) + len(meds_risk) + len(sens) + (1 if confused else 0) + (1 if gait == "osäker" else 0)
        risk = "hog_fallrisk" if score >= 3 else "lag_fallrisk"

        missing = rng.random() < 0.12
        omitted = rng.choice(["fall", "gait"]) if missing else None

        conds = ", ".join(patient.conditions) if patient.conditions else "inga angivna"
        prompt = (
            f"Du arbetar som geriatriksjuksköterska ({nurse.name}) i {nurse.kommun} ({nurse.lan}) och gör en "
            f"fallriskbedömning enligt Downton Fall Risk Index för {patient.name}, {patient.age} år (diagnoser: {conds}).\n\n"
            f"- Tidigare kända fall senaste året: {'ej efterfrågat' if omitted == 'fall' else ('ja' if prev_fall else 'nej')}\n"
            f"- Aktuella läkemedelsgrupper: {', '.join(all_meds) if all_meds else 'inga'}\n"
            f"- Sensoriska funktionsnedsättningar: {', '.join(sens) if sens else 'inga'}\n"
            f"- Kognitiv nedsättning / konfusion: {'ja' if confused else 'nej'}\n"
            f"- Gångförmåga: {'ej bedömd' if omitted == 'gait' else gait}\n\n"
            + DFRI_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"dfri_poang": score, "riskniva": risk}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2227", "isced_f": "0913", "task_catalogue_id": "2227-05",
             "persona_uuids": [nurse.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return GeriatrikFallriskDownton()
