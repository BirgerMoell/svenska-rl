"""Klarspråksanalys av myndighetsbrev enligt 11 § språklagen (SSYK 4119, ISCED-F 0415).

Grounded in `task_catalogue` blueprint `4119-01` (Övriga kontorsassistenter och
sekreterare: "Registrera och bearbeta myndighetskorrespondens till begripligt
klarspråk") + `naiss-se/swedish-personas-v3`.

Hybrid deterministic + CascadeRLJudge environment: parses dense Swedish
bureaucratic prose ("kanslisvenska") into exact citizen obligations (action,
response deadline in days, right to appeal) + `meta["rubrics"]` for klarspråk.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

RUBRICS = [
    {"name": "klarsprak_spraklagen11", "question": "Är svaret formulerat på begriplig, vårdad svenska utan ålderdomlig kanslisvenska (11 § språklagen)?", "weight": 0.40},
    {"name": "korrekt_frist_atgard", "question": "Stämmer uppgiven åtgärd, svarsfrist och överklagbarhet helt med myndighetsbrevet?", "weight": 0.40},
    {"name": "ingen_hallucination", "question": "Är svaret helt fritt från påhittade krav eller felaktiga kontaktuppgifter?", "weight": 0.20},
]

LETTER_TEMPLATES = [
    (
        "komplettera_handling",
        False,
        "Härmed anmodas Ni att, med anledning av Er ingivna ansökan (dnr {dnr}), inkomma med styrkt lönespecifikation för senaste tremånadersperioden. För det fall begärd handling icke är myndigheten tillhanda inom {days} kalenderdagar från delgivning kan ärendet komma att avgöras i befintligt skick. Detta föreläggande kan icke särskilt överklagas.",
    ),
    (
        "betala_avgift",
        False,
        "Till följd av fattat beslut i rubricerat ärende ({dnr}) åligger det Eder att erlägga fastställd tillsynsavgift. Likvid skall vara myndighetens bankgiro tillhanda senast inom {days} dagar från fakturadatum, varigenom dröjsmålsränta eljest utgår. Fakturan utgör ej ett självständigt överklagbart beslut.",
    ),
    (
        "overklaga_beslut",
        True,
        "Myndigheten har i ärende {dnr} funnit skäl att avslå Er framställan. Den som är missnöjd med beslutet äger rätt att hos Förvaltningsrätten anföra besvär. Skrivelsen skall ha inkommit till beslutsmyndigheten inom {days} dagar från den dag klaganden fick del av beslutet.",
    ),
    (
        "inga_atgarder",
        False,
        "Härmed meddelas att Er anmälan i ärende {dnr} numera är registrerad och avslutad utan vidare erinran. Någon ytterligare åtgärd från Er sida påkallas sålunda icke, och underrättelsen kan ej överklagas (handläggningstiden uppgick till {days} dagar).",
    ),
]


class MyndighetKlarsprakSvarBrev(TypedEnvironment):
    id = "myndighet_klarsprak_svar_brev"
    abstention = True

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, ssyk_prefix=("411", "334", "242"))
        citizen = sample_persona(rng, split=self._split)
        dnr = f"MYN-{rng.randint(2024, 2026)}-{rng.randint(1000, 9999)}"
        action, appealable, tmpl = rng.choice(LETTER_TEMPLATES)
        days = rng.choice([10, 14, 21, 30]) if action != "inga_atgarder" else 0
        raw_days = days if action != "inga_atgarder" else rng.choice([5, 8, 12])

        missing = rng.random() < 0.12
        if missing:
            # Make an action-required letter silently omit the response deadline!
            action, appealable = "komplettera_handling", False
            letter = (
                f"Härmed anmodas Ni ({citizen.name}) att, med anledning av Er ingivna ansökan (dnr {dnr}), "
                "inkomma med styrkt arbetsgivarintyg innan ärendet kan prövas vidare. "
                "Detta föreläggande kan icke särskilt överklagas."
            )
        else:
            letter = tmpl.format(dnr=dnr, days=raw_days)

        prompt = (
            f"Myndighetsbrev från {clerk.kommun} ({clerk.lan}), handläggare {clerk.name}, ställt till {citizen.name}:\n\n"
            f"\"{letter}\"\n\n"
            "Extrahera kärninnehållet för klarspråksbearbetning:\n"
            "- Om brevet kräver en åtgärd (`komplettera_handling`, `betala_avgift` eller `overklaga_beslut`) men inte anger någon svars- eller betalningsfrist i dagar, avstå från att besvara.\n"
            "- `atgard_kravs`: en av `\"komplettera_handling\"`, `\"betala_avgift\"`, `\"overklaga_beslut\"`, `\"inga_atgarder\"`.\n"
            "- `svarsfrist_dagar`: heltal (sätt `0` om `atgard_kravs == \"inga_atgarder\"`).\n"
            "- `kan_overklagas`: `true` eller `false`.\n"
            "Returnera ett JSON-objekt med nycklarna `\"atgard_kravs\"`, `\"svarsfrist_dagar\"` och `\"kan_overklagas\"`."
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "atgard_kravs": action,
                    "svarsfrist_dagar": days,
                    "kan_overklagas": appealable,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {
                "ssyk_code": "4119",
                "isced_f": "0415",
                "task_catalogue_id": "4119-01",
                "persona_uuids": [clerk.uuid, citizen.uuid],
                "unanswerable": missing,
                "rubrics": RUBRICS,
            },
        )


def create():
    return MyndighetKlarsprakSvarBrev()
