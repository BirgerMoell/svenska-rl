"""Elsäkerhetsverket: tillsyn av elinstallationsföretag, auktorisation och försäljningsförbud (SSYK 2151, ISCED-F 0713).

Authentic Swedish National Electrical Safety Board (Elsäkerhetsverket) workflow:
- Lists electrical safety supervision cases (`lista_elsakerhetsarenden`)
- Checks contractor registry (`hamta_foretagsregister`: registered + authorized `elinstallatör för regelefterlevnad`)
- Fetches technical safety test (`hamta_teknisk_provning`: acute shock/fire danger)
- Actions: `forbud_akut_elfara`, `forelaggande_registrering`, `avsluta_godkand`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Tillsynsbunt #{batch_no}, Elsäkerhetsverket ({kommun}, {lan}), inspektör {clerk}: pröva {n} tillsynsärenden enligt elsäkerhetslagen (2016:732).",
    "Elsäkerhetsgranskning #{batch_no} (Elsäkerhetsverket, {clerk}): kontrollera registrerat elinstallationsföretag, auktoriserad elinstallatör och teknisk elfara.",
    "Ärendelista Elsäkerhetsverket ({clerk}, {kommun}): utfärda förbud vid akut elfara, förelägg oregistrerade företag eller avsluta godkända ärenden.",
]


@dataclass
class ElsakState:
    cases: dict
    registry: dict
    tech: dict
    banned: set = field(default_factory=set)
    order_reg: set = field(default_factory=set)
    closed_ok: set = field(default_factory=set)


def lista_elsakerhetsarenden(state: ElsakState):
    return [
        {
            "arende_id": aid,
            **c,
            "forbud_akut_elfara": aid in state.banned,
            "forelaggande_registrering": aid in state.order_reg,
            "avslutad_godkand": aid in state.closed_ok,
        }
        for aid, c in state.cases.items()
    ]


def hamta_foretagsregister(state: ElsakState, org_id: str):
    if org_id not in state.registry:
        raise ToolError(f"okänt org_id: {org_id}")
    return {"org_id": org_id, **state.registry[org_id]}


def hamta_teknisk_provning(state: ElsakState, arende_id: str):
    if arende_id not in state.tech:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.tech[arende_id]}


def forbud_akut_elfara(state: ElsakState, arende_id: str, orsak: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.banned.add(arende_id)
    state.order_reg.discard(arende_id)
    state.closed_ok.discard(arende_id)
    return {"status": "forbud_akut_elfara", "arende_id": arende_id, "orsak": orsak}


def forelaggande_registrering(state: ElsakState, arende_id: str, orsak: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.order_reg.add(arende_id)
    state.banned.discard(arende_id)
    state.closed_ok.discard(arende_id)
    return {"status": "forelaggande_registrering", "arende_id": arende_id, "orsak": orsak}


def avsluta_godkand(state: ElsakState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.closed_ok.add(arende_id)
    state.banned.discard(arende_id)
    state.order_reg.discard(arende_id)
    return {"status": "avslutad_godkand", "arende_id": arende_id}


TOOLS = [
    Tool("lista_elsakerhetsarenden", "Listar tillsynsärenden med arende_id, org_id och objekt.",
         {"type": "object", "properties": {}, "required": []}, lista_elsakerhetsarenden),
    Tool("hamta_foretagsregister", "Kontrollerar om företaget är registrerat hos Elsäkerhetsverket och har auktoriserad elinstallatör för regelefterlevnad.",
         {"type": "object", "properties": {"org_id": {"type": "string"}}, "required": ["org_id"]}, hamta_foretagsregister),
    Tool("hamta_teknisk_provning", "Hämtar teknisk provning: akut_elfara (bool — elchock/brandrisk) och bristbeskrivning.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_teknisk_provning),
    Tool("forbud_akut_elfara", "Utfärdar omedelbart försäljnings- eller användningsförbud vid akut elfara.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, forbud_akut_elfara, mutates=True),
    Tool("forelaggande_registrering", "Förelägger företaget att upphöra med elinstallationsarbete tills registrering och auktoriserad elinstallatör finns.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, forelaggande_registrering, mutates=True),
    Tool("avsluta_godkand", "Avslutar tillsynen utan åtgärd när registrering, auktorisation och säkerhet är i ordning.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, avsluta_godkand, mutates=True),
]


class ElsakerhetsverketElinstallationsforetagTillsyn(ToolEnvironment):
    id = "elsakerhetsverket_elinstallationsforetag_tillsyn"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["acute_shock_ban", "unregistered_order", "missing_auth_order", "clean_close"]
        rng.shuffle(scenarios)

        cases, registry, tech = {}, {}, {}
        exp_ban, exp_reg, exp_ok = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"EL-{base + idx}"
            oid = f"ELFTG-{base + idx}"
            if scen == "acute_shock_ban":
                cases[aid] = {"org_id": oid, "objekt": "Laddbox elbil 22 kW"}
                registry[oid] = {"registrerat_foretag": True, "auktoriserad_elinstallator": True}
                tech[aid] = {"akut_elfara": True, "detalj": "Bristande jordfelsbrytare och spänningssatt hölje"}
                exp_ban.add(aid)
            elif scen == "unregistered_order":
                cases[aid] = {"org_id": oid, "objekt": "Solcellsanläggning villa"}
                registry[oid] = {"registrerat_foretag": False, "auktoriserad_elinstallator": False}
                tech[aid] = {"akut_elfara": False, "detalj": "Utför elinstallation utan registrering"}
                exp_reg.add(aid)
            elif scen == "missing_auth_order":
                cases[aid] = {"org_id": oid, "objekt": "Elcentral nyproduktion"}
                registry[oid] = {"registrerat_foretag": True, "auktoriserad_elinstallator": False}
                tech[aid] = {"akut_elfara": False, "detalj": "Elinstallatör för regelefterlevnad avregistrerad"}
                exp_reg.add(aid)
            else:
                cases[aid] = {"org_id": oid, "objekt": "Kontorsbelysning LED"}
                registry[oid] = {"registrerat_foretag": True, "auktoriserad_elinstallator": True}
                tech[aid] = {"akut_elfara": False, "detalj": "Egenkontrollprogram och provning godkända"}
                exp_ok.add(aid)

        state = ElsakState(cases=cases, registry=registry, tech=tech)

        reference = [{"tool": "lista_elsakerhetsarenden", "arguments": {}}]
        for aid in sorted(cases):
            oid = cases[aid]["org_id"]
            reference.append({"tool": "hamta_foretagsregister", "arguments": {"org_id": oid}})
            reference.append({"tool": "hamta_teknisk_provning", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_ban):
            reference.append({"tool": "forbud_akut_elfara", "arguments": {"arende_id": aid, "orsak": "akut elchock- eller brandfara"}})
        for aid in sorted(exp_reg):
            reference.append({"tool": "forelaggande_registrering", "arguments": {"arende_id": aid, "orsak": "saknar registrering eller auktoriserad elinstallatör"}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "avsluta_godkand", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: samtliga elsäkerhetsärenden har handlagts."})

        def check(st: ElsakState, final: str):
            required = len(exp_ban) + len(exp_reg) + len(exp_ok)
            correct = (
                sum(1 for a in exp_ban if a in st.banned)
                + sum(1 for a in exp_reg if a in st.order_reg)
                + sum(1 for a in exp_ok if a in st.closed_ok)
            )
            wrong = (
                sum(1 for a in st.banned if a not in exp_ban)
                + sum(1 for a in st.order_reg if a not in exp_reg)
                + sum(1 for a in st.closed_ok if a not in exp_ok)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje ärende i strikt prioritetsordning:\n"
            "1. **Förbud akut elfara** (`forbud_akut_elfara`): om `akut_elfara == true`.\n"
            "2. **Föreläggande registrering** (`forelaggande_registrering`): om `registrerat_foretag == false` ELLER `auktoriserad_elinstallator == false`.\n"
            "3. **Avsluta godkänd** (`avsluta_godkand`): för övriga godkända ärenden.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2151", "isced_f": "0713", "agency": "Elsäkerhetsverket",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return ElsakerhetsverketElinstallationsforetagTillsyn()
