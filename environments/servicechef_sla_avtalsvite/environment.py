"""SLA-tillgänglighet och avtalsvite för drift- och serviceavtal (SSYK 1292, ISCED-F 0413).

Grounded in `task_catalogue` blueprint `1292-01` (Drift- och servicechefer, 88 SCB
personas: "Följa upp servicenivåavtal (SLA), driftstörningar och avtalsviten mot
leverantörer") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

SERVICES = [
    "fastighetsautomation och passagesystem",
    "drift av kommunens växel och telefoni",
    "jour- och felavhjälpning för kyla och ventilation",
    "hantering av centrala boknings- och ärendesystem",
    "leverans av sjukhusets interna logistikservice",
]

SLA_RULES = """Avtalsregler för SLA-uppföljning och vite:
1. Oplanerad avbrottstid i minuter: `oplanerad_min = max(0, total_avbrott_min - planerat_underhall_min)`.
2. Månadens totala tid i minuter: `total_min = manadens_timmar × 60`.
3. `tillganglighet_pct = round(100 × (total_min - oplanerad_min) / total_min, 2)`.
4. `avvikelse_pct = round(max(0.0, avtalad_sla_pct - tillganglighet_pct), 2)`.
5. Vitesnivå (`vite_pct`) av månadsavgiften:
   - `0 %` om `tillganglighet_pct >= avtalad_sla_pct`
   - `5 %` om `0 < avvikelse_pct <= 0.5`
   - `10 %` om `0.5 < avvikelse_pct <= 1.5`
   - `20 %` om `avvikelse_pct > 1.5`
6. `vite_kr = round(manadsavgift_kr × vite_pct / 100)` (avrundat till heltal).
Returnera ett JSON-objekt med nycklarna `"tillganglighet_pct"` (tal) och `"vite_kr"` (heltal).
"""


class ServicechefSlaAvtalsvite(TypedEnvironment):
    id = "servicechef_sla_avtalsvite"
    abstention = True

    def generate(self, rng):
        mgr = sample_persona(rng, split=self._split, ssyk_prefix=("129", "121", "133"))
        service = rng.choice(SERVICES)
        month_hours = rng.choice([720, 744])
        total_min = month_hours * 60
        planned_min = rng.choice([0, 30, 60, 90, 120])
        unplanned_target = rng.choice([0, 45, 110, 195, 310, 480, 650, 920, 1250])
        total_outage = planned_min + unplanned_target
        sla_target = rng.choice([99.0, 99.5, 99.8])
        fee_kr = rng.randrange(40000, 185000, 5000)

        unplanned = max(0, total_outage - planned_min)
        avail = round(100.0 * (total_min - unplanned) / total_min, 2)
        gap = round(max(0.0, sla_target - avail), 2)
        if avail >= sla_target:
            vite_pct = 0
        elif gap <= 0.5:
            vite_pct = 5
        elif gap <= 1.5:
            vite_pct = 10
        else:
            vite_pct = 20
        vite_kr = round(fee_kr * vite_pct / 100)

        missing = rng.random() < 0.12
        omitted = rng.choice(["planned", "fee"]) if missing else None

        prompt = (
            f"Du arbetar som drift- och servicechef ({mgr.name}) i {mgr.kommun} ({mgr.lan}) "
            f"och gör månadens SLA-avstämning för avtalet om {service}.\n\n"
            f"- Månadens längd: {month_hours} timmar\n"
            f"- Total registrerad avbrottstid under månaden: {total_outage} minuter\n"
            f"- Varav godkänt planerat underhåll: {'saknas i ändringsloggen' if omitted == 'planned' else f'{planned_min} minuter'}\n"
            f"- Avtalad SLA-nivå: {sla_target} %\n"
            f"- Fast månadsavgift: {'avtalsbilaga saknas' if omitted == 'fee' else f'{fee_kr} kr'}\n\n"
            + SLA_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"tillganglighet_pct": avail, "vite_kr": vite_kr}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "1292", "isced_f": "0413", "task_catalogue_id": "1292-01",
             "persona_uuids": [mgr.uuid], "unanswerable": missing},
        )


def create():
    return ServicechefSlaAvtalsvite()
