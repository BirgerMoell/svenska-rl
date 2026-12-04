"""CHA2DS2-VASc strokeriskbedömning vid förmaksflimmer (SSYK 2212, ISCED-F 0912).

Grounded in `task_catalogue` blueprint `2212-03` (ST-läkare, 112 SCB personas: "Dokumenterar
patientmöten, beslut och medicinska åtgärder i patientjournalen") + `naiss-se/swedish-personas-v3`
(uses real persona `age`, `sex`, and health `conditions`).
Computes the clinical CHA2DS2-VASc score (0–9) and Swedish anticoagulation recommendation
(ESC / Socialstyrelsen: male >= 2 or female >= 3 -> `rekommenderas`; male == 1 or female == 2
-> `overvags`; else `ej_indicerat`).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

CHADS_RULES = """Regler för CHA2DS2-VASc (Socialstyrelsen / ESC – förmaksflimmer):
- **C** (Hjärtsvikt): `ja` = 1 p
- **H** (Hypertoni / högt blodtryck): `ja` = 1 p
- **A2** (Ålder >= 75 år): 2 p
- **D** (Diabetes): `ja` = 1 p
- **S2** (Tidigare stroke/TIA): `ja` = 2 p
- **V** (Kärlsjukdom / kranskärlssjukdom): `ja` = 1 p
- **A** (Ålder 65–74 år): 1 p (ej dubbelräknat med >= 75 år)
- **Sc** (Kvinna): 1 p (Man = 0 p)

Rekommendation för antikoagulation (`antikoagulation`):
- Man: poäng `>= 2` -> `"rekommenderas"`, `1` -> `"overvags"`, `0` -> `"ej_indicerat"`.
- Kvinna: poäng `>= 3` -> `"rekommenderas"`, `2` -> `"overvags"`, `<= 1` -> `"ej_indicerat"`.
Returnera ett JSON-objekt med nycklarna `"poang"` (heltal) och `"antikoagulation"`.
"""


class StLakareCha2ds2Vasc(TypedEnvironment):
    id = "st_lakare_cha2ds2_vasc"
    abstention = True

    def generate(self, rng):
        doc = sample_persona(rng, split=self._split, ssyk_prefix=("221", "222"))
        patient = sample_persona(rng, split=self._split, min_age=45, exclude_uuids={doc.uuid})
        is_female = patient.sex.lower().startswith("k")

        chf = rng.random() < 0.25
        htn = ("högt blodtryck" in [c.lower() for c in patient.conditions]) or (rng.random() < 0.4)
        dm = rng.random() < 0.25
        stroke = ("stroke" in [c.lower() for c in patient.conditions]) or (rng.random() < 0.15)
        vasc = ("kranskärlssjukdom" in [c.lower() for c in patient.conditions]) or (rng.random() < 0.2)

        age_pts = 2 if patient.age >= 75 else (1 if patient.age >= 65 else 0)
        score = (
            (1 if chf else 0)
            + (1 if htn else 0)
            + age_pts
            + (1 if dm else 0)
            + (2 if stroke else 0)
            + (1 if vasc else 0)
            + (1 if is_female else 0)
        )
        if is_female:
            rec = "rekommenderas" if score >= 3 else ("overvags" if score == 2 else "ej_indicerat")
        else:
            rec = "rekommenderas" if score >= 2 else ("overvags" if score == 1 else "ej_indicerat")

        missing = rng.random() < 0.12
        omitted = rng.choice(["stroke", "chf"]) if missing else None

        prompt = (
            f"Du arbetar som ST-läkare ({doc.name}) på medicinmottagningen i {doc.kommun} ({doc.lan}) "
            f"och gör en CHA2DS2-VASc-bedömning för nyupptäckt förmaksflimmer.\n"
            f"Patient: {patient.name}, **{patient.age} år**, **{patient.sex}**.\n\n"
            "Anamnes:\n"
            f"- Hjärtsvikt: {'journaluppgift saknas' if omitted == 'chf' else ('ja' if chf else 'nej')}\n"
            f"- Hypertoni (högt blodtryck): {'ja' if htn else 'nej'}\n"
            f"- Diabetes: {'ja' if dm else 'nej'}\n"
            f"- Tidigare stroke eller TIA: {'journaluppgift saknas' if omitted == 'stroke' else ('ja' if stroke else 'nej')}\n"
            f"- Kärlsjukdom / kranskärlssjukdom: {'ja' if vasc else 'nej'}\n\n"
            + CHADS_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"poang": score, "antikoagulation": rec}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2212", "isced_f": "0912", "task_catalogue_id": "2212-03",
             "persona_uuids": [doc.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return StLakareCha2ds2Vasc()
