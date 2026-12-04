"""NEWS2-bedömning och övervakningsnivå i svensk vård (SSYK 2221/5321, ISCED-F 0913).

Samples real Swedish personas from `naiss-se/swedish-personas-v3` (strict split isolation)
and evaluates National Early Warning Score 2 (NEWS2) according to Swedish clinical guidelines
(Scale 1 vs Scale 2 for hyperkapnisk andningssvikt / KOL), risk tier, and monitoring frequency.
About 12% of tasks omit a required vital parameter -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

NEWS2_RULES = """Regler för NEWS2 (svensk klinisk standard):
- Andningsfrekvens (/min): <=8: 3p | 9-11: 1p | 12-20: 0p | 21-24: 2p | >=25: 3p
- Syremättnad Skala 1 (%): <=91: 3p | 92-93: 2p | 94-95: 1p | >=96: 0p
- Syremättnad Skala 2 (endast vid ordinerad Skala 2 / hyperkapnisk andningssvikt):
  <=83: 3p | 84-85: 2p | 86-87: 1p | 88-92: 0p | 93-94 med syrgas: 1p (luft: 0p) | 95-96 med syrgas: 2p (luft: 0p) | >=97 med syrgas: 3p (luft: 0p)
- Tillförd syrgas: ja = 2p, nej (luft) = 0p
- Systoliskt blodtryck (mmHg): <=90: 3p | 91-100: 2p | 101-110: 1p | 111-219: 0p | >=220: 3p
- Puls (/min): <=40: 3p | 41-50: 1p | 51-90: 0p | 91-110: 1p | 111-130: 2p | >=131: 3p
- Medvetandegrad (ACVPU): A (alert) = 0p | C, V, P eller U = 3p
- Temperatur (°C): <=35,0: 3p | 35,1-36,0: 1p | 36,1-38,0: 0p | 38,1-39,0: 1p | >=39,1: 2p

Risknivå och övervakningsintervall:
- totalpoäng >= 7 -> riskniva: "hög", overvakning: "kontinuerlig"
- totalpoäng 5-6 -> riskniva: "medel", overvakning: "varje timme"
- totalpoäng 0-4 men minst en enskild parameter har 3p -> riskniva: "låg-medel", overvakning: "varje timme"
- totalpoäng 1-4 utan någon 3p-parameter -> riskniva: "låg", overvakning: "var 4-6:e timme"
- totalpoäng 0 -> riskniva: "låg", overvakning: "var 12:e timme"
"""


def _score_rr(v: int) -> int:
    if v <= 8 or v >= 25:
        return 3
    if v <= 11:
        return 1
    if v <= 20:
        return 0
    return 2


def _score_spo2(v: int, scale2: bool, o2: bool) -> int:
    if not scale2:
        if v <= 91:
            return 3
        if v <= 93:
            return 2
        if v <= 95:
            return 1
        return 0
    if v <= 83:
        return 3
    if v <= 85:
        return 2
    if v <= 87:
        return 1
    if v <= 92:
        return 0
    if not o2:
        return 0
    if v <= 94:
        return 1
    if v <= 96:
        return 2
    return 3


def _score_sbp(v: int) -> int:
    if v <= 90 or v >= 220:
        return 3
    if v <= 100:
        return 2
    if v <= 110:
        return 1
    return 0


def _score_hr(v: int) -> int:
    if v <= 40 or v >= 131:
        return 3
    if v <= 50 or 91 <= v <= 110:
        return 1
    if v <= 90:
        return 0
    return 2


def _score_temp(v_tenths: int) -> int:
    if v_tenths <= 350:
        return 3
    if v_tenths <= 360 or 381 <= v_tenths <= 390:
        return 1
    if v_tenths <= 380:
        return 0
    return 2


def compute_news2(rr: int, spo2: int, scale2: bool, o2: bool, sbp: int, hr: int, acvpu: str, temp_tenths: int) -> dict:
    parts = [
        _score_rr(rr),
        _score_spo2(spo2, scale2, o2),
        2 if o2 else 0,
        _score_sbp(sbp),
        _score_hr(hr),
        0 if acvpu == "A" else 3,
        _score_temp(temp_tenths),
    ]
    total = sum(parts)
    has_red = any(p == 3 for p in parts)
    if total >= 7:
        risk, freq = "hög", "kontinuerlig"
    elif total >= 5:
        risk, freq = "medel", "varje timme"
    elif has_red:
        risk, freq = "låg-medel", "varje timme"
    elif total >= 1:
        risk, freq = "låg", "var 4-6:e timme"
    else:
        risk, freq = "låg", "var 12:e timme"
    return {"news2_poang": total, "riskniva": risk, "overvakning": freq}


class NursingNews2Triage(TypedEnvironment):
    id = "nursing_news2_triage"
    abstention = True
    partial_reward = False

    def generate(self, rng):
        nurse = sample_persona(rng, split=self._split, ssyk_prefix=("222", "532"))
        patient = sample_persona(rng, split=self._split, min_age=25, exclude_uuids={nurse.uuid})

        scale2 = rng.random() < 0.25
        o2 = rng.random() < (0.45 if scale2 else 0.25)
        # Sample realistic vital ranges across all risk tiers
        tier = rng.choice(["low", "low_mid", "mid", "high"])
        if tier == "low":
            rr = rng.randint(12, 20)
            spo2 = rng.randint(88, 92) if scale2 else rng.randint(95, 99)
            sbp = rng.randint(112, 165)
            hr = rng.randint(55, 92)
            acvpu = "A"
            temp_t = rng.randint(363, 379)
        elif tier == "low_mid":
            rr = rng.choice([rng.randint(12, 20), rng.randint(25, 29)])
            spo2 = rng.randint(88, 92) if scale2 else rng.randint(94, 98)
            sbp = rng.randint(112, 160)
            hr = rng.randint(60, 95)
            acvpu = rng.choice(["A", "A", "C"])
            temp_t = rng.randint(365, 385)
        elif tier == "mid":
            rr = rng.randint(21, 26)
            spo2 = rng.randint(84, 95) if scale2 else rng.randint(91, 95)
            sbp = rng.randint(95, 130)
            hr = rng.randint(95, 125)
            acvpu = "A"
            temp_t = rng.randint(378, 394)
        else:
            rr = rng.randint(24, 32)
            spo2 = rng.randint(81, 90) if scale2 else rng.randint(87, 92)
            sbp = rng.randint(82, 108)
            hr = rng.randint(112, 142)
            acvpu = rng.choice(["A", "C", "V"])
            temp_t = rng.randint(382, 401)

        missing = rng.random() < 0.12
        vital_keys = ["rr", "spo2", "sbp", "hr", "acvpu", "temp"]
        omitted = rng.choice(vital_keys) if missing else None

        temp_str = f"{temp_t // 10},{temp_t % 10} °C"
        cond_text = ", ".join(patient.conditions) if patient.conditions else "inga kända kroniska diagnoser"
        scale_text = "Skala 2 (ordinerad p.g.a. hyperkapnisk andningssvikt)" if scale2 else "Skala 1 (standard)"

        vitals_lines = [
            f"- Andningsfrekvens: {'ej uppmätt' if omitted == 'rr' else f'{rr} andetag/min'}",
            f"- Syremättnad (SpO2): {'ej uppmätt' if omitted == 'spo2' else f'{spo2} %'} ({scale_text})",
            f"- Tillförd syrgas: {'ja' if o2 else 'nej (rumsluft)'}",
            f"- Systoliskt blodtryck: {'ej uppmätt' if omitted == 'sbp' else f'{sbp} mmHg'}",
            f"- Puls: {'ej uppmätt' if omitted == 'hr' else f'{hr} slag/min'}",
            f"- Medvetandegrad (ACVPU): {'ej bedömd' if omitted == 'acvpu' else acvpu}",
            f"- Temperatur: {'ej uppmätt' if omitted == 'temp' else temp_str}",
        ]

        prompt = (
            f"Du arbetar som {nurse.job_title or 'sjuksköterska'} i {nurse.kommun} ({nurse.lan}).\n"
            f"Patient: {patient.name}, {patient.age} år ({patient.sex.lower()}), bosatt i {patient.kommun}. "
            f"Kända tillstånd i journalen: {cond_text}.\n\n"
            "Aktuella vitalparametrar:\n"
            + "\n".join(vitals_lines)
            + "\n\n"
            + NEWS2_RULES
            + "\nBeräkna total NEWS2-poäng, risknivå och övervakningsintervall. "
            'Returnera ett JSON-objekt med nycklarna `"news2_poang"` (heltal), `"riskniva"` och `"overvakning"`.'
        )

        if missing:
            spec = {"type": "abstain"}
        else:
            expected = compute_news2(rr, spo2, scale2, o2, sbp, hr, acvpu, temp_t)
            spec = {"type": "mapping", "value": expected}

        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "2221",
                "isced_f": "0913",
                "persona_uuids": [nurse.uuid, patient.uuid],
                "scale2": scale2,
                "unanswerable": missing,
            },
        )


def create():
    return NursingNews2Triage()
