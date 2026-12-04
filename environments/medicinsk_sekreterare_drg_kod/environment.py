"""Diagnoskodning (ICD-10-SE) och KVÅ-kontroll för medicinsk sekreterare (SSYK 4117, ISCED-F 0415).

Grounded in `task_catalogue` blueprint `4117-01` (Medicinska sekreterare, vårdadministratörer,
187 SCB personas: "Skriva patientjournaler och utskrifter baserat på diktat från läkare")
+ `naiss-se/swedish-personas-v3`.
Maps a Swedish clinical dictation summary to its exact ICD-10-SE primary diagnosis code
and KVÅ procedure code from an explicit hospital coding table.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

ICD_TABLE = [
    ("I10.9", "Essentiell hypertoni (högt blodtryck)"),
    ("I48.9", "Förmaksflimmer och förmaksfladder"),
    ("J45.9", "Astma, ospecificerad"),
    ("E11.9", "Typ 2-diabetes utan komplikationer"),
    ("M17.9", "Knäledsartros, ospecificerad"),
    ("F32.1", "Medelsvår depressiv episod"),
]

KVA_TABLE = [
    ("AF015", "Blodtrycksmätning / 24-timmarsregistrering"),
    ("AF016", "Vilo-EKG"),
    ("GA004", "Spirometri"),
    ("DU011", "Strukturerad psykiatrisk skattning"),
    ("DV091", "Standardiserad levnadsvanerådgivning"),
]

CODE_RULES = """Kodtabell (ICD-10-SE huvuddiagnos och KVÅ-åtgärd):
- ICD-10-SE: `I10.9` = Essentiell hypertoni | `I48.9` = Förmaksflimmer | `J45.9` = Astma | `E11.9` = Typ 2-diabetes | `M17.9` = Knäledsartros | `F32.1` = Medelsvår depressiv episod
- KVÅ: `AF015` = Blodtrycksmätning/24h | `AF016` = Vilo-EKG | `GA004` = Spirometri | `DU011` = Psykiatrisk skattning | `DV091` = Levnadsvanerådgivning

Returnera ett JSON-objekt med nycklarna `"huvuddiagnos"` (ICD-10-SE-kod) och `"kva_kod"` (KVÅ-kod).
"""


class MedicinskSekreterareDrgKod(TypedEnvironment):
    id = "medicinsk_sekreterare_drg_kod"
    abstention = True

    def generate(self, rng):
        sec = sample_persona(rng, split=self._split, ssyk_prefix=("411", "334"))
        patient = sample_persona(rng, split=self._split, min_age=25, exclude_uuids={sec.uuid})

        icd_code, icd_desc = rng.choice(ICD_TABLE)
        kva_code, kva_desc = rng.choice(KVA_TABLE)
        missing = rng.random() < 0.12
        omitted = rng.choice(["icd", "kva"]) if missing else None

        prompt = (
            f"Du arbetar som medicinsk sekreterare ({sec.name}) på en vårdcentral i {sec.kommun} ({sec.lan}) "
            f"och diagnoskodar ett läkardiktat för patienten {patient.name}, {patient.age} år.\n\n"
            "Utdrag ur läkardiktat:\n"
            f"- Bedömning / huvuddiagnos: {'diktat avbrutet – diagnos saknas' if omitted == 'icd' else icd_desc}\n"
            f"- Utförd åtgärd vid besöket: {'åtgärd ej dikterad' if omitted == 'kva' else kva_desc}\n\n"
            + CODE_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"huvuddiagnos": icd_code, "kva_kod": kva_code}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "4117", "isced_f": "0415", "task_catalogue_id": "4117-01",
             "persona_uuids": [sec.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return MedicinskSekreterareDrgKod()
