"""Skiftplanering och bemanningsbehov i tillverkning (SSYK 3122, ISCED-F 0721).

Grounded in `task_catalogue` blueprint `3122-04` (Arbetsledare inom tillverkning, 95 SCB
personas: "Ansvara för personalplanering och schemaläggning inklusive hantering av frånvaro")
+ `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

PROD_SHIFT_RULES = """Regler för skiftplanering (tillverkningsindustri):
1. Total produktionstid som krävs i sekunder = `orderantal × cykeltid_sek`.
2. Effektiv arbetstid per operatör under ett skift = `skiftlangd_min × 60` sekunder.
3. `behov_operatorer` = minsta heltal operatörer som krävs för att hinna ordern på ett skift (`ceil((orderantal × cykeltid_sek) / (skiftlangd_min × 60))`).
4. `saknade_operatorer` = `max(0, behov_operatorer - narvarande_operatorer)`.
Returnera ett JSON-objekt med nycklarna `"behov_operatorer"` (heltal) och `"saknade_operatorer"` (heltal).
"""


class ArbetsledareSkiftbyteTakt(TypedEnvironment):
    id = "arbetsledare_skiftbyte_takt"
    abstention = True

    def generate(self, rng):
        lead = sample_persona(rng, split=self._split, ssyk_prefix=("312", "722", "821"))
        shift_min = rng.choice([420, 450, 480])
        order_qty = rng.randint(600, 3200)
        cycle_sec = rng.choice([25, 35, 45, 60, 75, 90])
        present = rng.randint(2, 8)

        need = math.ceil((order_qty * cycle_sec) / (shift_min * 60))
        short = max(0, need - present)

        missing = rng.random() < 0.12
        omitted = rng.choice(["cycle", "present"]) if missing else None

        prompt = (
            f"Du arbetar som arbetsledare inom tillverkning ({lead.name}) i {lead.kommun} ({lead.lan}) "
            "och planerar bemanningen inför eftermiddagsskiftet.\n\n"
            f"- Skiftets effektiva arbetstid per operatör: {shift_min} minuter\n"
            f"- Dagens produktionsorder: {order_qty} st enheter\n"
            f"- Cykeltid per enhet: {'saknas i produktionskort' if omitted == 'cycle' else f'{cycle_sec} sekunder'}\n"
            f"- Närvarande ordinarie operatörer på skiftet: {'frånvarolista saknas' if omitted == 'present' else f'{present} st'}\n\n"
            + PROD_SHIFT_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"behov_operatorer": need, "saknade_operatorer": short}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3122", "isced_f": "0721", "task_catalogue_id": "3122-04",
             "persona_uuids": [lead.uuid], "unanswerable": missing},
        )


def create():
    return ArbetsledareSkiftbyteTakt()
