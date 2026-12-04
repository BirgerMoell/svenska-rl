"""Fysioterapeutisk utvärdering: 6-minuters gångtest och belastningsprogression (SSYK 2272, ISCED-F 0915).

Grounded in `task_catalogue` blueprint `2272-05` (Sjukgymnaster / Fysioterapeuter, 125 SCB
personas: "Dokumenterar patientmöten, behandlingar och framsteg i den elektroniska
patientjournalen") + `naiss-se/swedish-personas-v3`.
Computes 6MWT improvement in meters & percentage (rounded half-up to integer) and decides
training load progression (`oka_belastning`, `behall`, `sank_belastning`) from pain (NRS 0–10)
and exertion (Borg RPE 6–20).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

PHYSIO_RULES = """Regler för fysioterapeutisk utvärdering och progression:
1. `forbattring_m` = `uppfoljning_6mwt_m - baslinje_6mwt_m` (heltal, kan vara negativt).
2. `forbattring_procent` = `(forbattring_m / baslinje_6mwt_m) × 100`, avrundat till närmaste heltal (0,5 uppåt).
3. Beslut om träningsbelastning (`beslut`):
   - Om smärta vid aktivitet `NRS >= 6`: `"sank_belastning"` (oavsett gångsträcka).
   - Annars om `NRS <= 3` OCH ansträngning `Borg_RPE <= 13` OCH `forbattring_m >= 30`: `"oka_belastning"`.
   - Annars: `"behall"`.
Returnera ett JSON-objekt med nycklarna `"forbattring_m"` (heltal), `"forbattring_procent"` (heltal) och `"beslut"`.
"""


class FysioterapeutRehabBelastning(TypedEnvironment):
    id = "fysioterapeut_rehab_belastning"
    abstention = True

    def generate(self, rng):
        physio = sample_persona(rng, split=self._split, ssyk_prefix=("227", "222"))
        patient = sample_persona(rng, split=self._split, min_age=35, exclude_uuids={physio.uuid})

        base_m = rng.choice([240, 280, 320, 360, 400, 450])
        delta_m = rng.choice([-25, 0, 15, 30, 45, 65, 90])
        follow_m = base_m + delta_m
        nrs = rng.randint(1, 8)
        rpe = rng.randint(10, 17)

        pct = round_half_up(delta_m * 100, base_m)
        if nrs >= 6:
            dec = "sank_belastning"
        elif nrs <= 3 and rpe <= 13 and delta_m >= 30:
            dec = "oka_belastning"
        else:
            dec = "behall"

        missing = rng.random() < 0.12
        omitted = rng.choice(["base", "nrs"]) if missing else None

        prompt = (
            f"Du arbetar som fysioterapeut ({physio.name}) i {physio.kommun} ({physio.lan}) och följer upp "
            f"rehabiliteringen för patienten {patient.name}, {patient.age} år.\n\n"
            "Mätvärden:\n"
            f"- 6-minuters gångtest (6MWT) vid start (`baslinje_6mwt_m`): "
            f"{'ej dokumenterat' if omitted == 'base' else f'{base_m} m'}\n"
            f"- 6-minuters gångtest vid uppföljning (`uppfoljning_6mwt_m`): {follow_m} m\n"
            f"- Smärtskattning vid aktivitet (NRS 0–10): {'ej skattad' if omitted == 'nrs' else str(nrs)}\n"
            f"- Upplevd ansträngning (Borg RPE 6–20): {rpe}\n\n"
            + PHYSIO_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"forbattring_m": delta_m, "forbattring_procent": pct, "beslut": dec}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2272", "isced_f": "0915", "task_catalogue_id": "2272-05",
             "persona_uuids": [physio.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return FysioterapeutRehabBelastning()
