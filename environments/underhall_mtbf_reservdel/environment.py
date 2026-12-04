"""Tillgänglighet, stillestånd och förebyggande underhåll (SSYK 7233, ISCED-F 0732).

Grounded in `task_catalogue` blueprint `7233-07` (Underhållsmekaniker och maskinreparatörer:
"Dokumenterar utförda arbeten, tidsåtgång och materialförbrukning") + `naiss-se/swedish-personas-v3`.
Computes total unplanned downtime minutes (excluding scheduled breaks), machine availability %
(rounded half-up to integer), and whether preventive service is due (`drifttimmar >= intervall`).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

MAINT_RULES = """Regler för underhållsrapport (industriellt underhåll):
1. `oplanerat_stopp_min` = summan av minuter för alla stopp med typ `oplanerat` (planerade raster/omställningar med typ `planerat` räknas INTE in).
2. `tillganglighet_procent` = `((planerad_drifttid_min - oplanerat_stopp_min) / planerad_drifttid_min) × 100`, avrundat till närmaste heltal (0,5 uppåt).
3. `service_kravs`: `"ja"` om maskinens ackumulerade `drifttimmar_sedan_service >= serviceintervall`; annars `"nej"`.
Returnera ett JSON-objekt med nycklarna `"oplanerat_stopp_min"` (heltal), `"tillganglighet_procent"` (heltal) och `"service_kravs"` (`"ja"` eller `"nej"`).
"""


class UnderhallMtbfReservdel(TypedEnvironment):
    id = "underhall_mtbf_reservdel"
    abstention = True

    def generate(self, rng):
        mech = sample_persona(rng, split=self._split, ssyk_prefix=("723", "722", "311"))
        machine = rng.choice(["CNC-fräs #3", "Hydraulpress HP-12", "Förpackningslinje B", "Svetsrobot R4"])
        planned_min = rng.choice([480, 960, 1440, 2400])
        interval = rng.choice([250, 500, 1000])
        hours_since = interval + rng.choice([-80, -25, -5, 0, 15, 60])

        n_stops = rng.randint(4, 6)
        unplanned = 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(n_stops) if missing else None

        for i in range(1, n_stops + 1):
            kind = rng.choices(["oplanerat", "planerat"], weights=[6, 4])[0]
            mins = rng.choice([15, 25, 35, 45, 60, 90, 120])
            if kind == "oplanerat":
                unplanned += mins
            m_str = "stopptid ej loggad" if (i - 1) == omitted else f"{mins} min"
            rows.append(f"| Händelse {i} | `{kind}` | {m_str} |")

        unplanned = min(unplanned, planned_min)
        avail = round_half_up((planned_min - unplanned) * 100, planned_min)
        service_due = "ja" if hours_since >= interval else "nej"

        prompt = (
            f"Du arbetar som underhållsmekaniker ({mech.name}) på en industri i {mech.kommun} ({mech.lan}).\n"
            f"Maskin: **{machine}**\n"
            f"- Planerad drifttid under perioden: {planned_min} min\n"
            f"- Drifttimmar sedan senaste service: {hours_since} h (serviceintervall: {interval} h)\n\n"
            "| Händelse | Typ | Tid |\n|---|---|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + MAINT_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"oplanerat_stopp_min": unplanned, "tillganglighet_procent": avail, "service_kravs": service_due}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "7233", "isced_f": "0732", "task_catalogue_id": "7233-07",
             "persona_uuids": [mech.uuid], "unanswerable": missing},
        )


def create():
    return UnderhallMtbfReservdel()
