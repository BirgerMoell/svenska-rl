"""Vinterfoderbudget för svensk mjölkgård (SSYK 6121, ISCED-F 0811).

Grounded in `task_catalogue` blueprint `6121-11` (Uppfödare och skötare av lantbrukets
husdjur, 94 SCB personas: "Upprättar och följer upp budgetar samt ekonomisk planering
för djuruppfödningen") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

FARM_RULES = """Regler för foderkalkyl (mjölkproduktion):
1. `total_ensilage_kg` = `antal_kor × ensilage_kg_per_ko_och_dag × antal_dagar`.
2. `total_kraftfoder_kg` = `antal_kor × kraftfoder_kg_per_ko_och_dag × antal_dagar`.
3. `foderkostnad` = `(total_ensilage_kg × pris_ensilage_per_kg) + (total_kraftfoder_kg × pris_kraftfoder_per_kg)` (exkl. moms).
Returnera ett JSON-objekt med nycklarna `"total_ensilage_kg"` (heltal), `"total_kraftfoder_kg"` (heltal) och `"foderkostnad"` (kronor).
"""


class LantbrukFoderBudget(TypedEnvironment):
    id = "lantbruk_foder_budget"
    abstention = True

    def generate(self, rng):
        farmer = sample_persona(rng, split=self._split, ssyk_prefix=("612", "611", "621"))
        cows = rng.randint(40, 140)
        days = rng.choice([30, 60, 90, 120, 180])
        silage_kg = rng.choice([28, 32, 35, 40])
        conc_kg = rng.choice([6, 8, 10, 12])
        p_silage = rng.choice([120, 145, 165, 190])   # öre/kg (1.20 - 1.90 kr)
        p_conc = rng.choice([360, 395, 420, 460])     # öre/kg (3.60 - 4.60 kr)

        tot_s = cows * silage_kg * days
        tot_c = cows * conc_kg * days
        cost = tot_s * p_silage + tot_c * p_conc

        missing = rng.random() < 0.12
        omitted = rng.choice(["cows", "p_conc"]) if missing else None

        prompt = (
            f"Du driver/sköter en mjölkgård ({farmer.name}) i {farmer.kommun} ({farmer.lan}) och gör en "
            f"foderbudget för **{days} stalldagar**.\n\n"
            f"- Antal mjölkkor: {'djurantal saknas' if omitted == 'cows' else f'{cows} st'}\n"
            f"- Ensilage per ko och dag: {silage_kg} kg à {fmt.money(p_silage)}/kg\n"
            f"- Kraftfoder per ko och dag: {conc_kg} kg à {'leverantörspris saknas' if omitted == 'p_conc' else fmt.money(p_conc) + '/kg'}\n\n"
            + FARM_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_ensilage_kg": tot_s, "total_kraftfoder_kg": tot_c, "foderkostnad": {"money": cost}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "6121", "isced_f": "0811", "task_catalogue_id": "6121-11",
             "persona_uuids": [farmer.uuid], "unanswerable": missing},
        )


def create():
    return LantbrukFoderBudget()
