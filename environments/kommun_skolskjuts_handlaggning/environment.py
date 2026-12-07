"""Kommunal utbildningsförvaltning: skolskjuts (10 kap. 32 § Skollagen), avståndskrav och trafikfarlig skolväg (SSYK 3359, ISCED-F 0111).

Authentic Swedish municipal education-office workflow (Skollagen 10 kap. 32 §):
- Lists school-transport applications (`lista_skolskjutsansokningar`)
- Fetches GIS walking distance & school choice (`hamta_avstand_och_val`: distance km vs F-3 >= 2 km, 4-6 >= 3 km, 7-9 >= 4 km; valt_annan_skola -> no cost-neutrality?)
- Fetches traffic-safety inspection (`hamta_trafikbedomning`: trafikfarlig_vag: bool, funktionsnedsattning: bool)
- Actions: `bevilja_skolskjuts`, `avsla_skolskjuts`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Skolskjutskö {kommun} kommun ({lan}), handläggare {clerk}, bunt #{batch_no}: pröva {n} ansökningar om skolskjuts enligt 10 kap. 32 § skollagen.",
    "Utbildningsförvaltningen #{batch_no} ({clerk}): kontrollera kommunens avståndsgränser (F–3: 2 km, 4–6: 3 km, 7–9: 4 km), trafikfarlig väg och val av annan skola.",
    "Handläggningslista Skolskjuts ({clerk}, {kommun}): besluta om bifall eller avslag på inkomna skolskjutsansökningar.",
]


@dataclass
class SkolskjutsState:
    apps: dict
    gis: dict
    traffic: dict
    granted: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_skolskjutsansokningar(state: SkolskjutsState):
    return [
        {
            "arende_id": aid,
            **a,
            "beviljad": aid in state.granted,
            "avslag": aid in state.denied,
        }
        for aid, a in state.apps.items()
    ]


def hamta_avstand_och_val(state: SkolskjutsState, arende_id: str):
    if arende_id not in state.gis:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.gis[arende_id]}


def hamta_trafikbedomning(state: SkolskjutsState, arende_id: str):
    if arende_id not in state.traffic:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.traffic[arende_id]}


def bevilja_skolskjuts(state: SkolskjutsState, arende_id: str, grund: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.granted.add(arende_id)
    state.denied.discard(arende_id)
    return {"status": "beviljad", "arende_id": arende_id, "grund": grund}


def avsla_skolskjuts(state: SkolskjutsState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.granted.discard(arende_id)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_skolskjutsansokningar", "Listar ansökningar om skolskjuts med arende_id, årskursgrupp ('F-3', '4-6', '7-9') och elev.",
         {"type": "object", "properties": {}, "required": []}, lista_skolskjutsansokningar),
    Tool("hamta_avstand_och_val", "Hämtar gångavstånd i km (avstand_km), om eleven valt annan skola än anvisad (vald_annan_skola: bool) och om extra kostnad uppstår (merkostnad_kommun: bool).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_avstand_och_val),
    Tool("hamta_trafikbedomning", "Hämtar trafikfarlig_vag (bool) och styrkt_funktionsnedsattning (bool).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_trafikbedomning),
    Tool("bevilja_skolskjuts", "Beviljar skolskjuts enligt 10 kap. 32 § skollagen.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "grund": {"type": "string"}},
          "required": ["arende_id", "grund"]}, bevilja_skolskjuts, mutates=True),
    Tool("avsla_skolskjuts", "Avslår ansökan om skolskjuts.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_skolskjuts, mutates=True),
]


class KommunSkolskjutsHandlaggning(ToolEnvironment):
    id = "kommun_skolskjuts_handlaggning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["grant_distance", "grant_traffic_danger", "deny_chosen_other_cost", "deny_short_safe"]
        rng.shuffle(scenarios)

        apps, gis, traffic = {}, {}, {}
        exp_gr, exp_den = set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"SKJ-{base + idx}"
            if scen == "grant_distance":
                grp = rng.choice(["F-3", "4-6", "7-9"])
                thr = {"F-3": 2.0, "4-6": 3.0, "7-9": 4.0}[grp]
                apps[aid] = {"elev": f"Elev {idx}", "arskursgrupp": grp}
                gis[aid] = {"avstand_km": round(thr + rng.uniform(0.5, 2.5), 1), "vald_annan_skola": False, "merkostnad_kommun": False}
                traffic[aid] = {"trafikfarlig_vag": False, "styrkt_funktionsnedsattning": False}
                exp_gr.add(aid)
            elif scen == "grant_traffic_danger":
                apps[aid] = {"elev": f"Elev {idx}", "arskursgrupp": "F-3"}
                gis[aid] = {"avstand_km": 1.3, "vald_annan_skola": False, "merkostnad_kommun": False}
                traffic[aid] = {"trafikfarlig_vag": True, "styrkt_funktionsnedsattning": False}
                exp_gr.add(aid)
            elif scen == "deny_chosen_other_cost":
                apps[aid] = {"elev": f"Elev {idx}", "arskursgrupp": "4-6"}
                gis[aid] = {"avstand_km": 5.2, "vald_annan_skola": True, "merkostnad_kommun": True}
                traffic[aid] = {"trafikfarlig_vag": False, "styrkt_funktionsnedsattning": False}
                exp_den.add(aid)
            else:
                apps[aid] = {"elev": f"Elev {idx}", "arskursgrupp": "7-9"}
                gis[aid] = {"avstand_km": round(rng.uniform(1.5, 3.4), 1), "vald_annan_skola": False, "merkostnad_kommun": False}
                traffic[aid] = {"trafikfarlig_vag": False, "styrkt_funktionsnedsattning": False}
                exp_den.add(aid)

        state = SkolskjutsState(apps=apps, gis=gis, traffic=traffic)

        reference = [{"tool": "lista_skolskjutsansokningar", "arguments": {}}]
        for aid in sorted(apps):
            reference.append({"tool": "hamta_avstand_och_val", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_trafikbedomning", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_den):
            reference.append({"tool": "avsla_skolskjuts", "arguments": {"arende_id": aid, "orsak": "uppfyller ej krav i 10 kap. 32 § skollagen"}})
        for aid in sorted(exp_gr):
            reference.append({"tool": "bevilja_skolskjuts", "arguments": {"arende_id": aid, "grund": "avstånd, trafikfarlig väg eller funktionsnedsättning"}})
        reference.append({"final": "Klart: samtliga skolskjutsansökningar har handlagts."})

        def check(st: SkolskjutsState, final: str):
            required = len(exp_gr) + len(exp_den)
            correct = (
                sum(1 for a in exp_gr if a in st.granted)
                + sum(1 for a in exp_den if a in st.denied)
            )
            wrong = (
                sum(1 for a in st.granted if a not in exp_gr)
                + sum(1 for a in st.denied if a not in exp_den)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan i strikt ordning:\n"
            "- **Avståndsgränser**: `F-3` >= `2.0 km`, `4-6` >= `3.0 km`, `7-9` >= `4.0 km`.\n"
            "1. **Avslag direkt** (`avsla_skolskjuts`): om `vald_annan_skola == true` och `merkostnad_kommun == true` (10 kap. 32 § 2 st. skollagen).\n"
            "2. **Bevilja** (`bevilja_skolskjuts`): om `avstand_km >= gräns` ELLER `trafikfarlig_vag == true` ELLER `styrkt_funktionsnedsattning == true`.\n"
            "3. **Avslag** (`avsla_skolskjuts`): för övriga ansökningar.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3359", "isced_f": "0111", "agency": "Utbildningsförvaltningen",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return KommunSkolskjutsHandlaggning()
