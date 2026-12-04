"""Validering av kliniska provsvar i labbsystem (SSYK 3212, ISCED-F 0914).

Grounded in `task_catalogue` blueprint `3212-07` (Biomedicinska analytiker m.fl., 112 SCB
personas: "Validerar och granskar analyssvar i labbsystemet innan resultaten skickas till
ansvarig läkare") + `naiss-se/swedish-personas-v3`.
Checks sex-specific Swedish reference intervals (Hb, Kalium, Kreatinin, CRP) and critical
panic call-back limits (`akut_ringlista`).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

LAB_RULES = """Referensintervall och akutringgränser (klinisk kemi):
- **B-Hb (g/L)**:
  - Normalt: Kvinna `117–153`, Man `134–170`
  - Akutringgräns: `< 75`
- **P-Kalium (mmol/L)**:
  - Normalt: `3,5–4,6`
  - Akutringgräns: `< 2,8` eller `> 6,0`
- **P-Kreatinin (µmol/L)**:
  - Normalt: Kvinna `45–90`, Man `60–105`
  - Akutringgräns: `> 300`
- **P-CRP (mg/L)**:
  - Normalt: `< 5` (dvs. `<= 4`)
  - Akutringgräns: `> 200`

Klassificera varje analys som `"normal"`, `"avvikande"` (utanför referensintervall men ej akutringgräns) eller `"akut_ringlista"` (uppfyller akutringgräns).
Returnera ett JSON-objekt med nycklarna `"B-Hb"`, `"P-Kalium"`, `"P-Kreatinin"` och `"P-CRP"`.
"""


def _cls(val, lo, hi, crit_fn):
    if crit_fn(val):
        return "akut_ringlista"
    if lo <= val <= hi:
        return "normal"
    return "avvikande"


class BmaLabbReferensintervall(TypedEnvironment):
    id = "bma_labb_referensintervall"
    abstention = True

    def generate(self, rng):
        bma = sample_persona(rng, split=self._split, ssyk_prefix=("321", "222"))
        patient = sample_persona(rng, split=self._split, min_age=20, exclude_uuids={bma.uuid})
        is_female = patient.sex.lower().startswith("k")

        hb = rng.choice([68, 74, 108, 122, 145, 165, 182])
        k_x10 = rng.choice([25, 31, 38, 43, 52, 63])
        krea = rng.choice([55, 78, 96, 145, 340])
        crp = rng.choice([2, 4, 18, 85, 235])

        hb_lo, hb_hi = (117, 153) if is_female else (134, 170)
        kr_lo, kr_hi = (45, 90) if is_female else (60, 105)

        expected = {
            "B-Hb": _cls(hb, hb_lo, hb_hi, lambda v: v < 75),
            "P-Kalium": _cls(k_x10, 35, 46, lambda v: v < 28 or v > 60),
            "P-Kreatinin": _cls(krea, kr_lo, kr_hi, lambda v: v > 300),
            "P-CRP": _cls(crp, 0, 4, lambda v: v > 200),
        }

        missing = rng.random() < 0.12
        omitted = rng.choice(["hb", "k", "krea", "crp"]) if missing else None

        prompt = (
            f"Du arbetar som biomedicinsk analytiker ({bma.name}) på klinisk kemi i {bma.kommun} ({bma.lan}) "
            "och validerar provsvar i LIMS.\n"
            f"Patient: {patient.name}, {patient.age} år (**{patient.sex}**).\n\n"
            "Analyssvar:\n"
            f"- B-Hb: {'hemolyserat prov / saknas' if omitted == 'hb' else f'{hb} g/L'}\n"
            f"- P-Kalium: {'hemolyserat prov / saknas' if omitted == 'k' else f'{k_x10 // 10},{k_x10 % 10} mmol/L'}\n"
            f"- P-Kreatinin: {'ej analyserat' if omitted == 'krea' else f'{krea} µmol/L'}\n"
            f"- P-CRP: {'ej analyserat' if omitted == 'crp' else f'{crp} mg/L'}\n\n"
            + LAB_RULES
        )
        spec = {"type": "abstain"} if missing else {"type": "mapping", "value": expected}
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3212", "isced_f": "0914", "task_catalogue_id": "3212-07",
             "persona_uuids": [bma.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return BmaLabbReferensintervall()
