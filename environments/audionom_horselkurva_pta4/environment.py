"""Audiometri: tonmedelvärde (PTA4) och hörapparatindikation (SSYK 2283, ISCED-F 0916).

Grounded in `task_catalogue` blueprint `2283-08` (Audionomer och logopeder:
"Utföra tonaudiometri, beräkna tonmedelvärde (PTA4) och bedöma behov av
hörapparatutprovning") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

PTA_RULES = """Bedömningsregler för tonaudiometri (PTA4):
1. `pta4_db` = aritmetiskt medelvärde av hörtrösklarna vid 500 Hz, 1000 Hz, 2000 Hz och 4000 Hz, avrundat till 2 decimaler.
2. `grad` (sträng enligt WHO/klinisk skala):
   - `"normal"` om `pta4_db < 20.0`
   - `"latt"` om `20.0 <= pta4_db < 35.0`
   - `"mattlig"` om `35.0 <= pta4_db < 50.0`
   - `"grav"` om `pta4_db >= 50.0`
3. `horapparat_rekommenderas` (bool): `true` om `pta4_db >= 30.0`, annars `false`.
Returnera ett JSON-objekt med nycklarna `"pta4_db"` (tal), `"grad"` (sträng) och `"horapparat_rekommenderas"` (bool).
"""


class AudionomHorselkurvaPta4(TypedEnvironment):
    id = "audionom_horselkurva_pta4"
    abstention = True

    def generate(self, rng):
        aud = sample_persona(rng, split=self._split, ssyk_prefix=("228", "222"))
        patient = sample_persona(rng, split=self._split)
        ear = rng.choice(["höger öra", "vänster öra"])
        base = rng.choice([10, 20, 30, 40, 55])
        f500 = max(0, base + rng.choice([-5, 0, 5]))
        f1000 = max(0, base + rng.choice([-5, 0, 5, 10]))
        f2000 = max(0, base + rng.choice([0, 5, 10, 15]))
        f4000 = max(0, base + rng.choice([5, 10, 15, 20]))

        pta4 = round((f500 + f1000 + f2000 + f4000) / 4.0, 2)
        if pta4 < 20.0:
            grade = "normal"
        elif pta4 < 35.0:
            grade = "latt"
        elif pta4 < 50.0:
            grade = "mattlig"
        else:
            grade = "grav"
        aid = pta4 >= 30.0

        missing = rng.random() < 0.12
        omitted = rng.choice(["f2000", "f4000"]) if missing else None

        prompt = (
            f"Du arbetar som legitimerad audionom ({aud.name}) i {aud.kommun} ({aud.lan}) "
            f"och bedömer tonaudiogrammet för {patient.name} ({ear}).\n\n"
            f"- 500 Hz: {f500} dB HL\n"
            f"- 1000 Hz: {f1000} dB HL\n"
            f"- 2000 Hz: {'ej uppmätt (maskeringsfel)' if omitted == 'f2000' else f'{f2000} dB HL'}\n"
            f"- 4000 Hz: {'saknas i audiogrammet' if omitted == 'f4000' else f'{f4000} dB HL'}\n\n"
            + PTA_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"pta4_db": pta4, "grad": grade, "horapparat_rekommenderas": aid}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2283", "isced_f": "0916", "task_catalogue_id": "2283-08",
             "persona_uuids": [aud.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return AudionomHorselkurvaPta4()
