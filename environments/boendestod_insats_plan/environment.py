"""Avstämning av boendestödstimmar mot biståndsbeslut (SSYK 5342, ISCED-F 0921).

Grounded in `task_catalogue` blueprint `5342-07` (Vårdare, boendestödjare: "Dokumenterar
utförda insatser och observationer av brukarens hälsotillstånd") + `naiss-se/swedish-personas-v3`.
Reconciles monthly municipal *boendestöd* minutes against the granted monthly decision:
completed visits count as executed; user-cancelled visits (<24h) count against granted
budget without carry-over; staff-cancelled visits must be compensated (`kompensationsminuter`).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

BOENDESTOD_RULES = """Regler för månadsavstämning av boendestöd (kommunal socialtjänst):
- Besök med status `utfört`: räknas till `utforda_minuter`.
- Besök med status `avbokat_av_brukare`: räknas varken som utfört eller som kompensation.
- Besök med status `avbokat_av_personal`: ska återföras/kompenseras och räknas till `kompensationsminuter`.
- Kvarvarande ej utnyttjat utrymme i biståndsbeslutet (`kvar_i_beslut`) = `max(0, beviljade_minuter - utforda_minuter)`.
Returnera ett JSON-objekt med nycklarna `"utforda_minuter"`, `"kompensationsminuter"` och `"kvar_i_beslut"` (heltal).
"""


class BoendestodInsatsPlan(TypedEnvironment):
    id = "boendestod_insats_plan"
    abstention = True

    def generate(self, rng):
        worker = sample_persona(rng, split=self._split, ssyk_prefix=("534", "532"))
        resident = sample_persona(rng, split=self._split, min_age=25, exclude_uuids={worker.uuid})

        granted_min = rng.choice([360, 480, 600, 720])
        n_visits = rng.randint(6, 9)
        done_min = 0
        comp_min = 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(n_visits) if missing else None

        for i in range(1, n_visits + 1):
            dur = rng.choice([45, 60, 75, 90])
            st = rng.choices(["utfört", "avbokat_av_brukare", "avbokat_av_personal"], weights=[6, 2, 2])[0]
            if st == "utfört":
                done_min += dur
            elif st == "avbokat_av_personal":
                comp_min += dur
            d_str = "tid ej registrerad" if (i - 1) == omitted else f"{dur} min"
            rows.append(f"| Besök {i} | {d_str} | `{st}` |")

        rem_min = max(0, granted_min - done_min)
        prompt = (
            f"Du arbetar som boendestödjare ({worker.name}) i {resident.kommun} ({resident.lan}) och gör "
            f"månadsavstämning för brukaren {resident.name}.\n"
            f"- Beviljat biståndsbeslut för månaden: **{granted_min} minuter**.\n\n"
            "| Besök | Planerad/utförd tid | Status |\n|---|---:|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + BOENDESTOD_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"utforda_minuter": done_min, "kompensationsminuter": comp_min, "kvar_i_beslut": rem_min}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5342", "isced_f": "0921", "task_catalogue_id": "5342-07",
             "persona_uuids": [worker.uuid, resident.uuid], "unanswerable": missing},
        )


def create():
    return BoendestodInsatsPlan()
