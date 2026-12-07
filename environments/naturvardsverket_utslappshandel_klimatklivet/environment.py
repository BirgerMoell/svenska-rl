"""Naturvårdsverket: Klimatklivet, CO2e-kostnadseffektivitet och EU:s statsstöd (SSYK 2133, ISCED-F 0521).

Authentic Swedish government agency workflow (Naturvårdsverket):
Cross-references Klimatklivet investment-grant applications (`lista_ansokningar`)
against:
- Verified lifetime CO2e reduction (`hamta_co2_kalkyl`: tons/year × lifetime -> kg CO2e)
- EU GBER state-aid caps (`hamta_statsstodsregler`: 50% small / 40% medium / 30% large enterprise)
- Cost-efficiency threshold (max 5.0 kr grant per reduced kg CO2e)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Klimatklivet Naturvårdsverket ({kommun}, {lan}), handläggare {officer}, utlysning #{batch_no}: pröva {n} ansökningar mot EU:s statsstödstak och klimatnytta per stödkrona.",
    "Stödprövning Klimatklivet #{batch_no} (Naturvårdsverket, {officer}): beräkna maximal tillåten stödandel (50/40/30 %) och kostnad per minskat kg CO2e.",
    "Beslutsomgång Naturvårdsverket ({officer}): bevilja begärt stöd, reducera till EU:s statsstödstak eller avslå projekt med otillräcklig klimateffekt.",
]


@dataclass
class NvState:
    apps: dict
    co2: dict
    rules: dict
    granted: dict = field(default_factory=dict)          # arende_id -> stod_kr
    reduced: dict = field(default_factory=dict)          # arende_id -> max_stod_kr
    denied: set = field(default_factory=set)


def lista_ansokningar(state: NvState):
    return [
        {
            "arende_id": aid,
            **a,
            "beviljat_kr": state.granted.get(aid),
            "reducerat_kr": state.reduced.get(aid),
            "avslag": aid in state.denied,
        }
        for aid, a in state.apps.items()
    ]


def hamta_co2_kalkyl(state: NvState, arende_id: str):
    if arende_id not in state.co2:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.co2[arende_id]}


def hamta_statsstodsregler(state: NvState):
    return dict(state.rules)


def bevilja_klimatstod(state: NvState, arende_id: str, stodbelopp_kr: int):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.granted[arende_id] = int(stodbelopp_kr)
    state.reduced.pop(arende_id, None)
    state.denied.discard(arende_id)
    return {"status": "beviljat", "arende_id": arende_id, "stodbelopp_kr": int(stodbelopp_kr)}


def reducera_till_statsstodstak(state: NvState, arende_id: str, max_stod_kr: int):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.reduced[arende_id] = int(max_stod_kr)
    state.granted.pop(arende_id, None)
    state.denied.discard(arende_id)
    return {"status": "reducerat_till_tak", "arende_id": arende_id, "max_stod_kr": int(max_stod_kr)}


def avsla_ansokan(state: NvState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.granted.pop(arende_id, None)
    state.reduced.pop(arende_id, None)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_ansokningar", "Listar Klimatklivet-ansökningar med företagsstorlek ('litet'/'medelstort'/'stort'), investeringskostnad (kr) och sökt stöd (kr).",
         {"type": "object", "properties": {}, "required": []}, lista_ansokningar),
    Tool("hamta_co2_kalkyl", "Hämtar verifierad utsläppsminskning i ton CO2e per år, livslängd (år) och om investeringen redan påbörjats (incitamentseffekt krävs!).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_co2_kalkyl),
    Tool("hamta_statsstodsregler", "Hämtar max stödandel (%) per företagsstorlek och max tillåten stödkostnad i kr per minskat kg CO2e.",
         {"type": "object", "properties": {}, "required": []}, hamta_statsstodsregler),
    Tool("bevilja_klimatstod", "Beviljar sökt stödbelopp när projektet klarar statsstödstak, incitamentseffekt och kostnadseffektivitet.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "stodbelopp_kr": {"type": "integer"}},
          "required": ["arende_id", "stodbelopp_kr"]}, bevilja_klimatstod, mutates=True),
    Tool("reducera_till_statsstodstak", "Beviljar men reducerar stödet till exakt statsstödstak (`round(investering * max_pct / 100)`) när sökt stöd överstiger taket.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "max_stod_kr": {"type": "integer"}},
          "required": ["arende_id", "max_stod_kr"]}, reducera_till_statsstodstak, mutates=True),
    Tool("avsla_ansokan", "Avslår ansökan om investeringen redan påbörjats eller om stödkostnaden överstiger max kr per kg CO2e.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_ansokan, mutates=True),
]


class NaturvardsverketUtslappshandelKlimatklivet(ToolEnvironment):
    id = "naturvardsverket_utslappshandel_klimatklivet"

    def generate(self, rng):
        officer = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        rules = {
            "max_stod_pct": {"litet": 50, "medelstort": 40, "stort": 30},
            "max_kr_per_kg_co2": 5.0,
        }

        scenarios = ["grant_full", "reduce_to_cap", "deny_started", "deny_low_co2"]
        rng.shuffle(scenarios)

        apps, co2 = {}, {}
        exp_grant, exp_red, exp_deny = {}, {}, set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"NV-{base + idx}"
            inv = rng.randrange(1000000, 4000000, 500000)

            if scen == "grant_full":
                size = "litet"
                asked = round(inv * 0.40)  # <= 50% cap
                apps[aid] = {"projekt": "Publika snabbladdare tunga fordon", "storlek": size, "investering_kr": inv, "sokt_stod_kr": asked}
                co2[aid] = {"ton_co2_per_ar": 120, "livslangd_ar": 10, "redan_paborjad": False}  # 1.2M kg -> ~0.3-1.3 kr/kg
                exp_grant[aid] = asked
            elif scen == "reduce_to_cap":
                size = "stort"
                cap = round(inv * 0.30)
                asked = round(inv * 0.45)  # exceeds 30% cap!
                apps[aid] = {"projekt": "Konvertering processpanna till bioenergi", "storlek": size, "investering_kr": inv, "sokt_stod_kr": asked}
                co2[aid] = {"ton_co2_per_ar": 150, "livslangd_ar": 10, "redan_paborjad": False}
                exp_red[aid] = cap
            elif scen == "deny_started":
                size = "medelstort"
                apps[aid] = {"projekt": "Biogasanläggning lantbruk", "storlek": size, "investering_kr": inv, "sokt_stod_kr": round(inv * 0.35)}
                co2[aid] = {"ton_co2_per_ar": 200, "livslangd_ar": 10, "redan_paborjad": True}  # violates incentive effect!
                exp_deny.add(aid)
            else:
                size = "litet"
                asked = round(inv * 0.50)
                apps[aid] = {"projekt": "Liten elbilspool", "storlek": size, "investering_kr": inv, "sokt_stod_kr": asked}
                co2[aid] = {"ton_co2_per_ar": 5, "livslangd_ar": 8, "redan_paborjad": False}  # 40 000 kg -> > 12 kr/kg!
                exp_deny.add(aid)

        state = NvState(apps=apps, co2=co2, rules=rules)

        reference = [
            {"tool": "lista_ansokningar", "arguments": {}},
            {"tool": "hamta_statsstodsregler", "arguments": {}},
        ]
        for aid in sorted(apps):
            reference.append({"tool": "hamta_co2_kalkyl", "arguments": {"arende_id": aid}})
        for aid, s in sorted(exp_grant.items()):
            reference.append({"tool": "bevilja_klimatstod", "arguments": {"arende_id": aid, "stodbelopp_kr": s}})
        for aid, c in sorted(exp_red.items()):
            reference.append({"tool": "reducera_till_statsstodstak", "arguments": {"arende_id": aid, "max_stod_kr": c}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_ansokan", "arguments": {"arende_id": aid, "orsak": "redan påbörjad eller för hög kostnad per kg CO2e"}})
        reference.append({"final": "Klart: samtliga Klimatklivet-ansökningar har prövats mot EU:s statsstödsregler och klimatnytta."})

        def check(st: NvState, final: str):
            required = len(exp_grant) + len(exp_red) + len(exp_deny)
            correct = (
                sum(1 for aid, s in exp_grant.items() if st.granted.get(aid) == s)
                + sum(1 for aid, c in exp_red.items() if st.reduced.get(aid) == c)
                + sum(1 for aid in exp_deny if aid in st.denied)
            )
            wrong = (
                sum(1 for aid, s in st.granted.items() if exp_grant.get(aid) != s)
                + sum(1 for aid, c in st.reduced.items() if exp_red.get(aid) != c)
                + sum(1 for aid in st.denied if aid not in exp_deny)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=officer.kommun, lan=officer.lan, officer=officer.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan i följande prioritetsordning:\n"
            "1. **Avslag incitamentseffekt** (`avsla_ansokan`): om `redan_paborjad == true`.\n"
            "2. Beräkna max tillåtet stöd `tak_kr = round(investering_kr × max_stod_pct[storlek] / 100)` och faktiskt stöd `effektivt_stod = min(sokt_stod_kr, tak_kr)`.\n"
            "3. Beräkna total utsläppsminskning i kg: `total_kg = ton_co2_per_ar × livslangd_ar × 1000`. Om `effektivt_stod / total_kg > max_kr_per_kg_co2` -> `avsla_ansokan`.\n"
            "4. Annars: om `sokt_stod_kr > tak_kr` -> `reducera_till_statsstodstak(tak_kr)`, annars `bevilja_klimatstod(sokt_stod_kr)`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=18,
            meta={"ssyk_code": "2133", "isced_f": "0521", "agency": "Naturvårdsverket",
                  "persona_uuids": [officer.uuid], "level": "hard"},
        )


def create():
    return NaturvardsverketUtslappshandelKlimatklivet()
