"""Överklagandefrist och rättidsprövning enligt Förvaltningslagen (SSYK 3359, ISCED-F 0421).

Grounded in `task_catalogue` blueprint `3359-02` (Övriga handläggare: "Utfärdar certifikat,
tillstånd och formella beslut") + `svrl.kontoret.kalender` + `naiss-se/swedish-personas-v3`.
Applies Swedish *Förvaltningslagen* (44 §) and *Lag om beräkning av lagstadgad tid*:
appeal period is 3 weeks (21 calendar days) from *delgivningsdatum*; if the final day
falls on a weekend or Swedish holiday (incl. midsommarafton, julafton, nyårsafton),
the deadline shifts to the next Swedish working day (`söndagsregeln`). Determines whether
an incoming appeal is `i_ratt_tid` or `avvisas_for_sen`.
"""
from __future__ import annotations

import datetime as dt

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import kalender
from svrl.kontoret.personas import sample_persona

FL_RULES = """Regler för rättidsprövning (Förvaltningslagen 44 § & Lag om beräkning av lagstadgad tid):
1. Överklagandetiden är **3 veckor (21 kalenderdagar)** från det datum klaganden fick del av beslutet (`delgivningsdatum`).
2. **Söndagsregeln**: om sista dagen (`delgivningsdatum + 21 dagar`) infaller på en lördag, söndag, svensk helgdag, midsommarafton, julafton eller nyårsafton, flyttas sista dagen (`sista_dag`) fram till **närmast följande svenska arbetsdag**.
3. Om överklagandet kom in senast `sista_dag` (`inkomstdatum <= sista_dag`): `"bedomning": "i_ratt_tid"`. Annars: `"bedomning": "avvisas_for_sen"`.
Returnera ett JSON-objekt med nycklarna `"sista_dag"` (`ÅÅÅÅ-MM-DD`) och `"bedomning"` (`"i_ratt_tid"` eller `"avvisas_for_sen"`).
"""


class HandlaggareForvaltningsfrist(TypedEnvironment):
    id = "handlaggare_forvaltningsfrist"
    abstention = True

    def generate(self, rng):
        officer = sample_persona(rng, split=self._split, ssyk_prefix=("335", "261", "242"))
        appellant = sample_persona(rng, split=self._split, exclude_uuids={officer.uuid})

        # Bias toward dates where +21 days lands on weekends or holidays as well as weekdays
        delgivning = dt.date(2026, 1, 2) + dt.timedelta(days=rng.randint(0, 340))
        deadline = delgivning + dt.timedelta(days=21)
        while not kalender.is_working_day(deadline):
            deadline += dt.timedelta(days=1)

        offset = rng.choice([-4, -1, 0, 0, 1, 2, 5])
        received = deadline + dt.timedelta(days=offset)
        verdict = "i_ratt_tid" if received <= deadline else "avvisas_for_sen"

        missing = rng.random() < 0.12
        case_type = rng.choice(["serveringstillstånd", "bostadsanpassningsbidrag", "parkeringstillstånd för rörelsehindrad", "förskoleplats"])

        prompt = (
            f"Du arbetar som myndighetshandläggare ({officer.name}) i {appellant.kommun} ({appellant.lan}) "
            f"och gör en rättidsprövning av ett överklagande rörande **{case_type}** från {appellant.name}.\n\n"
            f"- Datum då klaganden delgavs beslutet (`delgivningsdatum`): "
            f"{'delgivningskvitto saknas i akten' if missing else delgivning.isoformat()}\n"
            f"- Datum då överklagandet kom in till myndigheten (`inkomstdatum`): {received.isoformat()}\n\n"
            + FL_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"sista_dag": deadline.isoformat(), "bedomning": verdict}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3359", "isced_f": "0421", "task_catalogue_id": "3359-02",
             "persona_uuids": [officer.uuid, appellant.uuid], "unanswerable": missing},
        )


def create():
    return HandlaggareForvaltningsfrist()
