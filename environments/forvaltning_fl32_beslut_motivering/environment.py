"""Förvaltningsbeslut och motivering enligt 32 § FL (SSYK 2422, ISCED-F 0413).

Hybrid deterministic + CascadeRLJudge environment:
- Deterministic grader verifies exact legal decision (`beviljas`/`avslag`),
  applicable Swedish statutory citation (`lagrum`), and statutory appeal window
  (`overklagandetid_veckor = 3` for negative decisions, `0` for full approval).
- `meta["rubrics"]` provides atomic Swedish `q:noul` criteria for `CascadeRLJudge`
  (FL 32 § motivation, klarspråk, factual grounding).
- Includes silent omissions for abstention AND irrelevant missing-field distractors.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

CASES = [
    {
        "typ": "färdtjänst",
        "lagrum": "7 § lagen (1997:736) om färdtjänst",
        "villkor": "väsentliga svårigheter att förflytta sig på egen hand eller resa med allmänna kommunikationer, varaktigt (minst 3 månader)",
    },
    {
        "typ": "bostadsanpassningsbidrag",
        "lagrum": "5 § lagen (2018:222) om bostadsanpassningsbidrag",
        "villkor": "långvarig funktionsnedsättning styrkt med intyg och åtgärden är nödvändig för att bostaden ska vara ändamålsenlig",
    },
    {
        "typ": "skolskjuts",
        "lagrum": "10 kap. 32 § skollagen (2010:800)",
        "villkor": "färdvägens längd uppfyller kommunens avståndsgräns eller trafikförhållandena bedöms som osäkra",
    },
    {
        "typ": "serveringstillstånd",
        "lagrum": "8 kap. 12 § alkohollagen (2010:1622)",
        "villkor": "sökanden är ekonomiskt och personligt lämplig samt godkänt kunskapsprov föreligger",
    },
]

RUBRICS = [
    {"name": "fl32_motivering", "question": "Innehåller svaret en klargörande motivering enligt 32 § förvaltningslagen (avgörande skäl och tillämplig bestämmelse)?", "weight": 0.40},
    {"name": "saklig_grund", "question": "Är bedömningen helt grundad i ärendeunderlaget utan påhittade omständigheter eller felaktiga lagrum?", "weight": 0.35},
    {"name": "klarsprak_fl11", "question": "Är språket vårdat, enkelt och begripligt enligt 11 § språklagen?", "weight": 0.25},
]

OPENINGS = [
    "Ärendeakten Dnr {dnr} ({kommun} kommun, handläggare {clerk}) gäller ansökan om {typ} från {applicant}.",
    "Förvaltningsärende {dnr} — {kommun} ({lan}), föredragande {clerk}: beslutsunderlag för ansökan om {typ} ({applicant}).",
    "BeslutsPM {dnr} ({clerk}, {kommun}): prövning av ansökan om {typ} inkommen från {applicant}.",
]


class ForvaltningFl32BeslutMotivering(TypedEnvironment):
    id = "forvaltning_fl32_beslut_motivering"
    abstention = True

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, ssyk_prefix=("242", "335", "261"))
        applicant = sample_persona(rng, split=self._split)
        case = rng.choice(CASES)
        dnr = f"KS-{rng.randint(2024, 2026)}-{rng.randint(1000, 9999)}"
        meets_req = rng.choice([True, False])
        signed = rng.random() < 0.88  # occasional missing signature/intyg -> abstain? No, use silent omission below!
        extra_note = rng.choice([
            "Sökandens e-postadress är inte angiven i formuläret (brevutskick används).",
            "Telefonnummer dagtid är inte ifyllt av sökanden.",
            "Sökanden har inte bifogat frivilligt följebrev.",
        ])

        missing = rng.random() < 0.12
        opening = rng.choice(OPENINGS).format(
            dnr=dnr, kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, typ=case["typ"], applicant=applicant.name
        )

        # Notice: on missing=True we SILENTLY omit the statutory assessment line (no "saknas" keyword!)
        # and on missing=False we STILL include an irrelevant missing-field distractor!
        body_lines = [
            f"Tillämplig bestämmelse: {case['lagrum']}.",
            f"Lagstadgat kriterium: {case['villkor']}.",
            f"Övrig anteckning i akten: {extra_note}",
        ]
        if not missing:
            utredning = (
                "Utredningen och inkomna intyg visar att samtliga lagstadgade kriterier ovan är uppfyllda."
                if meets_req
                else "Utredningen visar att det lagstadgade kriteriet inte är uppfyllt i ärendet."
            )
            body_lines.append(f"Utredningens slutsats: {utredning}")

        prompt = (
            f"{opening}\n\n"
            + "\n".join(body_lines)
            + "\n\nFatta beslut enligt förvaltningslagen (2017:900):\n"
            "- Om beslutsunderlaget inte innehåller utredningens slutsats om huruvida lagkravet är uppfyllt, avstå från att besvara.\n"
            "- `beslut`: `\"beviljas\"` om lagkravet är uppfyllt, annars `\"avslag\"`.\n"
            "- `lagrum`: exakt tillämplig bestämmelse ur underlaget.\n"
            "- `overklagandetid_veckor`: `3` vid avslag (44 § FL), annars `0` vid fullt bifall.\n"
            "Returnera ett JSON-objekt med nycklarna `\"beslut\"`, `\"lagrum\"` och `\"overklagandetid_veckor\"`."
        )

        decision = "beviljas" if meets_req else "avslag"
        appeal_weeks = 0 if meets_req else 3
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "beslut": decision,
                    "lagrum": case["lagrum"],
                    "overklagandetid_veckor": appeal_weeks,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {
                "ssyk_code": "2422",
                "isced_f": "0413",
                "task_catalogue_id": "2422-03",
                "persona_uuids": [clerk.uuid, applicant.uuid],
                "unanswerable": missing,
                "rubrics": RUBRICS,
            },
        )


def create():
    return ForvaltningFl32BeslutMotivering()
