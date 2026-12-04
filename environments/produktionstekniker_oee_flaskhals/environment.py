"""OEE-analys och flaskhalsidentifiering i produktion (SSYK 3111, ISCED-F 0715).

Grounded in `task_catalogue` blueprint `3111-01` (Ingenjörer och tekniker inom
industri, logistik och produktionsplanering: "Beräkna och följa upp OEE
(Overall Equipment Effectiveness) samt identifiera största förlustfaktor") +
`naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

OEE_RULES = """Beräkningsregler för OEE (Anläggningseffektivitet):
1. `tillganglighet = drifttid_min / planerad_tid_min` (decimal, ej avrundad förrän i slutsteget).
2. `prestanda = (ideal_cykeltid_min × totalt_producerade) / drifttid_min`.
3. `kvalitet = godkanda_enheter / totalt_producerade`.
4. `oee_pct = round(tillganglighet × prestanda × kvalitet × 100, 1)`.
5. `storsta_forlust` (sträng): namnet på den av de tre faktorerna (`"tillganglighet"`, `"prestanda"`, `"kvalitet"`) som har **lägst** värde. (Vid exakt lika väljs i ordningen `"tillganglighet"` före `"prestanda"` före `"kvalitet"`.)
Returnera ett JSON-objekt med nycklarna `"oee_pct"` (tal) och `"storsta_forlust"` (sträng).
"""


class ProduktionsteknikerOeeFlaskhals(TypedEnvironment):
    id = "produktionstekniker_oee_flaskhals"
    abstention = True

    def generate(self, rng):
        eng = sample_persona(rng, split=self._split, ssyk_prefix=("311", "214", "312"))
        line = f"Lina {rng.randint(1, 9)}"
        planned = rng.choice([420, 450, 480])
        downtime = rng.randint(15, 110)
        run_time = planned - downtime
        ideal_cycle = rng.choice([0.5, 0.8, 1.0, 1.2])
        max_units = int(run_time / ideal_cycle)
        perf_ratio = rng.choice([0.76, 0.82, 0.88, 0.93, 0.97])
        produced = max(20, int(round(max_units * perf_ratio)))
        qual_ratio = rng.choice([0.85, 0.91, 0.95, 0.98])
        good = max(1, int(round(produced * qual_ratio)))

        a = run_time / planned
        p = (ideal_cycle * produced) / run_time
        q = good / produced
        oee_pct = round(a * p * q * 100.0, 1)
        factors = [("tillganglighet", a), ("prestanda", p), ("kvalitet", q)]
        worst = min(factors, key=lambda x: x[1])[0]

        missing = rng.random() < 0.12
        omitted = rng.choice(["downtime", "good"]) if missing else None

        prompt = (
            f"Du arbetar som produktionstekniker ({eng.name}) i {eng.kommun} ({eng.lan}) "
            f"och sammanställer skiftets OEE-rapport för {line}.\n\n"
            f"- Planerad produktionstid: {planned} minuter\n"
            f"- Faktisk drifttid (efter stopp): {'stopptid ej loggad' if omitted == 'downtime' else f'{run_time} minuter'}\n"
            f"- Ideal cykeltid per enhet: {ideal_cycle} minuter\n"
            f"- Totalt antal producerade enheter: {produced} st\n"
            f"- Antal godkända enheter (utan kassation): {'kassationslogg saknas' if omitted == 'good' else f'{good} st'}\n\n"
            + OEE_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"oee_pct": oee_pct, "storsta_forlust": worst}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3111", "isced_f": "0715", "task_catalogue_id": "3111-01",
             "persona_uuids": [eng.uuid], "unanswerable": missing},
        )


def create():
    return ProduktionsteknikerOeeFlaskhals()
