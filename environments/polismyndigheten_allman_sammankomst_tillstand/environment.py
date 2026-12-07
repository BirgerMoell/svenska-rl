"""Polismyndigheten: tillstånd för allmän sammankomst och offentlig tillställning (2 kap. OL) (SSYK 3359, ISCED-F 0421).

Authentic Swedish government agency workflow (Polismyndigheten):
Cross-references permit applications (`lista_ansokningar`) against:
- Municipal land-owner opinion (`hamta_markagaryttrande` — critical Swedish constitutional distinction: a commercial `offentlig_tillstallning` requires municipal consent, whereas a constitutionally protected `allman_sammankomst` / demonstration CANNOT be denied merely for municipal objection!)
- Safety & traffic risk assessment (`hamta_sakerhetsbedomning`: expected crowd size, severe traffic/order danger, available alternative square)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Tillståndsenheten Polismyndigheten region {lan} ({kommun}), handläggare {clerk}, kö #{batch_no}: pröva {n} ansökningar enligt 2 kap. ordningslagen.",
    "Ordningslagens prövning #{batch_no} (Polismyndigheten, {clerk}): skilj mellan grundlagsskyddad allmän sammankomst och offentlig tillställning vid bedömning av markägaryttrande och ordningsvakter.",
    "Tillståndsärenden Polismyndigheten ({clerk}, {kommun}): fatta beslut om bifall, villkor om ordningsvakter, alternativ plats eller avslag.",
]


@dataclass
class PolicePermitState:
    apps: dict
    land: dict
    safety: dict
    granted: set = field(default_factory=set)
    granted_guards: dict = field(default_factory=dict)    # arende_id -> antal_vakter
    alt_place: dict = field(default_factory=dict)         # arende_id -> alternativ_plats
    denied: set = field(default_factory=set)


def lista_ansokningar(state: PolicePermitState):
    return [
        {
            "arende_id": aid,
            **a,
            "beviljad": aid in state.granted,
            "beviljad_vakter": state.granted_guards.get(aid),
            "alternativ_plats": state.alt_place.get(aid),
            "avslag": aid in state.denied,
        }
        for aid, a in state.apps.items()
    ]


def hamta_markagaryttrande(state: PolicePermitState, arende_id: str):
    if arende_id not in state.land:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.land[arende_id]}


def hamta_sakerhetsbedomning(state: PolicePermitState, arende_id: str):
    if arende_id not in state.safety:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.safety[arende_id]}


def bevilja_tillstand(state: PolicePermitState, arende_id: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.granted.add(arende_id)
    state.granted_guards.pop(arende_id, None)
    state.alt_place.pop(arende_id, None)
    state.denied.discard(arende_id)
    return {"status": "beviljad", "arende_id": arende_id}


def bevilja_med_ordningsvakter(state: PolicePermitState, arende_id: str, antal_vakter: int):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if antal_vakter <= 0:
        raise ToolError("antal_vakter måste vara positivt")
    state.granted_guards[arende_id] = int(antal_vakter)
    state.granted.discard(arende_id)
    state.alt_place.pop(arende_id, None)
    state.denied.discard(arende_id)
    return {"status": "beviljad_med_vakter", "arende_id": arende_id, "antal_vakter": int(antal_vakter)}


def anvisa_alternativ_plats(state: PolicePermitState, arende_id: str, plats: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.alt_place[arende_id] = plats
    state.granted.discard(arende_id)
    state.granted_guards.pop(arende_id, None)
    state.denied.discard(arende_id)
    return {"status": "alternativ_plats", "arende_id": arende_id, "plats": plats}


def avsla_tillstand(state: PolicePermitState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.granted.discard(arende_id)
    state.granted_guards.pop(arende_id, None)
    state.alt_place.pop(arende_id, None)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_ansokningar", "Listar tillståndsansökningar med typ ('allman_sammankomst' = demonstration/möte, 'offentlig_tillstallning' = konsert/marknad) och förväntat deltagarantal.",
         {"type": "object", "properties": {}, "required": []}, lista_ansokningar),
    Tool("hamta_markagaryttrande", "Hämtar kommunens yttrande som markägare (`kommun_tillstyrker`: true/false).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_markagaryttrande),
    Tool("hamta_sakerhetsbedomning", "Hämtar polisiär riskbedömning: `allvarlig_trafik_eller_ordningsfara` (true/false) och eventuell `alternativ_plats`.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_sakerhetsbedomning),
    Tool("bevilja_tillstand", "Beviljar tillstånd utan vaktvillkor.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         bevilja_tillstand, mutates=True),
    Tool("bevilja_med_ordningsvakter", "Beviljar offentlig tillställning med krav på ordningsvakter (`ceil(deltagare / 250)` vakter vid >= 500 deltagare).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "antal_vakter": {"type": "integer"}},
          "required": ["arende_id", "antal_vakter"]}, bevilja_med_ordningsvakter, mutates=True),
    Tool("anvisa_alternativ_plats", "Anvisar alternativ plats för allmän sammankomst när sökt plats har allvarlig trafik-/ordningsfara men alternativ plats finns.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "plats": {"type": "string"}},
          "required": ["arende_id", "plats"]}, anvisa_alternativ_plats, mutates=True),
    Tool("avsla_tillstand", "Avslår offentlig tillställning utan markägarens tillstyrkan eller ärende med allvarlig fara utan alternativ plats.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_tillstand, mutates=True),
]


class PolismyndighetenAllmanSammankomstTillstand(ToolEnvironment):
    id = "polismyndigheten_allman_sammankomst_tillstand"

    def generate(self, rng):
        import math
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["demo_protected_despite_muni", "demo_alt_square", "concert_guards", "market_denied_muni"]
        rng.shuffle(scenarios)

        apps, land, safety = {}, {}, {}
        exp_ok, exp_guards, exp_alt, exp_deny = set(), {}, {}, set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"POL-{base + idx}"
            org = sample_persona(rng, split=self._split)
            if scen == "demo_protected_despite_muni":
                # Constitutional protection: demonstration CANNOT be denied just because municipality says no!
                apps[aid] = {"sokande": org.name, "typ": "allman_sammankomst", "evenemang": "Fredlig demonstration på Stortorget", "deltagare": rng.randint(150, 400)}
                land[aid] = {"kommun_tillstyrker": False}
                safety[aid] = {"allvarlig_trafik_eller_ordningsfara": False, "alternativ_plats": None}
                exp_ok.add(aid)
            elif scen == "demo_alt_square":
                alt = rng.choice(["Stadsparken Norra", "Kulturplatsen", "Medborgartorget"])
                apps[aid] = {"sokande": org.name, "typ": "allman_sammankomst", "evenemang": "Demonstration vid motorvägspåfart", "deltagare": 300}
                land[aid] = {"kommun_tillstyrker": False}
                safety[aid] = {"allvarlig_trafik_eller_ordningsfara": True, "alternativ_plats": alt}
                exp_alt[aid] = alt
            elif scen == "concert_guards":
                crowd = rng.choice([750, 1000, 1250, 1500])
                apps[aid] = {"sokande": org.name, "typ": "offentlig_tillstallning", "evenemang": "Sommarkonsert", "deltagare": crowd}
                land[aid] = {"kommun_tillstyrker": True}
                safety[aid] = {"allvarlig_trafik_eller_ordningsfara": False, "alternativ_plats": None}
                exp_guards[aid] = math.ceil(crowd / 250)
            else:
                apps[aid] = {"sokande": org.name, "typ": "offentlig_tillstallning", "evenemang": "Kommersiell matfestival", "deltagare": 400}
                land[aid] = {"kommun_tillstyrker": False}
                safety[aid] = {"allvarlig_trafik_eller_ordningsfara": False, "alternativ_plats": None}
                exp_deny.add(aid)

        state = PolicePermitState(apps=apps, land=land, safety=safety)

        reference = [{"tool": "lista_ansokningar", "arguments": {}}]
        for aid in sorted(apps):
            reference.append({"tool": "hamta_markagaryttrande", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_sakerhetsbedomning", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "bevilja_tillstand", "arguments": {"arende_id": aid}})
        for aid, g in sorted(exp_guards.items()):
            reference.append({"tool": "bevilja_med_ordningsvakter", "arguments": {"arende_id": aid, "antal_vakter": g}})
        for aid, p in sorted(exp_alt.items()):
            reference.append({"tool": "anvisa_alternativ_plats", "arguments": {"arende_id": aid, "plats": p}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_tillstand", "arguments": {"arende_id": aid, "orsak": "saknar kommunens tillstyrkan för offentlig tillställning"}})
        reference.append({"final": "Klart: alla tillståndsansökningar har prövats enligt 2 kap. ordningslagen."})

        def check(st: PolicePermitState, final: str):
            required = len(exp_ok) + len(exp_guards) + len(exp_alt) + len(exp_deny)
            correct = (
                sum(1 for aid in exp_ok if aid in st.granted)
                + sum(1 for aid, g in exp_guards.items() if st.granted_guards.get(aid) == g)
                + sum(1 for aid, p in exp_alt.items() if st.alt_place.get(aid) == p)
                + sum(1 for aid in exp_deny if aid in st.denied)
            )
            wrong = (
                sum(1 for aid in st.granted if aid not in exp_ok)
                + sum(1 for aid, g in st.granted_guards.items() if exp_guards.get(aid) != g)
                + sum(1 for aid, p in st.alt_place.items() if exp_alt.get(aid) != p)
                + sum(1 for aid in st.denied if aid not in exp_deny)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(lan=clerk.lan, kommun=clerk.kommun, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan enligt 2 kap. ordningslagen:\n"
            "- **Allmän sammankomst** (`typ == \"allman_sammankomst\"`, grundlagsskyddad): kommunens nej hindrar INTE tillstånd! Om `allvarlig_trafik_eller_ordningsfara == true`: anropa `anvisa_alternativ_plats` om `alternativ_plats` finns, annars `avsla_tillstand`. Om ingen allvarlig fara -> `bevilja_tillstand`.\n"
            "- **Offentlig tillställning** (`typ == \"offentlig_tillstallning\"`): om `kommun_tillstyrker == false` ELLER `allvarlig_trafik_eller_ordningsfara == true` -> `avsla_tillstand`. Annars: om `deltagare >= 500` -> `bevilja_med_ordningsvakter` med `antal_vakter = ceil(deltagare / 250)`, annars `bevilja_tillstand`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=20,
            meta={"ssyk_code": "3359", "isced_f": "0421", "agency": "Polismyndigheten",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return PolismyndighetenAllmanSammankomstTillstand()
