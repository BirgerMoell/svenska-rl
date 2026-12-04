"""Mottagningstriage och EKG-indikation för undersköterska (SSYK 5324, ISCED-F 0921).

Grounded in `task_catalogue` blueprint `5324-03` (Undersköterskor, mottagning:
"Ta vitalparametrar och EKG vid ankomst samt larma läkare/sjuksköterska vid
avvikande värden") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

EKG_RULES = """Mottagningsrutin för undersköterska:
1. `ekg_kravs` (bool): `true` om patienten har `brostsmarta == Ja` ELLER `puls < 50` ELLER `puls > 110`, annars `false`.
2. `prioritet` (sträng):
   - `"akut_larm"` om `spo2 < 90` ELLER (`brostsmarta == Ja` OCH (`puls < 50` ELLER `puls > 110`))
   - `"skyndsam"` om inte akut_larm, men `spo2 < 95` ELLER `brostsmarta == Ja` ELLER `puls < 50` ELLER `puls > 110`
   - `"ordinarie"` i övriga fall.
Returnera ett JSON-objekt med nycklarna `"ekg_kravs"` (bool) och `"prioritet"` (sträng).
"""


class UnderskoterskaMottagningEkgTriage(TypedEnvironment):
    id = "underskoterska_mottagning_ekg_triage"
    abstention = True

    def generate(self, rng):
        nurse_aide = sample_persona(rng, split=self._split, ssyk_prefix=("532", "222"))
        patient = sample_persona(rng, split=self._split)
        spo2 = rng.choice([86, 88, 91, 93, 95, 97, 98, 99])
        pulse = rng.choice([44, 48, 58, 72, 86, 102, 118, 128])
        chest_pain = rng.choice([True, False])

        ekg = chest_pain or pulse < 50 or pulse > 110
        if spo2 < 90 or (chest_pain and (pulse < 50 or pulse > 110)):
            prio = "akut_larm"
        elif spo2 < 95 or ekg:
            prio = "skyndsam"
        else:
            prio = "ordinarie"

        missing = rng.random() < 0.12
        omitted = rng.choice(["spo2", "pulse"]) if missing else None

        prompt = (
            f"Du arbetar som mottagningsundersköterska ({nurse_aide.name}) i {nurse_aide.kommun} ({nurse_aide.lan}) "
            f"och tar emot patienten {patient.name}.\n\n"
            f"- Syremättnad (SpO2): {'ej uppmätt' if omitted == 'spo2' else f'{spo2} %'}\n"
            f"- Hjärtfrekvens (puls): {'saknas' if omitted == 'pulse' else f'{pulse} slag/min'}\n"
            f"- Bröstsmärta eller tryck över bröstet: {'Ja' if chest_pain else 'Nej'}\n\n"
            + EKG_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"ekg_kravs": ekg, "prioritet": prio}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5324", "isced_f": "0921", "task_catalogue_id": "5324-03",
             "persona_uuids": [nurse_aide.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return UnderskoterskaMottagningEkgTriage()
