"""Frånvaroutredning enligt Skollagen 7 kap. 19 a § (SSYK 2351, ISCED-F 0111).

Grounded in `task_catalogue` blueprint `2351-08` (Speciallärare och specialpedagoger m.fl.,
125 SCB personas: "Administrera dokumentation kring specialpedagogiska insatser i enlighet
med gällande lagstiftning") + `naiss-se/swedish-personas-v3`.
Computes total absence % and unexcused absence % (rounded half-up to integer) across
scheduled school hours, and determines whether mandatory principal absence investigation
(`utredning_kravs`) is triggered (`total_procent >= 15` or `ogiltig_procent >= 5`).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

SKOLLAG_RULES = """Regler för skolans frånvarouppföljning (Skollagen 7 kap. 19 a § & kommunens rutin):
1. `total_franvaro_procent` = `((giltig_franvaro_tim + ogiltig_franvaro_tim) / schemalagda_timmar) × 100`, avrundat till närmaste heltal (0,5 uppåt).
2. `ogiltig_franvaro_procent` = `(ogiltig_franvaro_tim / schemalagda_timmar) × 100`, avrundat till närmaste heltal (0,5 uppåt).
3. `utredning_kravs`: `"ja"` om avrundad `total_franvaro_procent >= 15` ELLER avrundad `ogiltig_franvaro_procent >= 5`; annars `"nej"`.
Returnera ett JSON-objekt med nycklarna `"total_franvaro_procent"` (heltal), `"ogiltig_franvaro_procent"` (heltal) och `"utredning_kravs"` (`"ja"` eller `"nej"`).
"""


class SpecialpedagogSkolpliktFranvaro(TypedEnvironment):
    id = "specialpedagog_skolplikt_franvaro"
    abstention = True

    def generate(self, rng):
        spec_ed = sample_persona(rng, split=self._split, ssyk_prefix=("235", "234"))
        student = sample_persona(rng, split=self._split, exclude_uuids={spec_ed.uuid})

        sched = rng.choice([100, 120, 150, 160, 180, 200])
        valid_abs = rng.randint(0, int(sched * 0.22))
        unexcused = rng.randint(0, int(sched * 0.09))

        tot_pct = round_half_up((valid_abs + unexcused) * 100, sched)
        unex_pct = round_half_up(unexcused * 100, sched)
        investigate = "ja" if (tot_pct >= 15 or unex_pct >= 5) else "nej"

        missing = rng.random() < 0.12
        omitted = rng.choice(["sched", "unexcused"]) if missing else None

        prompt = (
            f"Du arbetar som specialpedagog ({spec_ed.name}) i {spec_ed.kommun} ({spec_ed.lan}) och följer upp "
            f"elevens ({student.first_name}) frånvaro under terminen.\n\n"
            f"- Schemalagd undervisningstid under perioden: {'saknas i schemat' if omitted == 'sched' else f'{sched} timmar'}\n"
            f"- Anmäld/giltig frånvaro (sjukdom/ledighet): {valid_abs} timmar\n"
            f"- Oanmäld/ogiltig frånvaro: {'ej sammanställd' if omitted == 'unexcused' else f'{unexcused} timmar'}\n\n"
            + SKOLLAG_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "total_franvaro_procent": tot_pct,
                    "ogiltig_franvaro_procent": unex_pct,
                    "utredning_kravs": investigate,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2351", "isced_f": "0111", "task_catalogue_id": "2351-08",
             "persona_uuids": [spec_ed.uuid, student.uuid], "unanswerable": missing},
        )


def create():
    return SpecialpedagogSkolpliktFranvaro()
