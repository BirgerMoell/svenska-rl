"""Kariesriskbedömning och revisionsintervall hos tandhygienist (SSYK 3250, ISCED-F 0911).

Grounded in `task_catalogue` blueprint `3250-09` (Tandhygienister, 56 SCB personas:
"Dokumenterar utförda behandlingar, observationer och behandlingsplaner")
+ `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

KARIES_RULES = """Regler för kariesrisk och revisionsintervall (Folktandvården):
Poängsätt patientens riskfaktorer:
- Nya kariesangrepp senaste 2 åren: `0` = 0 p | `1` = 1 p | `>= 2` = 3 p
- Plackindex (BoP/plack): `< 20 %` = 0 p | `20–40 %` = 1 p | `> 40 %` = 2 p
- Tandborstning med fluortandkräm 2 ggr/dag: `ja` = 0 p | `nej` = 2 p
- Muntorrhet (läkemedelsbiverkan/sjukdom): `nej` = 0 p | `ja` = 2 p
Riskgrupp och revisionsintervall:
- `0–1 p`: `"riskgrupp": "lag"`, `"intervall_manader": 24`
- `2–4 p`: `"riskgrupp": "medel"`, `"intervall_manader": 12`
- `>= 5 p`: `"riskgrupp": "hog"`, `"intervall_manader": 6`
Returnera ett JSON-objekt med nycklarna `"riskpoang"` (heltal), `"riskgrupp"` och `"intervall_manader"` (heltal).
"""


class TandhygienistKariesRisk(TypedEnvironment):
    id = "tandhygienist_karies_risk"
    abstention = True

    def generate(self, rng):
        hyg = sample_persona(rng, split=self._split, ssyk_prefix=("325", "226", "535"))
        patient = sample_persona(rng, split=self._split, min_age=20, exclude_uuids={hyg.uuid})

        lesions = rng.choice([0, 0, 1, 2, 3])
        plaque = rng.choice([10, 18, 25, 35, 45, 60])
        fluoride = rng.random() < 0.75
        dry_mouth = rng.random() < 0.3

        pts = (
            (0 if lesions == 0 else (1 if lesions == 1 else 3))
            + (0 if plaque < 20 else (1 if plaque <= 40 else 2))
            + (0 if fluoride else 2)
            + (2 if dry_mouth else 0)
        )
        if pts <= 1:
            grp, iv = "lag", 24
        elif pts <= 4:
            grp, iv = "medel", 12
        else:
            grp, iv = "hog", 6

        missing = rng.random() < 0.12
        omitted = rng.choice(["plaque", "lesions"]) if missing else None

        prompt = (
            f"Du arbetar som tandhygienist ({hyg.name}) i {hyg.kommun} ({hyg.lan}) och gör en "
            f"kariesriskbedömning för patienten {patient.name}, {patient.age} år.\n\n"
            f"- Nya kariesangrepp senaste 2 åren: {'röntgen ej granskad' if omitted == 'lesions' else f'{lesions} st'}\n"
            f"- Plackindex: {'ej uppmätt' if omitted == 'plaque' else f'{plaque} %'}\n"
            f"- Borstar med fluortandkräm 2 ggr/dag: `{'ja' if fluoride else 'nej'}`\n"
            f"- Muntorrhet: `{'ja' if dry_mouth else 'nej'}`\n\n"
            + KARIES_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"riskpoang": pts, "riskgrupp": grp, "intervall_manader": iv}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3250", "isced_f": "0911", "task_catalogue_id": "3250-09",
             "persona_uuids": [hyg.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return TandhygienistKariesRisk()
