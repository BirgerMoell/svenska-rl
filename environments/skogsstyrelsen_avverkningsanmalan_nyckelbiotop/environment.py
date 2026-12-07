"""Skogsstyrelsen: avverkningsanmälan (SVL), nyckelbiotop, artskydd och fjällnära skog (SSYK 2132, ISCED-F 0821).

Authentic Swedish Forest Agency (Skogsstyrelsen) logging-notification workflow:
- Lists logging notifications (`lista_avverkningsanmalningar`)
- Fetches GIS nature-value & protected-species overlay (`hamta_naturvardskarta`: nyckelbiotop / fridlyst art)
- Fetches forest-zone & cultural-heritage check (`hamta_skogszon`: fjällnära skog / fornlämning)
- Actions: `forbud_artskydd_biotop`, `krav_tillstand_fjallnara`, `forelaggande_hansyn`, `godkann_avverkning`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Avverkningskö Skogsstyrelsen ({kommun}, {lan}), skogskonsulent {clerk}, bunt #{batch_no}: granska {n} avverkningsanmälningar enligt skogsvårdslagen (SVL) och artskyddsförordningen.",
    "6-veckorsgranskning #{batch_no} (Skogsstyrelsen, {clerk}): stäm av avverkningsområden mot nyckelbiotoper, fridlysta arter, fornlämningar och fjällnära gräns.",
    "Handläggarlista Skogsstyrelsen ({clerk}, {kommun}): meddela avverkningsförbud, hänvisa fjällnära tillstånd, förelägg om hänsyn eller godkänn anmälan.",
]


@dataclass
class SkogState:
    notices: dict
    gis: dict
    zones: dict
    banned: set = field(default_factory=set)
    fjall_req: set = field(default_factory=set)
    hansyn: set = field(default_factory=set)
    approved: set = field(default_factory=set)


def lista_avverkningsanmalningar(state: SkogState):
    return [
        {
            "anm_id": aid,
            **n,
            "forbud": aid in state.banned,
            "krav_fjallnara_tillstand": aid in state.fjall_req,
            "forelaggande_hansyn": aid in state.hansyn,
            "godkand": aid in state.approved,
        }
        for aid, n in state.notices.items()
    ]


def hamta_naturvardskarta(state: SkogState, anm_id: str):
    if anm_id not in state.gis:
        raise ToolError(f"okänt anm_id: {anm_id}")
    return {"anm_id": anm_id, **state.gis[anm_id]}


def hamta_skogszon(state: SkogState, anm_id: str):
    if anm_id not in state.zones:
        raise ToolError(f"okänt anm_id: {anm_id}")
    return {"anm_id": anm_id, **state.zones[anm_id]}


def forbud_artskydd_biotop(state: SkogState, anm_id: str, orsak: str):
    if anm_id not in state.notices:
        raise ToolError(f"okänt anm_id: {anm_id}")
    state.banned.add(anm_id)
    state.fjall_req.discard(anm_id)
    state.hansyn.discard(anm_id)
    state.approved.discard(anm_id)
    return {"status": "forbud", "anm_id": anm_id, "orsak": orsak}


def krav_tillstand_fjallnara(state: SkogState, anm_id: str):
    if anm_id not in state.notices:
        raise ToolError(f"okänt anm_id: {anm_id}")
    state.fjall_req.add(anm_id)
    state.banned.discard(anm_id)
    state.hansyn.discard(anm_id)
    state.approved.discard(anm_id)
    return {"status": "krav_fjallnara_tillstand", "anm_id": anm_id}


def forelaggande_hansyn(state: SkogState, anm_id: str, atgard: str):
    if anm_id not in state.notices:
        raise ToolError(f"okänt anm_id: {anm_id}")
    state.hansyn.add(anm_id)
    state.banned.discard(anm_id)
    state.fjall_req.discard(anm_id)
    state.approved.discard(anm_id)
    return {"status": "forelaggande_hansyn", "anm_id": anm_id, "atgard": atgard}


def godkann_avverkning(state: SkogState, anm_id: str):
    if anm_id not in state.notices:
        raise ToolError(f"okänt anm_id: {anm_id}")
    state.approved.add(anm_id)
    state.banned.discard(anm_id)
    state.fjall_req.discard(anm_id)
    state.hansyn.discard(anm_id)
    return {"status": "godkand", "anm_id": anm_id}


TOOLS = [
    Tool("lista_avverkningsanmalningar", "Listar inkomna avverkningsanmälningar med anm_id, skogsägare och areal (ha).",
         {"type": "object", "properties": {}, "required": []}, lista_avverkningsanmalningar),
    Tool("hamta_naturvardskarta", "Kontrollerar överlapp med nyckelbiotop/skyddad art (artskydd_konflikt: bool) och kantzon vid vattendrag (vattendrag_kantzon: bool).",
         {"type": "object", "properties": {"anm_id": {"type": "string"}}, "required": ["anm_id"]}, hamta_naturvardskarta),
    Tool("hamta_skogszon", "Kontrollerar om området ligger i fjällnära skog (fjallnara_skog: bool) eller berör känd fornlämning (fornlamning: bool).",
         {"type": "object", "properties": {"anm_id": {"type": "string"}}, "required": ["anm_id"]}, hamta_skogszon),
    Tool("forbud_artskydd_biotop", "Meddelar avverkningsförbud enligt 12 kap. 6 § MB / artskyddsförordningen vid artskyddskonflikt.",
         {"type": "object", "properties": {"anm_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["anm_id", "orsak"]}, forbud_artskydd_biotop, mutates=True),
    Tool("krav_tillstand_fjallnara", "Avvisar enkel anmälan och kräver tillståndsansökan för avverkning i fjällnära skog (15 § SVL).",
         {"type": "object", "properties": {"anm_id": {"type": "string"}}, "required": ["anm_id"]}, krav_tillstand_fjallnara, mutates=True),
    Tool("forelaggande_hansyn", "Förelägger om skyddszon/hänsyn vid vattendrag eller fornlämning innan avverkning får ske.",
         {"type": "object", "properties": {"anm_id": {"type": "string"}, "atgard": {"type": "string"}},
          "required": ["anm_id", "atgard"]}, forelaggande_hansyn, mutates=True),
    Tool("godkann_avverkning", "Lämnar avverkningsanmälan utan vidare åtgärd efter 6-veckorsgranskning.",
         {"type": "object", "properties": {"anm_id": {"type": "string"}}, "required": ["anm_id"]}, godkann_avverkning, mutates=True),
]


class SkogsstyrelsenAvverkningsanmalanNyckelbiotop(ToolEnvironment):
    id = "skogsstyrelsen_avverkningsanmalan_nyckelbiotop"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["artskydd_ban", "fjallnara_permit", "hansyn_water_or_forn", "clean_approve"]
        rng.shuffle(scenarios)

        notices, gis, zones = {}, {}, {}
        exp_ban, exp_fj, exp_han, exp_ok = set(), set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            aid = f"SKG-{base + idx}"
            owner = sample_persona(rng, split=self._split)
            uuids.append(owner.uuid)
            ha = round(rng.uniform(2.5, 24.0), 1)
            notices[aid] = {"skogsagare": owner.name, "areal_ha": ha}

            if scen == "artskydd_ban":
                gis[aid] = {"artskydd_konflikt": True, "vattendrag_kantzon": False, "art": "Tjäderspelplats / nyckelbiotop"}
                zones[aid] = {"fjallnara_skog": False, "fornlamning": False}
                exp_ban.add(aid)
            elif scen == "fjallnara_permit":
                gis[aid] = {"artskydd_konflikt": False, "vattendrag_kantzon": False, "art": None}
                zones[aid] = {"fjallnara_skog": True, "fornlamning": False}
                exp_fj.add(aid)
            elif scen == "hansyn_water_or_forn":
                is_water = rng.random() < 0.5
                gis[aid] = {"artskydd_konflikt": False, "vattendrag_kantzon": is_water, "art": None}
                zones[aid] = {"fjallnara_skog": False, "fornlamning": not is_water}
                exp_han.add(aid)
            else:
                gis[aid] = {"artskydd_konflikt": False, "vattendrag_kantzon": False, "art": None}
                zones[aid] = {"fjallnara_skog": False, "fornlamning": False}
                exp_ok.add(aid)

        state = SkogState(notices=notices, gis=gis, zones=zones)

        reference = [{"tool": "lista_avverkningsanmalningar", "arguments": {}}]
        for aid in sorted(notices):
            reference.append({"tool": "hamta_naturvardskarta", "arguments": {"anm_id": aid}})
            reference.append({"tool": "hamta_skogszon", "arguments": {"anm_id": aid}})
        for aid in sorted(exp_ban):
            reference.append({"tool": "forbud_artskydd_biotop", "arguments": {"anm_id": aid, "orsak": "artskyddskonflikt / nyckelbiotop"}})
        for aid in sorted(exp_fj):
            reference.append({"tool": "krav_tillstand_fjallnara", "arguments": {"anm_id": aid}})
        for aid in sorted(exp_han):
            reference.append({"tool": "forelaggande_hansyn", "arguments": {"anm_id": aid, "atgard": "skyddszon vid vattendrag eller fornlämning"}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "godkann_avverkning", "arguments": {"anm_id": aid}})
        reference.append({"final": "Klart: samtliga avverkningsanmälningar hos Skogsstyrelsen har prövats."})

        def check(st: SkogState, final: str):
            required = len(exp_ban) + len(exp_fj) + len(exp_han) + len(exp_ok)
            correct = (
                sum(1 for a in exp_ban if a in st.banned)
                + sum(1 for a in exp_fj if a in st.fjall_req)
                + sum(1 for a in exp_han if a in st.hansyn)
                + sum(1 for a in exp_ok if a in st.approved)
            )
            wrong = (
                sum(1 for a in st.banned if a not in exp_ban)
                + sum(1 for a in st.fjall_req if a not in exp_fj)
                + sum(1 for a in st.hansyn if a not in exp_han)
                + sum(1 for a in st.approved if a not in exp_ok)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(notices), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje avverkningsanmälan i strikt prioritetsordning:\n"
            "1. **Avverkningsförbud** (`forbud_artskydd_biotop`): om `artskydd_konflikt == true`.\n"
            "2. **Krav på tillstånd i fjällnära skog** (`krav_tillstand_fjallnara`): om `fjallnara_skog == true`.\n"
            "3. **Föreläggande om hänsyn** (`forelaggande_hansyn`): om `vattendrag_kantzon == true` ELLER `fornlamning == true`.\n"
            "4. **Godkänn avverkning** (`godkann_avverkning`): för övriga anmälningar.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2132", "isced_f": "0821", "agency": "Skogsstyrelsen",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return SkogsstyrelsenAvverkningsanmalanNyckelbiotop()
