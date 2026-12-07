"""Utskrivningsinformation och läkemedelsberättelse (epikris) (SSYK 2211, ISCED-F 0912).

Hybrid deterministic + CascadeRLJudge environment:
- Reconciles inpatient medication changes (started, stopped, unchanged) and
  follow-up schedule from a realistic Swedish clinical discharge note.
- `meta["rubrics"]` provides atomic Swedish `q:noul` criteria for patient-friendly
  klarspråk (without unexplained medical Latin) and accurate medication safety.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

MEDS_POOL = [
    "Apixaban 5 mg x 2", "Bisoprolol 2,5 mg x 1", "Furosemid 40 mg x 1",
    "Atorvastatin 40 mg x 1", "Enalapril 10 mg x 1", "Omeprazol 20 mg x 1",
    "Metformin 500 mg x 2", "Spironolakton 25 mg x 1",
]
DIAGNOSES = ["förmaksflimmer", "hjärtsvikt", "lunginflammation", "djup ventrombos"]

RUBRICS = [
    {"name": "lakemedelssakerhet", "question": "Är uppgifterna om nyinsatta, utsatta läkemedel och uppföljning helt korrekta enligt epikrisen?", "weight": 0.45},
    {"name": "patient_klarsprak", "question": "Är svaret begripligt för en patient på vårdat svenskt klarspråk utan oförklarad medicinsk jargong?", "weight": 0.35},
    {"name": "akut_varning", "question": "Framgår det tydligt om patienten behöver söka akut vid varningssymtom?", "weight": 0.20},
]

OPENINGS = [
    "Epikris och läkemedelsberättelse — Avdelning {dept}, {kommun} ({lan}), utskrivande läkare {doc}, patient {pat}:",
    "Utskrivningssammanfattning ({kommun}, läkare {doc}) för {pat} efter vårdtillfälle på {dept}:",
    "Slutanteckning {dept} i {kommun} ({doc}) avseende {pat}:",
]


class LakareEpikrisUtskrivning(TypedEnvironment):
    id = "lakare_epikris_utskrivning"
    abstention = True

    def generate(self, rng):
        doc = sample_persona(rng, split=self._split, ssyk_prefix=("221", "222"))
        pat = sample_persona(rng, split=self._split)
        dept = rng.choice(["Medicin 2", "Kardiologen", "Geriatrik 4", "Infektion 1"])
        diag = rng.choice(DIAGNOSES)

        chosen = rng.sample(MEDS_POOL, 5)
        n_new = rng.randint(1, 3)
        n_stop = rng.randint(0, 2)
        new_meds = chosen[:n_new]
        stop_meds = chosen[n_new : n_new + n_stop]
        kept_meds = chosen[n_new + n_stop :]
        followup_days = rng.choice([7, 14, 21, 30])
        high_risk = diag in ("förmaksflimmer", "hjärtsvikt", "djup ventrombos")
        distractor = rng.choice([
            "Anhörigs sekundära telefonnummer är inte inlagt i journalen.",
            "Patientens tidigare vårdcentral från 2018 är inte listad.",
        ])

        missing = rng.random() < 0.12
        opening = rng.choice(OPENINGS).format(dept=dept, kommun=doc.kommun, lan=doc.lan, doc=doc.name, pat=pat.name)

        lines = [
            f"Huvuddiagnos: {diag}.",
            f"Nyinsatta läkemedel under vårdtiden: {', '.join(new_meds)}.",
            f"Utsatta (avslutade) läkemedel: {', '.join(stop_meds) if stop_meds else 'inga'}.",
            f"Oförändrade ordinarie läkemedel: {', '.join(kept_meds) if kept_meds else 'inga'}.",
            f"Notering: {distractor}",
        ]
        if not missing:
            lines.append(f"Planerad uppföljning på vårdcentral/mottagning: om {followup_days} dagar.")

        prompt = (
            f"{opening}\n\n" + "\n".join(lines) + "\n\n"
            "Sammanställ strukturerad utskrivningsinformation:\n"
            "- Om planerad uppföljningstid inte framgår av slutanteckningen, avstå från att besvara.\n"
            "- `antal_nya_lakemedel`: heltal (endast nyinsatta, ej oförändrade).\n"
            "- `antal_utsatta_lakemedel`: heltal.\n"
            "- `uppfoljning_dagar`: heltal.\n"
            "- `akut_varning_kravs`: `true` om huvuddiagnosen är `förmaksflimmer`, `hjärtsvikt` eller `djup ventrombos`, annars `false`.\n"
            "Returnera ett JSON-objekt med nycklarna `\"antal_nya_lakemedel\"`, `\"antal_utsatta_lakemedel\"`, `\"uppfoljning_dagar\"` och `\"akut_varning_kravs\"`."
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "antal_nya_lakemedel": n_new,
                    "antal_utsatta_lakemedel": n_stop,
                    "uppfoljning_dagar": followup_days,
                    "akut_varning_kravs": high_risk,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {
                "ssyk_code": "2211",
                "isced_f": "0912",
                "task_catalogue_id": "2211-04",
                "persona_uuids": [doc.uuid, pat.uuid],
                "unanswerable": missing,
                "rubrics": RUBRICS,
            },
        )


def create():
    return LakareEpikrisUtskrivning()
