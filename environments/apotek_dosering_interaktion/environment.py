"""Receptkontroll: dygnsdos, njurfunktion och interaktioner på svenskt apotek (SSYK 2281, ISCED-F 0916).

Grounded in `naiss-se/swedish-personas-v3` (age, conditions, kommun).
Verifies a Swedish pharmacy prescription against explicit clinical dispensing rules:
1. Computes total prescribed daily dose (mg/dygn) = styrka × tabletter_per_tillfalle × tillfallen_per_dygn.
2. Checks max daily dose (adjusted downward when eGFR < 45 mL/min).
3. Checks explicit D-interaction contraindications with the patient's current medications.
Returns `{"dygnsdos_mg": int, "atgard": "expediera" | "kontakta_lakare"}`; ~12% omit eGFR or
tablet strength -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

DRUGS = [
    ("Apixaban", 5, 10, 5, ["Karbamazepin", "Ketokonazol"]),
    ("Metformin", 500, 2000, 1000, ["Kontrastmedel jod"]),
    ("Gabapentin", 300, 1800, 900, ["Morfin hög dos"]),
    ("Allopurinol", 100, 300, 100, ["Azatioprin"]),
    ("Ibuprofen", 400, 1200, 400, ["Warfarin", "Litium"]),
]

SAFE_MEDS = ["Omeprazol", "Atorvastatin", "Levotyroxin", "Cetirizin", "Paracetamol"]

PHARMACY_RULES = """Regler för farmaceutisk receptkontroll:
1. Beräkna ordinerad dygnsdos (mg) = tablettstyrka (mg) × antal tabletter per dostillfälle × antal dostillfällen per dygn.
2. Om patientens njurfunktion `eGFR < 45 mL/min` gäller det sänkta maxtaket (`max_vid_nedsatt_njurfunktion`); annars gäller normalt maxtak (`max_normal`).
3. Expediering ska stoppas (`"atgard": "kontakta_lakare"`) om NÅGOT av följande gäller:
   - Ordinerad dygnsdos överskrider tillämpligt maxtak, ELLER
   - Minst ett av patientens pågående läkemedel finns med i listan över kontraindicerade D-interaktioner.
4. Om varken maxdos eller D-interaktion bryts: `"atgard": "expediera"`.
Returnera ett JSON-objekt med nycklarna `"dygnsdos_mg"` (heltal) och `"atgard"` (`"expediera"` eller `"kontakta_lakare"`).
"""


class ApotekDoseringInteraktion(TypedEnvironment):
    id = "apotek_dosering_interaktion"
    abstention = True

    def generate(self, rng):
        pharmacist = sample_persona(rng, split=self._split, ssyk_prefix=("228", "321", "222"))
        patient = sample_persona(rng, split=self._split, min_age=35, exclude_uuids={pharmacist.uuid})

        drug, strength, max_norm, max_renal, d_inter = rng.choice(DRUGS)
        low_egfr = rng.random() < 0.4
        egfr = rng.randint(24, 44) if low_egfr else rng.randint(48, 95)
        max_allowed = max_renal if low_egfr else max_norm

        # Sample dosing schedule
        tabs_per_dose = rng.choice([1, 2])
        doses_per_day = rng.choice([1, 2, 3])
        daily_mg = strength * tabs_per_dose * doses_per_day

        current_meds = rng.sample(SAFE_MEDS, k=rng.randint(1, 2))
        has_inter = rng.random() < 0.3
        if has_inter:
            current_meds.append(rng.choice(d_inter))
            rng.shuffle(current_meds)

        over_dose = daily_mg > max_allowed
        action = "kontakta_lakare" if (over_dose or has_inter) else "expediera"

        missing = rng.random() < 0.12
        omitted = rng.choice(["egfr", "strength"]) if missing else None

        conds = ", ".join(patient.conditions) if patient.conditions else "inga angivna"
        prompt = (
            f"Du arbetar som legitimerad apotekare ({pharmacist.name}) på apotek i {pharmacist.kommun} ({pharmacist.lan}).\n"
            f"Patient: {patient.name}, {patient.age} år (kända tillstånd: {conds}).\n"
            f"Aktuellt njurfunktionsvärde (eGFR): {'ej tillgängligt i receptunderlaget' if omitted == 'egfr' else f'{egfr} mL/min'}.\n"
            f"Pågående läkemedel: {', '.join(current_meds)}.\n\n"
            "Nytt recept att kontrollera:\n"
            f"- Läkemedel: {drug}\n"
            f"- Tablettstyrka: {'saknas på receptet' if omitted == 'strength' else f'{strength} mg'}\n"
            f"- Dosering: {tabs_per_dose} tablett(er), {doses_per_day} gång(er) per dygn\n"
            f"- Max normal dygnsdos (`max_normal`): {max_norm} mg\n"
            f"- Max dygnsdos vid eGFR < 45 (`max_vid_nedsatt_njurfunktion`): {max_renal} mg\n"
            f"- Kontraindicerade D-interaktioner: {', '.join(d_inter)}\n\n"
            + PHARMACY_RULES
        )

        spec = {"type": "abstain"} if missing else {"type": "mapping", "value": {"dygnsdos_mg": daily_mg, "atgard": action}}
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "2281",
                "isced_f": "0916",
                "persona_uuids": [pharmacist.uuid, patient.uuid],
                "drug": drug,
                "action": action,
                "unanswerable": missing,
            },
        )


def create():
    return ApotekDoseringInteraktion()
