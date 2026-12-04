"""Uppföljning av särskilt elevstöd och incidentrapportering (SSYK 5312, ISCED-F 0922).

Grounded in `task_catalogue` blueprint `5312-07` (Elevassistenter m.fl., 428 SCB personas:
"Dokumentera elevens framsteg och incidenter i skolans digitala uppföljningssystem")
+ `naiss-se/swedish-personas-v3`.
Reconciles delivered special-support minutes against the weekly action plan (`åtgärdsprogram`),
counts incidents requiring principal notification (`rektor_anmalan`), and flags under-delivery.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

ELEV_RULES = """Regler för veckouppföljning i Unikum/SchoolSoft (elevassistent):
1. Summera `genomforda_minuter` för alla pass med status `genomfört`. (Pass med `elev_frånvarande` eller `inställt_personalbrist` räknas inte som genomförda.)
2. `brist_personal_minuter` = summan av minuter för pass med status `inställt_personalbrist` (dessa ska kompenseras enligt åtgärdsprogrammet).
3. `kraver_rektor_anmalan`: `"ja"` om minst en händelse i loggen har typ `krankning` eller `fysisk_incident`, ELLER om `brist_personal_minuter >= 60`; annars `"nej"`.
Returnera ett JSON-objekt med nycklarna `"genomforda_minuter"` (heltal), `"brist_personal_minuter"` (heltal) och `"kraver_rektor_anmalan"` (`"ja"` eller `"nej"`).
"""


class ElevassistentNarvaroStod(TypedEnvironment):
    id = "elevassistent_narvaro_stod"
    abstention = True

    def generate(self, rng):
        assistant = sample_persona(rng, split=self._split, ssyk_prefix=("531", "234"))
        student = sample_persona(rng, split=self._split, exclude_uuids={assistant.uuid})

        n_sessions = rng.randint(5, 7)
        done_m, staff_miss_m = 0, 0
        has_serious = False
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(n_sessions) if missing else None

        for i in range(1, n_sessions + 1):
            dur = rng.choice([30, 40, 45, 60])
            st = rng.choices(["genomfört", "elev_frånvarande", "inställt_personalbrist"], weights=[6, 2, 2])[0]
            inc = rng.choices(["ingen", "mindre_oro", "krankning", "fysisk_incident"], weights=[7, 2, 1, 1])[0] if st == "genomfört" else "ingen"
            if st == "genomfört":
                done_m += dur
                if inc in ("krankning", "fysisk_incident"):
                    has_serious = True
            elif st == "inställt_personalbrist":
                staff_miss_m += dur
            s_str = "status ej ifylld" if (i - 1) == omitted else f"`{st}`"
            rows.append(f"| Pass {i} | {dur} min | {s_str} | `{inc}` |")

        notify = "ja" if (has_serious or staff_miss_m >= 60) else "nej"
        prompt = (
            f"Du arbetar som elevassistent ({assistant.name}) på en grundskola i {assistant.kommun} ({assistant.lan}) "
            f"och gör veckouppföljning för eleven {student.first_name}.\n\n"
            "| Pass | Tid | Status | Incidenttyp |\n|---|---:|---|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + ELEV_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"genomforda_minuter": done_m, "brist_personal_minuter": staff_miss_m, "kraver_rektor_anmalan": notify}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5312", "isced_f": "0922", "task_catalogue_id": "5312-07",
             "persona_uuids": [assistant.uuid, student.uuid], "unanswerable": missing},
        )


def create():
    return ElevassistentNarvaroStod()
