"""Statligt tandvårdsstöd och högkostnadsskydd (SSYK 2261, ISCED-F 0911).

Grounded in `naiss-se/swedish-personas-v3` (real Swedish ages for ATB tiering).
Computes Swedish *statligt tandvårdsstöd* (Försäkringskassan):
- ATB (Allmänt tandvårdsbidrag): 600 kr/år for age 24–29 or >=65; 300 kr/år for age 30–64.
- High-cost protection on reference price (*referenspris*):
  * 0 – 3 000 kr: patient pays 100% (state pays 0%)
  * 3 001 – 15 000 kr: patient pays 50% (state pays 50%)
  * > 15 000 kr: patient pays 15% (state pays 85%)
- Patient pays any clinic markup above reference price + own share minus available ATB.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

TAND_RULES = """Regler för statligt tandvårdsstöd (Försäkringskassan):
1. **Högkostnadsskydd** beräknas på **referenspriset** för årets samlade åtgärder (tidigare referenspris under perioden + dagens åtgärds referenspris):
   - Del mellan `0` och `3 000,00 kr`: staten ersätter **0 %**
   - Del mellan `3 000,00` och `15 000,00 kr`: staten ersätter **50 %**
   - Del över `15 000,00 kr`: staten ersätter **85 %**
   Statlig ersättning för dagens åtgärd = `total_ersattning_efter_idag - total_ersattning_fore_idag`.
2. **Allmänt tandvårdsbidrag (ATB)** (om tillgängligt `atb_tillgangligt == "ja"`): **600,00 kr** för ålder 24–29 år samt 65+ år; **300,00 kr** för ålder 30–64 år. (Om `atb_tillgangligt == "nej"` är ATB `0,00 kr`.)
3. Patientens belopp att betala idag (`patient_betalar`) = `max(0, kliniks_pris - statlig_ersattning_idag - atb)`.
Returnera ett JSON-objekt med nycklarna `"statlig_ersattning"` och `"patient_betalar"` (belopp i kronor).
"""


def _state_reimb(cum_ref: int) -> int:
    # cum_ref in öre; thresholds 300000 (3000 kr) and 1500000 (15000 kr)
    tier2 = max(0, min(cum_ref, 1500000) - 300000)
    tier3 = max(0, cum_ref - 1500000)
    return round_half_up(tier2 * 50, 100) + round_half_up(tier3 * 85, 100)


class TandvardHogkostnadsskydd(TypedEnvironment):
    id = "tandvard_hogkostnadsskydd"
    abstention = True

    def generate(self, rng):
        dentist = sample_persona(rng, split=self._split, ssyk_prefix=("226", "325", "222"))
        patient = sample_persona(rng, split=self._split, min_age=24, exclude_uuids={dentist.uuid})

        prev_ref = rng.choice([0, 0, 180000, 420000, 950000, 1400000])
        today_ref = rng.choice([240000, 480000, 720000, 1150000, 1850000])
        markup = rng.choice([0, 0, 25000, 65000, 120000])
        clinic_price = today_ref + markup

        reimb = _state_reimb(prev_ref + today_ref) - _state_reimb(prev_ref)
        has_atb = rng.random() < 0.7
        if has_atb:
            atb = 60000 if (patient.age <= 29 or patient.age >= 65) else 30000
        else:
            atb = 0
        patient_pays = max(0, clinic_price - reimb - atb)

        missing = rng.random() < 0.12
        omitted = rng.choice(["prev_ref", "clinic_price"]) if missing else None

        prompt = (
            f"Du arbetar som tandläkare ({dentist.name}) i {dentist.kommun} ({dentist.lan}).\n"
            f"Patient: {patient.name}, **{patient.age} år**.\n\n"
            "Kostnadsunderlag för dagens tandvårdsbesök:\n"
            f"- Tidigare ackumulerat referenspris under innevarande ersättningsperiod: "
            f"{'uppgift saknas från Försäkringskassan' if omitted == 'prev_ref' else fmt.money(prev_ref)}\n"
            f"- Dagens åtgärds referenspris: {fmt.money(today_ref)}\n"
            f"- Klinikens pris för dagens åtgärd: "
            f"{'pris ej angivet' if omitted == 'clinic_price' else fmt.money(clinic_price)}\n"
            f"- Allmänt tandvårdsbidrag tillgängligt (`atb_tillgangligt`): `{'ja' if has_atb else 'nej'}`\n\n"
            + TAND_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"statlig_ersattning": {"money": reimb}, "patient_betalar": {"money": patient_pays}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2261", "isced_f": "0911", "persona_uuids": [dentist.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return TandvardHogkostnadsskydd()
