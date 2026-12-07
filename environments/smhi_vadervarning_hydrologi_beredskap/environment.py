"""SMHI: konsekvensbaserade väder- och vattenvarningar (gul/orange/röd varning) (SSYK 2112, ISCED-F 0532).

Authentic Swedish Meteorological and Hydrological Institute (SMHI) warning-desk workflow:
- Lists active regional weather/flood sectors (`lista_varningsomraden`)
- Fetches meteorological/hydrological forecast (`hamta_prognosdata`: vindby_ms, sno_24h_cm, flode_aterkomsttid_ar)
- Fetches regional impact briefing from Länsstyrelsen (`hamta_konsekvensbedomning`: samhallspaverkan 'ingen', 'måttlig', 'allvarlig', 'mycket_allvarlig')
- Actions: `ingen_varning`, `utfarda_varning` (nivå: 'gul', 'orange', 'rod').
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Varningstjänsten SMHI ({kommun}, {lan}), vakthavande meteorolog {clerk}, pass #{batch_no}: fastställ konsekvensbaserade vädervarningar för {n} distrikt.",
    "SMHI varningsberedning #{batch_no} ({clerk}): väg samman vindbyar (m/s), återkomsttid för höga flöden och regional samhällspåverkan (gul / orange / röd).",
    "Vakthavandelista SMHI ({clerk}, {kommun}): utfärda gul, orange eller röd varning eller avstå varning för samtliga distrikt.",
]


@dataclass
class SmhiState:
    sectors: dict
    forecast: dict
    impact: dict
    no_warn: set = field(default_factory=set)
    warned: dict = field(default_factory=dict)  # omr_id -> 'gul' | 'orange' | 'rod'


def lista_varningsomraden(state: SmhiState):
    return [
        {
            "omr_id": oid,
            **s,
            "ingen_varning": oid in state.no_warn,
            "utfardad_varning": state.warned.get(oid),
        }
        for oid, s in state.sectors.items()
    ]


def hamta_prognosdata(state: SmhiState, omr_id: str):
    if omr_id not in state.forecast:
        raise ToolError(f"okänt omr_id: {omr_id}")
    return {"omr_id": omr_id, **state.forecast[omr_id]}


def hamta_konsekvensbedomning(state: SmhiState, omr_id: str):
    if omr_id not in state.impact:
        raise ToolError(f"okänt omr_id: {omr_id}")
    return {"omr_id": omr_id, **state.impact[omr_id]}


def ingen_varning(state: SmhiState, omr_id: str):
    if omr_id not in state.sectors:
        raise ToolError(f"okänt omr_id: {omr_id}")
    state.no_warn.add(omr_id)
    state.warned.pop(omr_id, None)
    return {"status": "ingen_varning", "omr_id": omr_id}


def utfarda_varning(state: SmhiState, omr_id: str, niva: str):
    if omr_id not in state.sectors:
        raise ToolError(f"okänt omr_id: {omr_id}")
    if niva not in {"gul", "orange", "rod"}:
        raise ToolError("niva måste vara 'gul', 'orange' eller 'rod'")
    state.warned[omr_id] = niva
    state.no_warn.discard(omr_id)
    return {"status": "varning_utfardad", "omr_id": omr_id, "niva": niva}


TOOLS = [
    Tool("lista_varningsomraden", "Listar bevakade väder-/vattendistrikt med omr_id och region.",
         {"type": "object", "properties": {}, "required": []}, lista_varningsomraden),
    Tool("hamta_prognosdata", "Hämtar prognostiserade vindbyar (vindby_ms) och vattenflödets återkomsttid i år (flode_aterkomsttid_ar).",
         {"type": "object", "properties": {"omr_id": {"type": "string"}}, "required": ["omr_id"]}, hamta_prognosdata),
    Tool("hamta_konsekvensbedomning", "Hämtar Länsstyrelsens samordnade bedömning av förväntad samhällspåverkan ('ingen', 'mattlig', 'allvarlig', 'mycket_allvarlig').",
         {"type": "object", "properties": {"omr_id": {"type": "string"}}, "required": ["omr_id"]}, hamta_konsekvensbedomning),
    Tool("ingen_varning", "Avstår från att utfärda varning när tröskelvärden och samhällspåverkan är låga.",
         {"type": "object", "properties": {"omr_id": {"type": "string"}}, "required": ["omr_id"]}, ingen_varning, mutates=True),
    Tool("utfarda_varning", "Utfärdar konsekvensbaserad väder-/vattenvarning med niva 'gul', 'orange' eller 'rod'.",
         {"type": "object", "properties": {"omr_id": {"type": "string"}, "niva": {"type": "string"}},
          "required": ["omr_id", "niva"]}, utfarda_varning, mutates=True),
]


class SmhiVadervarningHydrologiBeredskap(ToolEnvironment):
    id = "smhi_vadervarning_hydrologi_beredskap"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        dists = ["Skåne kust", "Västra Götaland inland", "Västernorrland älvdal", "Norrbotten fjäll"]
        rng.shuffle(dists)

        scenarios = ["none", "gul", "orange", "rod"]
        rng.shuffle(scenarios)

        sectors, forecast, impact = {}, {}, {}
        exp_none, exp_warn = set(), {}

        for idx, scen in enumerate(scenarios, 1):
            oid = f"SMHI-{base + idx}"
            sectors[oid] = {"distrikt": dists[idx - 1]}
            if scen == "none":
                forecast[oid] = {"vindby_ms": rng.randint(12, 18), "flode_aterkomsttid_ar": 1}
                impact[oid] = {"samhallspaverkan": "ingen"}
                exp_none.add(oid)
            elif scen == "gul":
                forecast[oid] = {"vindby_ms": rng.randint(21, 24), "flode_aterkomsttid_ar": 2}
                impact[oid] = {"samhallspaverkan": "mattlig"}
                exp_warn[oid] = "gul"
            elif scen == "orange":
                forecast[oid] = {"vindby_ms": rng.randint(25, 29), "flode_aterkomsttid_ar": 15}
                impact[oid] = {"samhallspaverkan": "allvarlig"}
                exp_warn[oid] = "orange"
            else:
                forecast[oid] = {"vindby_ms": rng.randint(32, 38), "flode_aterkomsttid_ar": 50}
                impact[oid] = {"samhallspaverkan": "mycket_allvarlig"}
                exp_warn[oid] = "rod"

        state = SmhiState(sectors=sectors, forecast=forecast, impact=impact)

        reference = [{"tool": "lista_varningsomraden", "arguments": {}}]
        for oid in sorted(sectors):
            reference.append({"tool": "hamta_prognosdata", "arguments": {"omr_id": oid}})
            reference.append({"tool": "hamta_konsekvensbedomning", "arguments": {"omr_id": oid}})
        for oid in sorted(exp_none):
            reference.append({"tool": "ingen_varning", "arguments": {"omr_id": oid}})
        for oid, lvl in sorted(exp_warn.items()):
            reference.append({"tool": "utfarda_varning", "arguments": {"omr_id": oid, "niva": lvl}})
        reference.append({"final": "Klart: SMHI:s konsekvensbaserade väder- och vattenvarningar har fastställts."})

        def check(st: SmhiState, final: str):
            required = len(exp_none) + len(exp_warn)
            correct = (
                sum(1 for o in exp_none if o in st.no_warn)
                + sum(1 for o, l in exp_warn.items() if st.warned.get(o) == l)
            )
            wrong = (
                sum(1 for o in st.no_warn if o not in exp_none)
                + sum(1 for o, l in st.warned.items() if exp_warn.get(o) != l)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(sectors), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Fastställ varningsnivå för varje distrikt (högsta uppfyllda nivå gäller):\n"
            "1. **Röd varning** (`utfarda_varning(niva='rod')`): om `vindby_ms >= 30`, `flode_aterkomsttid_ar >= 50` eller `samhallspaverkan == \"mycket_allvarlig\"`.\n"
            "2. **Orange varning** (`utfarda_varning(niva='orange')`): om `vindby_ms >= 25`, `flode_aterkomsttid_ar >= 10` eller `samhallspaverkan == \"allvarlig\"`.\n"
            "3. **Gul varning** (`utfarda_varning(niva='gul')`): om `vindby_ms >= 21`, `flode_aterkomsttid_ar >= 2` eller `samhallspaverkan == \"mattlig\"`.\n"
            "4. **Ingen varning** (`ingen_varning`): i övriga fall.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2112", "isced_f": "0532", "agency": "SMHI",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return SmhiVadervarningHydrologiBeredskap()
