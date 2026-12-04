"""Tidsredovisning för personlig assistans enligt Försäkringskassan (SSYK 5343, ISCED-F 0921).

Grounded in `task_catalogue` blueprint `5343-03` (Personliga assistenter) + `naiss-se/swedish-personas-v3`.
Computes billable Swedish LSS *assistansersättning* hours from active hours (1:1),
*väntetid* (4 hours = 1 billable hour), and *beredskapstid* (7 hours = 1 billable hour),
comparing against the monthly granted decision and computing reimbursement at the state
standard hourly rate (*schablonbelopp*).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

LSS_RULES = """Regler för tidrapport (Försäkringskassans assistansersättning):
1. `aktiv_tid` räknas 1:1 (1 timme = 1 ersättningsbar timme).
2. `vantetid` (jour/nattvila i hemmet) räknas om med **4 timmar väntetid = 1 ersättningsbar timme** (`vantetid / 4`).
3. `beredskapstid` räknas om med **7 timmar beredskap = 1 ersättningsbar timme** (`beredskap / 7`).
4. Total ersättningsbar tid (`ersattningsbara_timmar`) = `aktiv_tid + vantetid/4 + beredskap/7` (heltal i dessa uppgifter).
5. Utbetald ersättning (`ersattning`) = `min(ersattningsbara_timmar, beviljade_timmar) × schablonbelopp`.
Returnera ett JSON-objekt med nycklarna `"ersattningsbara_timmar"` (heltal) och `"ersattning"` (belopp i kronor).
"""


class PersonligAssistansTid(TypedEnvironment):
    id = "personlig_assistans_tid"
    abstention = True

    def generate(self, rng):
        assistant = sample_persona(rng, split=self._split, ssyk_prefix=("534", "532"))
        user = sample_persona(rng, split=self._split, exclude_uuids={assistant.uuid})

        active_h = rng.randint(90, 180)
        wait_h = rng.choice([0, 8, 16, 24, 32, 40])       # divisible by 4 -> exact integer hours
        standby_h = rng.choice([0, 7, 14, 21, 28, 35])    # divisible by 7 -> exact integer hours
        billable = active_h + wait_h // 4 + standby_h // 7

        granted = billable + rng.choice([-12, -5, 0, 10, 25])
        rate = rng.choice([33260, 34260, 35200])  # öre/tim (e.g. 342,60 kr)
        payout = min(billable, granted) * rate

        missing = rng.random() < 0.12
        omitted = rng.choice(["wait", "granted"]) if missing else None

        prompt = (
            f"Du arbetar som personlig assistent/samordnare ({assistant.name}) i {user.kommun} ({user.lan}) "
            f"och sammanställer månadens tidrapport för assistansberättigade {user.name}.\n\n"
            f"- Aktiv assistanstid: {active_h} timmar\n"
            f"- Väntetid: {'ej attesterad av brukare' if omitted == 'wait' else f'{wait_h} timmar'}\n"
            f"- Beredskapstid: {standby_h} timmar\n"
            f"- Beviljade assistanstimmar för månaden: {'beslut saknas' if omitted == 'granted' else f'{granted} timmar'}\n"
            f"- Statligt schablonbelopp: {fmt.money(rate)} per timme\n\n"
            + LSS_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"ersattningsbara_timmar": billable, "ersattning": {"money": payout}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5343", "isced_f": "0921", "task_catalogue_id": "5343-03",
             "persona_uuids": [assistant.uuid, user.uuid], "unanswerable": missing},
        )


def create():
    return PersonligAssistansTid()
