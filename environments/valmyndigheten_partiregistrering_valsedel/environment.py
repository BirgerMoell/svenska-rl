"""Valmyndigheten: registrering av partibeteckning (Vallagen), namnunderskrifter och förväxlingsbarhet (SSYK 3359, ISCED-F 0421).

Authentic Swedish Election Authority (Valmyndigheten) party-registration workflow (2 kap. Vallagen):
- Lists party registration applications (`lista_partiansokningar`)
- Checks verified voter signatures (`hamta_namnunderskrifter`: 1 500 riksdag, 100 region, 50 kommun)
- Checks confusing similarity against registered party names (`hamta_partiregister`: 2 kap. 3 § Vallagen)
- Actions: `registrera_partibeteckning`, `begar_komplettering_underskrifter`, `avsla_forvaxlingsbar`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Partiregistrering #{batch_no}, Valmyndigheten ({kommun}, {lan}), handläggare {clerk}: pröva {n} ansökningar om registrering av partibeteckning enligt 2 kap. vallagen.",
    "Valmyndigheten granskningsbunt #{batch_no} ({clerk}): kontrollera antal godkända namnunderskrifter (1 500 / 100 / 50) och förväxlingsbarhet mot befintliga partier.",
    "Ärendelista Valmyndigheten ({clerk}, {kommun}): registrera godkända partibeteckningar, begär komplettering av underskrifter eller avslå förväxlingsbara namn.",
]


@dataclass
class ValState:
    apps: dict
    sigs: dict
    registry: dict
    registered: set = field(default_factory=set)
    comp_req: set = field(default_factory=set)
    refused: set = field(default_factory=set)


def lista_partiansokningar(state: ValState):
    return [
        {
            "ans_id": aid,
            **a,
            "registrerad": aid in state.registered,
            "komplettering_begard": aid in state.comp_req,
            "avslag_forvaxlingsbar": aid in state.refused,
        }
        for aid, a in state.apps.items()
    ]


def hamta_namnunderskrifter(state: ValState, ans_id: str):
    if ans_id not in state.sigs:
        raise ToolError(f"okänt ans_id: {ans_id}")
    return {"ans_id": ans_id, **state.sigs[ans_id]}


def hamta_partiregister(state: ValState, ans_id: str):
    if ans_id not in state.registry:
        raise ToolError(f"okänt ans_id: {ans_id}")
    return {"ans_id": ans_id, **state.registry[ans_id]}


def registrera_partibeteckning(state: ValState, ans_id: str):
    if ans_id not in state.apps:
        raise ToolError(f"okänt ans_id: {ans_id}")
    state.registered.add(ans_id)
    state.comp_req.discard(ans_id)
    state.refused.discard(ans_id)
    return {"status": "registrerad", "ans_id": ans_id}


def begar_komplettering_underskrifter(state: ValState, ans_id: str, saknas_antal: int):
    if ans_id not in state.apps:
        raise ToolError(f"okänt ans_id: {ans_id}")
    if saknas_antal <= 0:
        raise ToolError("saknas_antal måste vara positivt")
    state.comp_req.add(ans_id)
    state.registered.discard(ans_id)
    state.refused.discard(ans_id)
    return {"status": "komplettering_begard", "ans_id": ans_id, "saknas_antal": int(saknas_antal)}


def avsla_forvaxlingsbar(state: ValState, ans_id: str, orsak: str):
    if ans_id not in state.apps:
        raise ToolError(f"okänt ans_id: {ans_id}")
    state.refused.add(ans_id)
    state.registered.discard(ans_id)
    state.comp_req.discard(ans_id)
    return {"status": "avslag_forvaxlingsbar", "ans_id": ans_id, "orsak": orsak}


TOOLS = [
    Tool("lista_partiansokningar", "Listar ansökningar med ans_id, sökt partibeteckning och valtyp ('riksdag', 'region', 'kommun').",
         {"type": "object", "properties": {}, "required": []}, lista_partiansokningar),
    Tool("hamta_namnunderskrifter", "Hämtar antal verifierade röstberättigade namnunderskrifter (godkanda_underskrifter: int).",
         {"type": "object", "properties": {"ans_id": {"type": "string"}}, "required": ["ans_id"]}, hamta_namnunderskrifter),
    Tool("hamta_partiregister", "Kontrollerar förväxlingsbarhet enligt 2 kap. 3 § vallagen (forvaxlingsbar: bool, befintligt_parti).",
         {"type": "object", "properties": {"ans_id": {"type": "string"}}, "required": ["ans_id"]}, hamta_partiregister),
    Tool("registrera_partibeteckning", "Registrerar partibeteckningen när både förväxlingsprövning och underskriftskrav är uppfyllda.",
         {"type": "object", "properties": {"ans_id": {"type": "string"}}, "required": ["ans_id"]}, registrera_partibeteckning, mutates=True),
    Tool("begar_komplettering_underskrifter", "Begär in resterande godkända namnunderskrifter (`krav - godkanda_underskrifter`).",
         {"type": "object", "properties": {"ans_id": {"type": "string"}, "saknas_antal": {"type": "integer"}},
          "required": ["ans_id", "saknas_antal"]}, begar_komplettering_underskrifter, mutates=True),
    Tool("avsla_forvaxlingsbar", "Avslår ansökan om beteckningen är förväxlingsbar med redan registrerat parti.",
         {"type": "object", "properties": {"ans_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["ans_id", "orsak"]}, avsla_forvaxlingsbar, mutates=True),
]


class ValmyndighetenPartiregistreringValsedel(ToolEnvironment):
    id = "valmyndigheten_partiregistrering_valsedel"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["reg_riksdag", "reg_kommun", "comp_region", "refuse_confusing"]
        rng.shuffle(scenarios)

        apps, sigs, registry = {}, {}, {}
        exp_reg, exp_comp, exp_ref = set(), {}, set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"VAL-{base + idx}"
            if scen == "reg_riksdag":
                apps[aid] = {"partibeteckning": f"Framtidsalliansen {idx}", "valtyp": "riksdag"}
                sigs[aid] = {"godkanda_underskrifter": rng.randint(1550, 2100)}
                registry[aid] = {"forvaxlingsbar": False, "befintligt_parti": None}
                exp_reg.add(aid)
            elif scen == "reg_kommun":
                apps[aid] = {"partibeteckning": f"Lokala {clerk.kommun}-listan", "valtyp": "kommun"}
                sigs[aid] = {"godkanda_underskrifter": rng.randint(55, 110)}
                registry[aid] = {"forvaxlingsbar": False, "befintligt_parti": None}
                exp_reg.add(aid)
            elif scen == "comp_region":
                have = rng.randint(60, 88)
                apps[aid] = {"partibeteckning": f"Regionpartiet {idx}", "valtyp": "region"}
                sigs[aid] = {"godkanda_underskrifter": have}
                registry[aid] = {"forvaxlingsbar": False, "befintligt_parti": None}
                exp_comp[aid] = 100 - have
            else:
                apps[aid] = {"partibeteckning": "Nya Socialdemokratiska Arbetarpartiet", "valtyp": "riksdag"}
                sigs[aid] = {"godkanda_underskrifter": 1800}
                registry[aid] = {"forvaxlingsbar": True, "befintligt_parti": "Arbetarepartiet-Socialdemokraterna"}
                exp_ref.add(aid)

        state = ValState(apps=apps, sigs=sigs, registry=registry)

        reference = [{"tool": "lista_partiansokningar", "arguments": {}}]
        for aid in sorted(apps):
            reference.append({"tool": "hamta_namnunderskrifter", "arguments": {"ans_id": aid}})
            reference.append({"tool": "hamta_partiregister", "arguments": {"ans_id": aid}})
        for aid in sorted(exp_ref):
            reference.append({"tool": "avsla_forvaxlingsbar", "arguments": {"ans_id": aid, "orsak": "förväxlingsbar enligt 2 kap. 3 § vallagen"}})
        for aid, miss in sorted(exp_comp.items()):
            reference.append({"tool": "begar_komplettering_underskrifter", "arguments": {"ans_id": aid, "saknas_antal": miss}})
        for aid in sorted(exp_reg):
            reference.append({"tool": "registrera_partibeteckning", "arguments": {"ans_id": aid}})
        reference.append({"final": "Klart: samtliga ansökningar om partibeteckning är prövade enligt vallagen."})

        def check(st: ValState, final: str):
            required = len(exp_reg) + len(exp_comp) + len(exp_ref)
            correct = (
                sum(1 for a in exp_reg if a in st.registered)
                + sum(1 for a in exp_comp if a in st.comp_req)
                + sum(1 for a in exp_ref if a in st.refused)
            )
            wrong = (
                sum(1 for a in st.registered if a not in exp_reg)
                + sum(1 for a in st.comp_req if a not in exp_comp)
                + sum(1 for a in st.refused if a not in exp_ref)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan i strikt ordning:\n"
            "- **Underskriftskrav (2 kap. 3 § vallagen)**: `riksdag` -> `1500`, `region` -> `100`, `kommun` -> `50`.\n"
            "1. **Avslag förväxlingsbar** (`avsla_forvaxlingsbar`): om `forvaxlingsbar == true`.\n"
            "2. **Begär komplettering** (`begar_komplettering_underskrifter`): om `godkanda_underskrifter < krav` (ange `saknas_antal = krav - godkanda_underskrifter`).\n"
            "3. **Registrera** (`registrera_partibeteckning`): för övriga ansökningar.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3359", "isced_f": "0421", "agency": "Valmyndigheten",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return ValmyndighetenPartiregistreringValsedel()
