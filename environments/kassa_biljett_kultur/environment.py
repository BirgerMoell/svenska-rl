"""Biljettkassa för svenskt kulturevenemang med 6 % kulturmoms (SSYK 5230, ISCED-F 1013).

Grounded in `task_catalogue` blueprint `5230-03` (Kassapersonal m.fl., 158 SCB personas:
"Sälja och boka biljetter till kulturevenemang för besökare") + `naiss-se/swedish-personas-v3`.
Computes total ticket order price with adult/student/senior/child tiers, 10% group discount
when total tickets >= 10, and extracted 6% Swedish culture VAT.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

TICKET_RULES = """Regler för biljettkassa (svenskt kulturhus / teater):
1. Alla biljettpriser är angivna **inklusive 6 % kulturmoms**.
2. Om totala antalet biljetter i bokningen är **minst 10 st** ges **10 % grupprabatt** på hela biljettsumman (avrundat till hela ören, 0,5 öre uppåt).
3. `moms_6` = `att_betala × 6 / 106` (avrundat till hela ören, 0,5 öre uppåt).
Returnera ett JSON-objekt med nycklarna `"att_betala"` och `"moms_6"` (belopp i kronor).
"""


class KassaBiljettKultur(TypedEnvironment):
    id = "kassa_biljett_kultur"
    abstention = True

    def generate(self, rng):
        cashier = sample_persona(rng, split=self._split, ssyk_prefix=("523", "522", "422"))
        buyer = sample_persona(rng, split=self._split, exclude_uuids={cashier.uuid})

        p_adult = rng.choice([28000, 32000, 36000, 42000])
        p_stud = rng.choice([18000, 21000, 24000])
        p_sen = rng.choice([22000, 25000, 28000])
        p_child = rng.choice([10000, 12000, 15000])

        q_a = rng.randint(1, 8)
        q_st = rng.randint(0, 5)
        q_se = rng.randint(0, 5)
        q_ch = rng.randint(0, 4)

        tot_qty = q_a + q_st + q_se + q_ch
        gross = q_a * p_adult + q_st * p_stud + q_se * p_sen + q_ch * p_child
        disc = round_half_up(gross * 10, 100) if tot_qty >= 10 else 0
        to_pay = gross - disc
        vat6 = round_half_up(to_pay * 6, 106)

        missing = rng.random() < 0.12
        omitted = rng.choice(["adult", "senior"]) if missing else None

        event = rng.choice(["Symfonikonsert", "Teaterföreställning", "Utställning på konstmuseet", "Dansgästspel"])
        prompt = (
            f"Du arbetar i biljettkassan ({cashier.name}) i {cashier.kommun} ({cashier.lan}) och bokar "
            f"biljetter till **{event}** åt {buyer.name}.\n\n"
            f"- Ordinarie vuxen: {q_a} st à {'pris saknas' if omitted == 'adult' else fmt.money(p_adult)}\n"
            f"- Student: {q_st} st à {fmt.money(p_stud)}\n"
            f"- Pensionär: {q_se} st à {'pris saknas' if omitted == 'senior' else fmt.money(p_sen)}\n"
            f"- Barn (under 16 år): {q_ch} st à {fmt.money(p_child)}\n\n"
            + TICKET_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"att_betala": {"money": to_pay}, "moms_6": {"money": vat6}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5230", "isced_f": "1013", "task_catalogue_id": "5230-03",
             "persona_uuids": [cashier.uuid, buyer.uuid], "unanswerable": missing},
        )


def create():
    return KassaBiljettKultur()
