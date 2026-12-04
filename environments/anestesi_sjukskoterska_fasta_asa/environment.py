"""Preoperativ fastekontroll och ASA-bedömning (SSYK 2223, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `2223-06` (Anestesisjuksköterskor:
"Kontrollera fastetider, ASA-klassificering och anestesiklarhet inför planerat
ingrepp") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

ANESTH_RULES = """Preoperativa regler för elektiv narkos (SFAI):
1. `fasta_godkand` (bool): `true` om BÅDE `timmar_sedan_fast_foda >= 6.0` OCH `timmar_sedan_klar_dryck >= 2.0`, annars `false`.
2. `anestesi_beslut` (sträng):
   - `"skjut_upp"` om `fasta_godkand == false`.
   - `"konsultera_anestesilakare"` om `fasta_godkand == true` OCH (`asa_klass >= 3` ELLER `svår_luftvag_misstankt == Ja`).
   - `"klar_for_sovsattning"` om `fasta_godkand == true` OCH `asa_klass <= 2` OCH `svår_luftvag_misstankt == Nej`.
Returnera ett JSON-objekt med nycklarna `"fasta_godkand"` (bool) och `"anestesi_beslut"` (sträng).
"""


class AnestesiSjukskoterskaFastaAsa(TypedEnvironment):
    id = "anestesi_sjukskoterska_fasta_asa"
    abstention = True

    def generate(self, rng):
        nurse = sample_persona(rng, split=self._split, ssyk_prefix=("222", "223"))
        patient = sample_persona(rng, split=self._split)
        solid_h = rng.choice([3.5, 4.5, 5.5, 6.0, 7.5, 9.0, 11.0])
        clear_h = rng.choice([0.5, 1.0, 1.5, 2.0, 2.5, 4.0, 6.0])
        asa = rng.choice([1, 2, 3, 4])
        diff_airway = rng.choice([True, False])

        fast_ok = (solid_h >= 6.0) and (clear_h >= 2.0)
        if not fast_ok:
            decision = "skjut_upp"
        elif asa >= 3 or diff_airway:
            decision = "konsultera_anestesilakare"
        else:
            decision = "klar_for_sovsattning"

        missing = rng.random() < 0.12
        omitted = rng.choice(["solid", "clear"]) if missing else None

        prompt = (
            f"Du arbetar som anestesisjuksköterska ({nurse.name}) i {nurse.kommun} ({nurse.lan}) "
            f"och gör inskrivningskontroll inför elektiv operation för patienten {patient.name}.\n\n"
            f"- Tid sedan senaste intag av fast föda: {'ej efterfrågad' if omitted == 'solid' else f'{solid_h} timmar'}\n"
            f"- Tid sedan senaste intag av klar dryck: {'saknas i checklistan' if omitted == 'clear' else f'{clear_h} timmar'}\n"
            f"- Patientens ASA-klass: ASA {asa}\n"
            f"- Misstänkt svår luftväg: {'Ja' if diff_airway else 'Nej'}\n\n"
            + ANESTH_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"fasta_godkand": fast_ok, "anestesi_beslut": decision}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2223", "isced_f": "0913", "task_catalogue_id": "2223-06",
             "persona_uuids": [nurse.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return AnestesiSjukskoterskaFastaAsa()
