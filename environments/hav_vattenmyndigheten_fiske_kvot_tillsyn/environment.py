"""Havs- och vattenmyndigheten (HaV): fiskerikontroll, kvotöverskridande och fiskeförbudsområde (SSYK 2133, ISCED-F 0521).

Authentic Swedish Agency for Marine and Water Management (HaV) fisheries-control workflow:
- Lists commercial fishing landings (`lista_landningar`)
- Fetches e-logbook & vessel quota (`hamta_kvotkontroll`: landat_kg vs kvarvarande_kvot_kg)
- Fetches VMS satellite position check (`hamta_vms_position`: i_fiskeforbudsomrade: bool)
- Actions: `godkann_landning`, `sanktionsavgift_kvot`, `atalsanmalan_forbudsomrade`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Fiskerikontroll #{batch_no}, Havs- och vattenmyndigheten ({kommun}, {lan}), handläggare {clerk}: granska {n} yrkesfiskelandningar enligt fiskelagen och EU:s kontrollförordning.",
    "VMS- och kvotgranskning #{batch_no} (HaV, {clerk}): stäm av e-loggbok mot fartygskvot och kontrollera eventuellt fiske i frednings-/förbudsområde.",
    "Landningslista HaV ({clerk}, {kommun}): godkänn regelrätta landningar, påför sanktionsavgift vid kvotöverskridande eller gör åtalsanmälan vid fiske i förbudsområde.",
]


@dataclass
class HavState:
    landings: dict
    quotas: dict
    vms: dict
    approved: set = field(default_factory=set)
    quota_fee: dict = field(default_factory=dict)  # land_id -> kr
    prosecuted: set = field(default_factory=set)


def lista_landningar(state: HavState):
    return [
        {
            "land_id": lid,
            **l,
            "godkand": lid in state.approved,
            "sanktionsavgift_kr": state.quota_fee.get(lid),
            "atalsanmald": lid in state.prosecuted,
        }
        for lid, l in state.landings.items()
    ]


def hamta_kvotkontroll(state: HavState, land_id: str):
    if land_id not in state.quotas:
        raise ToolError(f"okänt land_id: {land_id}")
    return {"land_id": land_id, **state.quotas[land_id]}


def hamta_vms_position(state: HavState, land_id: str):
    if land_id not in state.vms:
        raise ToolError(f"okänt land_id: {land_id}")
    return {"land_id": land_id, **state.vms[land_id]}


def godkann_landning(state: HavState, land_id: str):
    if land_id not in state.landings:
        raise ToolError(f"okänt land_id: {land_id}")
    state.approved.add(land_id)
    state.quota_fee.pop(land_id, None)
    state.prosecuted.discard(land_id)
    return {"status": "godkand", "land_id": land_id}


def sanktionsavgift_kvot(state: HavState, land_id: str, avgift_kr: int):
    if land_id not in state.landings:
        raise ToolError(f"okänt land_id: {land_id}")
    if avgift_kr <= 0:
        raise ToolError("avgift_kr måste vara positivt")
    state.quota_fee[land_id] = int(avgift_kr)
    state.approved.discard(land_id)
    state.prosecuted.discard(land_id)
    return {"status": "sanktionsavgift_kvot", "land_id": land_id, "avgift_kr": int(avgift_kr)}


def atalsanmalan_forbudsomrade(state: HavState, land_id: str, orsak: str):
    if land_id not in state.landings:
        raise ToolError(f"okänt land_id: {land_id}")
    state.prosecuted.add(land_id)
    state.approved.discard(land_id)
    state.quota_fee.pop(land_id, None)
    return {"status": "atalsanmald", "land_id": land_id, "orsak": orsak}


TOOLS = [
    Tool("lista_landningar", "Listar yrkesfiskelandningar med land_id, fartyg och art.",
         {"type": "object", "properties": {}, "required": []}, lista_landningar),
    Tool("hamta_kvotkontroll", "Hämtar landat_kg, kvarvarande_kvot_kg och marknadsvärde (kr_per_kg).",
         {"type": "object", "properties": {"land_id": {"type": "string"}}, "required": ["land_id"]}, hamta_kvotkontroll),
    Tool("hamta_vms_position", "Kontrollerar via VMS-satellit om trålen använts i marint fiskeförbudsområde (i_fiskeforbudsomrade: bool).",
         {"type": "object", "properties": {"land_id": {"type": "string"}}, "required": ["land_id"]}, hamta_vms_position),
    Tool("godkann_landning", "Godkänner landningen när kvot ej överskridits och inget fiske i förbudsområde skett.",
         {"type": "object", "properties": {"land_id": {"type": "string"}}, "required": ["land_id"]}, godkann_landning, mutates=True),
    Tool("sanktionsavgift_kvot", "Påför sanktionsavgift (kr = 2 × (landat_kg - kvarvarande_kvot_kg) × kr_per_kg) vid kvotöverskridande.",
         {"type": "object", "properties": {"land_id": {"type": "string"}, "avgift_kr": {"type": "integer"}},
          "required": ["land_id", "avgift_kr"]}, sanktionsavgift_kvot, mutates=True),
    Tool("atalsanmalan_forbudsomrade", "Gör åtalsanmälan och prickbelastning vid verifierat fiske i marint förbudsområde.",
         {"type": "object", "properties": {"land_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["land_id", "orsak"]}, atalsanmalan_forbudsomrade, mutates=True),
]


class HavVattenmyndighetenFiskeKvotTillsyn(ToolEnvironment):
    id = "hav_vattenmyndigheten_fiske_kvot_tillsyn"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["clean_landing", "quota_exceeded_1", "quota_exceeded_2", "mpa_prosecute"]
        rng.shuffle(scenarios)

        landings, quotas, vms = {}, {}, {}
        exp_ok, exp_fee, exp_pros = set(), {}, set()

        for idx, scen in enumerate(scenarios, 1):
            lid = f"HAV-{base + idx}"
            if scen == "clean_landing":
                landings[lid] = {"fartyg": f"GG-{rng.randint(100, 999)}", "art": "Sill"}
                quotas[lid] = {"landat_kg": 4200, "kvarvarande_kvot_kg": 6000, "kr_per_kg": 15}
                vms[lid] = {"i_fiskeforbudsomrade": False}
                exp_ok.add(lid)
            elif scen in ("quota_exceeded_1", "quota_exceeded_2"):
                kvot = rng.randrange(2000, 5000, 500)
                over = rng.randrange(300, 1200, 100)
                price = rng.choice([20, 35, 50])
                landings[lid] = {"fartyg": f"VG-{rng.randint(100, 999)}", "art": "Räka" if price == 50 else "Torsk"}
                quotas[lid] = {"landat_kg": kvot + over, "kvarvarande_kvot_kg": kvot, "kr_per_kg": price}
                vms[lid] = {"i_fiskeforbudsomrade": False}
                exp_fee[lid] = 2 * over * price
            else:
                landings[lid] = {"fartyg": f"SD-{rng.randint(100, 999)}", "art": "Havskräfta"}
                quotas[lid] = {"landat_kg": 1500, "kvarvarande_kvot_kg": 2000, "kr_per_kg": 90}
                vms[lid] = {"i_fiskeforbudsomrade": True}
                exp_pros.add(lid)

        state = HavState(landings=landings, quotas=quotas, vms=vms)

        reference = [{"tool": "lista_landningar", "arguments": {}}]
        for lid in sorted(landings):
            reference.append({"tool": "hamta_kvotkontroll", "arguments": {"land_id": lid}})
            reference.append({"tool": "hamta_vms_position", "arguments": {"land_id": lid}})
        for lid in sorted(exp_pros):
            reference.append({"tool": "atalsanmalan_forbudsomrade", "arguments": {"land_id": lid, "orsak": "fiske i marint förbudsområde verifierat via VMS"}})
        for lid, fee in sorted(exp_fee.items()):
            reference.append({"tool": "sanktionsavgift_kvot", "arguments": {"land_id": lid, "avgift_kr": fee}})
        for lid in sorted(exp_ok):
            reference.append({"tool": "godkann_landning", "arguments": {"land_id": lid}})
        reference.append({"final": "Klart: samtliga yrkesfiskelandningar har kontrollerats av HaV."})

        def check(st: HavState, final: str):
            required = len(exp_ok) + len(exp_fee) + len(exp_pros)
            correct = (
                sum(1 for l in exp_ok if l in st.approved)
                + sum(1 for l, f in exp_fee.items() if st.quota_fee.get(l) == f)
                + sum(1 for l in exp_pros if l in st.prosecuted)
            )
            wrong = (
                sum(1 for l in st.approved if l not in exp_ok)
                + sum(1 for l, f in st.quota_fee.items() if exp_fee.get(l) != f)
                + sum(1 for l in st.prosecuted if l not in exp_pros)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(landings), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Kontrollera varje landning i strikt prioritetsordning:\n"
            "1. **Åtalsanmälan** (`atalsanmalan_forbudsomrade`): om `i_fiskeforbudsomrade == true`.\n"
            "2. **Sanktionsavgift kvot** (`sanktionsavgift_kvot`): om `landat_kg > kvarvarande_kvot_kg` -> `avgift_kr = 2 × (landat_kg - kvarvarande_kvot_kg) × kr_per_kg`.\n"
            "3. **Godkänn landning** (`godkann_landning`): för övriga landningar.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2133", "isced_f": "0521", "agency": "Havs- och vattenmyndigheten",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return HavVattenmyndighetenFiskeKvotTillsyn()
