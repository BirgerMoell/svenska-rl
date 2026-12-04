"""Skjuvspänning och säkerhetsfaktor i skruvförband (SSYK 2144, ISCED-F 0714).

Grounded in `task_catalogue` blueprint `2144-01` (Civilingenjörsyrken inom
maskinteknik: "Utföra hållfasthetsberäkningar för bärande maskinkomponenter och
skruvförband samt verifiera säkerhetsfaktor") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

SHEAR_RULES = """Hållfasthetsregler för skjuvbelastat skruvförband:
1. Total skjuvkraft i Newton: `F_n = skjuvkraft_kn × 1000`.
2. Total skjuvarea i mm²: `A_tot = antal_skruvar × skjuvarea_per_skruv_mm2`.
3. Skjuvspänning i MPa (= N/mm²): `skjuvspanning_mpa = round(F_n / A_tot, 2)`.
4. Säkerhetsfaktor: `sakerhetsfaktor = round(tillaten_skjuvspanning_mpa / skjuvspanning_mpa, 2)`.
5. `godkant` (bool): `true` om `sakerhetsfaktor >= 1.50`, annars `false`.
Returnera ett JSON-objekt med nycklarna `"skjuvspanning_mpa"` (tal), `"sakerhetsfaktor"` (tal) och `"godkant"` (bool).
"""


class CivilingenjorMaskinSkjuvspanning(TypedEnvironment):
    id = "civilingenjor_maskin_skjuvspanning"
    abstention = True

    def generate(self, rng):
        eng = sample_persona(rng, split=self._split, ssyk_prefix=("214", "311"))
        force_kn = rng.choice([24, 36, 48, 60, 75, 90, 120])
        n_bolts = rng.choice([2, 4, 6, 8])
        area_mm2 = rng.choice([58.0, 84.3, 115.0, 157.0])  # M10, M12, M14, M16 stress areas
        allow_mpa = rng.choice([180.0, 240.0, 320.0])

        tau = round((force_kn * 1000.0) / (n_bolts * area_mm2), 2)
        sf = round(allow_mpa / tau, 2)
        ok = sf >= 1.50

        missing = rng.random() < 0.12
        omitted = rng.choice(["area", "allow"]) if missing else None

        prompt = (
            f"Du arbetar som civilingenjör inom maskinteknik ({eng.name}) i {eng.kommun} ({eng.lan}) "
            "och kontrollerar hållfastheten i ett skjuvbelastat skruvförband.\n\n"
            f"- Dimensionerande skjuvkraft: {force_kn} kN\n"
            f"- Antal bärande skruvar i förbandet: {n_bolts} st\n"
            f"- Skjuvarea per skruv: {'saknas i ritningsunderlag' if omitted == 'area' else f'{area_mm2} mm²'}\n"
            f"- Materialets gränsspänning för skjuvning: {'materialspecifikation saknas' if omitted == 'allow' else f'{allow_mpa} MPa'}\n\n"
            + SHEAR_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"skjuvspanning_mpa": tau, "sakerhetsfaktor": sf, "godkant": ok}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2144", "isced_f": "0714", "task_catalogue_id": "2144-01",
             "persona_uuids": [eng.uuid], "unanswerable": missing},
        )


def create():
    return CivilingenjorMaskinSkjuvspanning()
