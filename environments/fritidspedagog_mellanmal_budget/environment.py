"""Mellanmåls- och veckobudget på fritidshem (SSYK 2342, ISCED-F 0113).

Grounded in `task_catalogue` blueprint `2342-02` (Fritidspedagoger / Lärare i fritidshem,
224 SCB personas: "Planera och budgetera mellanmål, material och aktiviteter med hänsyn
till specialkost och barngruppens storlek") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

DEPARTMENTS = ["Solrosen", "Ekorren", "Stjärnan", "Björken", "Kometen", "Vågen"]

SNACK_RULES = """Budgetregler för fritidshemmet:
1. `ordinarie_barn = antal_barn - specialkost_barn`.
2. `totalkostnad_kr = antal_dagar × (ordinarie_barn × kostnad_ordinarie_kr + specialkost_barn × kostnad_specialkost_kr)`.
3. `kvar_av_budget_kr = veckobudget_kr - totalkostnad_kr` (kan vara negativt vid överskridning).
4. `inom_budget` = `true` om `kvar_av_budget_kr >= 0`, annars `false`.
Returnera ett JSON-objekt med nycklarna `"totalkostnad_kr"` (heltal), `"kvar_av_budget_kr"` (heltal) och `"inom_budget"` (bool).
"""


class FritidspedagogMellanmalBudget(TypedEnvironment):
    id = "fritidspedagog_mellanmal_budget"
    abstention = True

    def generate(self, rng):
        teacher = sample_persona(rng, split=self._split, ssyk_prefix=("234", "233", "531"))
        dept = rng.choice(DEPARTMENTS)
        week = rng.randint(2, 50)
        total_kids = rng.randint(24, 72)
        special_kids = rng.randint(2, min(14, total_kids - 10))
        days = rng.choice([3, 4, 5])
        cost_std = rng.randint(14, 22)
        cost_spec = cost_std + rng.randint(5, 12)
        total_cost = days * ((total_kids - special_kids) * cost_std + special_kids * cost_spec)
        budget = total_cost + rng.randint(-900, 1400)
        budget = max(500, round(budget / 50) * 50)
        remaining = budget - total_cost
        within = remaining >= 0

        missing = rng.random() < 0.12
        omitted = rng.choice(["special", "budget"]) if missing else None

        prompt = (
            f"Du arbetar som lärare i fritidshem ({teacher.name}) på avdelningen {dept} i {teacher.kommun} ({teacher.lan}) "
            f"och beräknar mellanmålsbudgeten för vecka {week}.\n\n"
            f"- Totalt antal inskrivna barn på avdelningen: {total_kids} barn\n"
            f"- Varav barn med behov av specialkost: {'ej inrapporterat från köket' if omitted == 'special' else f'{special_kids} barn'}\n"
            f"- Antal öppna fritidsdagar under veckan: {days} dagar\n"
            f"- Kostnad per dag och barn (ordinarie kost): {cost_std} kr\n"
            f"- Kostnad per dag och barn (specialkost): {cost_spec} kr\n"
            f"- Tilldelad veckobudget för mellanmål: {'saknas i ekonomisystemet' if omitted == 'budget' else f'{budget} kr'}\n\n"
            + SNACK_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "totalkostnad_kr": total_cost,
                    "kvar_av_budget_kr": remaining,
                    "inom_budget": within,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2342", "isced_f": "0113", "task_catalogue_id": "2342-02",
             "persona_uuids": [teacher.uuid], "unanswerable": missing},
        )


def create():
    return FritidspedagogMellanmalBudget()
