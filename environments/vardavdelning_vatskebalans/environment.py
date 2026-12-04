"""Dygnets vätskebalans på svensk vårdavdelning (SSYK 5323, ISCED-F 0921).

Grounded in `task_catalogue` blueprint `5323-04` (Undersköterskor, vård- och specialavdelning,
438 SCB personas: "Dokumenterar utförda vårdinsatser, observationer och patientens mående")
+ `naiss-se/swedish-personas-v3`.
Computes 24-hour fluid intake (oral + IV in mL), output (urine + drain + emesis in mL),
net balance (`balans_ml = in - ut`), and clinical status (`positiv_varning` if > +1000 mL,
`negativ_varning` if < -500 mL, else `normal`).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

FLUID_RULES = """Regler för dygnsvätskebalans (svensk slutenvård):
1. `in_ml` = summan av all tillförd vätska i mL (per os / dryck, infusioner och sondmat).
2. `ut_ml` = summan av alla uppmätta förluster i mL (urin, dränage och kräkning).
3. `balans_ml` = `in_ml - ut_ml` (kan vara negativt heltal).
4. Klinisk flagga (`status`):
   - `balans_ml > 1000` -> `"positiv_varning"`
   - `balans_ml < -500` -> `"negativ_varning"`
   - `-500 <= balans_ml <= 1000` -> `"normal"`
Returnera ett JSON-objekt med nycklarna `"in_ml"`, `"ut_ml"`, `"balans_ml"` (heltal) och `"status"`.
"""


class VardavdelningVatskebalans(TypedEnvironment):
    id = "vardavdelning_vatskebalans"
    abstention = True

    def generate(self, rng):
        nurse_aid = sample_persona(rng, split=self._split, ssyk_prefix=("532", "222"))
        patient = sample_persona(rng, split=self._split, min_age=40, exclude_uuids={nurse_aid.uuid})

        intake = [
            ("Dryck (per os)", rng.randint(400, 1400)),
            ("Infusion Ringer-Acetat", rng.choice([0, 500, 1000, 1500, 2000])),
            ("Infusion Glukos 5 %", rng.choice([0, 500, 1000])),
        ]
        output = [
            ("Urin (KAD / mätning)", rng.randint(600, 2200)),
            ("Sårdränage", rng.choice([0, 80, 150, 240, 380])),
            ("Kräkning / ventrikelretention", rng.choice([0, 0, 150, 350])),
        ]
        in_ml = sum(v for _, v in intake)
        ut_ml = sum(v for _, v in output)
        bal = in_ml - ut_ml
        if bal > 1000:
            st = "positiv_varning"
        elif bal < -500:
            st = "negativ_varning"
        else:
            st = "normal"

        missing = rng.random() < 0.12
        omitted_out = rng.randrange(len(output)) if missing else None

        in_lines = [f"- {k}: {v} mL" for k, v in intake]
        out_lines = [
            f"- {k}: {'ej mätt under nattpasset' if i == omitted_out else f'{v} mL'}"
            for i, (k, v) in enumerate(output)
        ]
        conds = ", ".join(patient.conditions) if patient.conditions else "inga angivna"
        prompt = (
            f"Du arbetar som undersköterska ({nurse_aid.name}) på en vårdavdelning i {nurse_aid.kommun} ({nurse_aid.lan}) "
            f"och summerar dygnets vätskebalans i Cosmic för patienten {patient.name}, {patient.age} år (tillstånd: {conds}).\n\n"
            "**Tillförsel (IN):**\n" + "\n".join(in_lines)
            + "\n\n**Förluster (UT):**\n" + "\n".join(out_lines)
            + "\n\n" + FLUID_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"in_ml": in_ml, "ut_ml": ut_ml, "balans_ml": bal, "status": st}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5323", "isced_f": "0921", "task_catalogue_id": "5323-04",
             "persona_uuids": [nurse_aid.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return VardavdelningVatskebalans()
