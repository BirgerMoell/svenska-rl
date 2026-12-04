"""Faktura med svenskt RUT-avdrag i trädgårdsanläggning (SSYK 6113, ISCED-F 0811).

Grounded in `task_catalogue` blueprint `6113-09` (Trädgårdsanläggare m.fl., 190 SCB personas:
"Administrerar tidrapportering, materialbeställningar och kundfakturering") + `naiss-se/swedish-personas-v3`.
Applies Swedish **RUT-avdrag** (50% on RUT-eligible garden maintenance labor incl. 25% VAT,
0% on non-eligible construction/paving or plants/materials, capped at customer's remaining
annual RUT allowance).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

RUT_RULES = """Regler för faktura med RUT-avdrag (Skatteverket – trädgård):
1. Alla belopp i underlaget är angivna **inklusive 25 % moms**.
2. **RUT-avdrag (50 %)** gäller ENDAST arbetskostnad märkt `rut_berattigad: ja` (t.ex. gräsklippning, häckklippning, ogräsrensning). Nyanläggning, plattläggning och växter/material ger **0 %** RUT-avdrag.
3. Beräkna `rut_avdrag = min(kvarvarande_rut_utrymme, 50 % av RUT-berättigat arbete)` (avrundat till hela ören, 0,5 öre uppåt).
4. `att_betala` = totalbelopp inkl. moms (alla rader) minus `rut_avdrag`.
Returnera ett JSON-objekt med nycklarna `"rut_avdrag"` och `"att_betala"` (belopp i kronor).
"""

TASKS_POOL = [
    ("Häckklippning och beskärning (arbete)", True),
    ("Gräsklippning och ogräsrensning (arbete)", True),
    ("Plattläggning ny uteplats (ej RUT)", False),
    ("Planteringsjord, buskar och marksten (material)", False),
    ("Bortforsling av trädgårdsavfall (maskin/transport, ej RUT)", False),
]


class TradgardRutAvdrag(TypedEnvironment):
    id = "tradgard_rut_avdrag"
    abstention = True

    def generate(self, rng):
        gardener = sample_persona(rng, split=self._split, ssyk_prefix=("611", "621", "711"))
        customer = sample_persona(rng, split=self._split, min_age=25, exclude_uuids={gardener.uuid})

        chosen = rng.sample(TASKS_POOL, k=rng.randint(3, 4))
        rut_base = 0
        total_inc = 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        for i, (desc, is_rut) in enumerate(chosen):
            amt = rng.randint(15, 95) * 10000
            total_inc += amt
            if is_rut:
                rut_base += amt
            a_str = "belopp saknas" if i == omitted else fmt.money(amt)
            rows.append(f"| {desc} | {a_str} | `{'ja' if is_rut else 'nej'}` |")

        raw_rut = round_half_up(rut_base * 50, 100)
        rut_cap = rng.choice([250000, 400000, 7500000]) if rng.random() < 0.35 else 7500000
        rut = min(raw_rut, rut_cap)
        to_pay = total_inc - rut

        prompt = (
            f"Du arbetar som trädgårdsanläggare ({gardener.name}) i {gardener.kommun} ({gardener.lan}) "
            f"och fakturerar kunden {customer.name}.\n"
            f"- Kundens kvarvarande RUT-utrymme i år: {fmt.money(rut_cap)}.\n\n"
            "| Post | Belopp inkl. moms | RUT-berättigad |\n|---|---:|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + RUT_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"rut_avdrag": {"money": rut}, "att_betala": {"money": to_pay}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "6113", "isced_f": "0811", "task_catalogue_id": "6113-09",
             "persona_uuids": [gardener.uuid, customer.uuid], "unanswerable": missing},
        )


def create():
    return TradgardRutAvdrag()
