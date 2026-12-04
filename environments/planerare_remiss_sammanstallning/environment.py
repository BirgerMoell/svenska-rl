"""Remissammanställning och beslutsrekommendation (SSYK 2422, ISCED-F 0413).

Grounded in `task_catalogue` blueprint `2422-03` (Planerare och utredare m.fl.,
364 SCB personas: "Sammanställa remissvar och formulera beslutsunderlag inför
nämnd- eller styrelsebeslut") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

PROPOSALS = [
    "ny detaljplan för stationsområdet",
    "reviderad taxa för kommunalt vatten och avlopp",
    "handlingsplan för kollektivtrafik och cykelstråk",
    "nya riktlinjer för lokalt föreningsstöd",
    "översiktsplan för ny bostadsbebyggelse",
]

BODIES = [
    "Länsstyrelsen",
    "Trafikverket",
    "Räddningstjänsten",
    "Miljönämnden",
    "Hyresgästföreningen",
    "Naturskyddsföreningen",
    "Regionens kollektivtrafikmyndighet",
    "Byggnadsnämnden",
    "Företagarna lokalförening",
    "Barn- och utbildningsnämnden",
]

REMISS_RULES = """Regler för remissammanställning:
1. Endast remissvar som inkommit i tid (`i_tid = Ja`) räknas i den formella sammanställningen. Försenade svar (`i_tid = Nej`) bortses från helt.
2. `antal_tillstyrker` = antal remissvar i tid med ställningstagandet `tillstyrker` eller `tillstyrker_med_villkor`.
3. `antal_avstyrker` = antal remissvar i tid med ställningstagandet `avstyrker`. (Svar med `avstar` påverkar varken tillstyrkande eller avstyrkande.)
4. `rekommendation` (sträng):
   - `"aterremittera"` om `antal_avstyrker > antal_tillstyrker`.
   - `"justera_forslag"` om `antal_avstyrker == antal_tillstyrker` ELLER om `antal_tillstyrker > antal_avstyrker` men minst ett svar i tid har `tillstyrker_med_villkor`.
   - `"besluta_oforandrat"` om `antal_tillstyrker > antal_avstyrker` OCH inget svar i tid har `tillstyrker_med_villkor`.
Returnera ett JSON-objekt med nycklarna `"antal_tillstyrker"` (heltal), `"antal_avstyrker"` (heltal) och `"rekommendation"` (sträng).
"""


class PlanerareRemissSammanstallning(TypedEnvironment):
    id = "planerare_remiss_sammanstallning"
    abstention = True

    def generate(self, rng):
        planner = sample_persona(rng, split=self._split, ssyk_prefix=("242", "241", "334"))
        proposal = rng.choice(PROPOSALS)
        n_bodies = rng.randint(5, 8)
        chosen = rng.sample(BODIES, n_bodies)
        stances = ["tillstyrker", "tillstyrker_med_villkor", "avstyrker", "avstar"]
        rows = []
        for b in chosen:
            in_time = rng.random() < 0.78
            stance = rng.choice(stances)
            rows.append((b, stance, in_time))

        missing = rng.random() < 0.12
        miss_idx = rng.randrange(n_bodies) if missing else -1

        lines = []
        for idx, (b, stance, in_time) in enumerate(rows):
            if idx == miss_idx:
                lines.append(f"- {b}: ställningstagande = ej inläst i diariet, i_tid = Ja")
            else:
                lines.append(f"- {b}: ställningstagande = {stance}, i_tid = {'Ja' if in_time else 'Nej'}")

        n_for = sum(1 for _, st, ok in rows if ok and st in ("tillstyrker", "tillstyrker_med_villkor"))
        n_against = sum(1 for _, st, ok in rows if ok and st == "avstyrker")
        has_cond = any(ok and st == "tillstyrker_med_villkor" for _, st, ok in rows)

        if n_against > n_for:
            rec = "aterremittera"
        elif n_against == n_for or has_cond:
            rec = "justera_forslag"
        else:
            rec = "besluta_oforandrat"

        prompt = (
            f"Du arbetar som planerare och utredare ({planner.name}) i {planner.kommun} ({planner.lan}) "
            f"och sammanställer remissvaren för förslaget om {proposal}.\n\n"
            "Inkomna remissvar:\n" + "\n".join(lines) + "\n\n"
            + REMISS_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "antal_tillstyrker": n_for,
                    "antal_avstyrker": n_against,
                    "rekommendation": rec,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2422", "isced_f": "0413", "task_catalogue_id": "2422-03",
             "persona_uuids": [planner.uuid], "unanswerable": missing},
        )


def create():
    return PlanerareRemissSammanstallning()
