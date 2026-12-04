"""Elevhälsans vaccinationsbedömning och samtyckeskontroll (SSYK 2233, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `2233-05` (Skolsköterskor: "Planera och
genomföra skolvaccinationer enligt det nationella barnvaccinationsprogrammet
samt kontrollera vårdnadshavares samtycke") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

VACCINES = [
    ("MPR (mässling, påssjuka, röda hund)", 2),
    ("HPV (humant papillomvirus)", 5),
    ("dTp (difteri, stelkramp, kikhosta)", 8),
]

VAX_RULES = """Regler för skolvaccination (elevhälsan):
1. `samtycke_komplett` (bool): `true` om alla vårdnadshavare har signerat (`antal_signerade == antal_vardnadshavare`), annars `false`.
2. `beslut` (sträng):
   - `"avvakta_lakarbedomning"` om eleven har känd allvarlig allergisk reaktion mot tidigare dos (`allergi_kontraindikation == Ja`) ELLER har feber >= 38.0 °C.
   - `"inhamta_samtycke"` om ingen medicinsk kontraindikation/feber föreligger, men `samtycke_komplett == false`.
   - `"vaccinera"` om ingen kontraindikation, feber < 38.0 °C OCH `samtycke_komplett == true`.
Returnera ett JSON-objekt med nycklarna `"samtycke_komplett"` (bool) och `"beslut"` (sträng).
"""


class SkolskoterskaVaccinationSamtycke(TypedEnvironment):
    id = "skolskoterska_vaccination_samtycke"
    abstention = True

    def generate(self, rng):
        nurse = sample_persona(rng, split=self._split, ssyk_prefix=("223", "222"))
        vax_name, grade = rng.choice(VACCINES)
        n_guardians = rng.choice([1, 2, 2])
        n_signed = rng.randint(0, n_guardians)
        temp_c = rng.choice([36.6, 36.9, 37.2, 37.6, 38.1, 38.7])
        allergy = rng.random() < 0.18

        consent_ok = n_signed == n_guardians
        if allergy or temp_c >= 38.0:
            decision = "avvakta_lakarbedomning"
        elif not consent_ok:
            decision = "inhamta_samtycke"
        else:
            decision = "vaccinera"

        missing = rng.random() < 0.12
        omitted = rng.choice(["signed", "temp"]) if missing else None

        prompt = (
            f"Du arbetar som skolsköterska ({nurse.name}) i {nurse.kommun} ({nurse.lan}) "
            f"och kontrollerar vaccinationsunderlaget för en elev i årskurs {grade} inför {vax_name}.\n\n"
            f"- Antal vårdnadshavare: {n_guardians}\n"
            f"- Antal signerade samtyckesblanketter: {'blankett saknas i elevjournalen' if omitted == 'signed' else n_signed}\n"
            f"- Elevens kroppstemperatur idag: {'ej kontrollerad' if omitted == 'temp' else f'{temp_c} °C'}\n"
            f"- Känd allvarlig allergisk reaktion mot tidigare dos: {'Ja' if allergy else 'Nej'}\n\n"
            + VAX_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"samtycke_komplett": consent_ok, "beslut": decision}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2233", "isced_f": "0913", "task_catalogue_id": "2233-05",
             "persona_uuids": [nurse.uuid], "unanswerable": missing},
        )


def create():
    return SkolskoterskaVaccinationSamtycke()
