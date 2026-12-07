"""Energimyndigheten: godkännande av elproduktionsanläggning för ursprungsgarantier (Cesar) (SSYK 2149, ISCED-F 0713).

Authentic Swedish Energy Agency (Energimyndigheten) workflow:
- Lists renewable facility applications (`lista_anlaggningsansokningar`)
- Fetches grid operator hourly-metering verification (`hamta_natagarbekraftelse`)
- Fetches sustainability certificate for biomass/biogas (`hamta_hallbarhetsbesked`)
- Actions: `godkann_anlaggning` (with verified MWh quota), `begar_komplettering`, `avsla_ansokan`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Cesar-bunt #{batch_no}, Energimyndigheten ({kommun}, {lan}), handläggare {clerk}: pröva {n} ansökningar om godkännande för ursprungsgarantier (UG).",
    "Ursprungsgarantier #{batch_no} (Energimyndigheten, {clerk}): stäm av nätägarens timmätning och hållbarhetsbesked för biobränsle innan beslut.",
    "Handläggningslista Energimyndigheten ({clerk}, {kommun}): godkänn produktionsanläggningar med fastställd godkänd årsproduktion (MWh), begär komplettering eller avslå.",
]


@dataclass
class EmState:
    apps: dict
    grid: dict
    sustain: dict
    approved: dict = field(default_factory=dict)    # anl_id -> godkand_mwh
    comp_req: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_anlaggningsansokningar(state: EmState):
    return [
        {
            "anl_id": aid,
            **a,
            "godkand_mwh": state.approved.get(aid),
            "komplettering_begard": aid in state.comp_req,
            "avslag": aid in state.denied,
        }
        for aid, a in state.apps.items()
    ]


def hamta_natagarbekraftelse(state: EmState, anl_id: str):
    if anl_id not in state.grid:
        raise ToolError(f"okänt anl_id: {anl_id}")
    return {"anl_id": anl_id, **state.grid[anl_id]}


def hamta_hallbarhetsbesked(state: EmState, anl_id: str):
    if anl_id not in state.sustain:
        raise ToolError(f"okänt anl_id: {anl_id}")
    return {"anl_id": anl_id, **state.sustain[anl_id]}


def godkann_anlaggning(state: EmState, anl_id: str, godkand_mwh: int):
    if anl_id not in state.apps:
        raise ToolError(f"okänt anl_id: {anl_id}")
    if godkand_mwh <= 0:
        raise ToolError("godkand_mwh måste vara positivt")
    state.approved[anl_id] = int(godkand_mwh)
    state.comp_req.discard(anl_id)
    state.denied.discard(anl_id)
    return {"status": "godkand", "anl_id": anl_id, "godkand_mwh": int(godkand_mwh)}


def begar_komplettering(state: EmState, anl_id: str, handling: str):
    if anl_id not in state.apps:
        raise ToolError(f"okänt anl_id: {anl_id}")
    state.comp_req.add(anl_id)
    state.approved.pop(anl_id, None)
    state.denied.discard(anl_id)
    return {"status": "komplettering_begard", "anl_id": anl_id, "handling": handling}


def avsla_ansokan(state: EmState, anl_id: str, orsak: str):
    if anl_id not in state.apps:
        raise ToolError(f"okänt anl_id: {anl_id}")
    state.denied.add(anl_id)
    state.approved.pop(anl_id, None)
    state.comp_req.discard(anl_id)
    return {"status": "avslag", "anl_id": anl_id, "orsak": orsak}


TOOLS = [
    Tool("lista_anlaggningsansokningar", "Listar ansökningar i Cesar med anl_id, kraftslag ('sol', 'vind', 'biobransle', 'fossil') och beräknad årsproduktion (MWh).",
         {"type": "object", "properties": {}, "required": []}, lista_anlaggningsansokningar),
    Tool("hamta_natagarbekraftelse", "Hämtar nätägarens intyg om timmätning och uppmätt nettoinmatning (MWh, efter egenförbrukning).",
         {"type": "object", "properties": {"anl_id": {"type": "string"}}, "required": ["anl_id"]}, hamta_natagarbekraftelse),
    Tool("hamta_hallbarhetsbesked", "Kontrollerar giltigt hållbarhetsbesked (krävs för biobränsleanläggningar >= 2 MW).",
         {"type": "object", "properties": {"anl_id": {"type": "string"}}, "required": ["anl_id"]}, hamta_hallbarhetsbesked),
    Tool("godkann_anlaggning", "Godkänner anläggningen för ursprungsgarantier med exakt verifierad årsproduktion (netto_mwh).",
         {"type": "object", "properties": {"anl_id": {"type": "string"}, "godkand_mwh": {"type": "integer"}},
          "required": ["anl_id", "godkand_mwh"]}, godkann_anlaggning, mutates=True),
    Tool("begar_komplettering", "Begär in saknad nätägare-timmätning eller saknat hållbarhetsbesked.",
         {"type": "object", "properties": {"anl_id": {"type": "string"}, "handling": {"type": "string"}},
          "required": ["anl_id", "handling"]}, begar_komplettering, mutates=True),
    Tool("avsla_ansokan", "Avslår ansökan för ej berättigad energikälla (t.ex. fossil produktion utan förnybar andel).",
         {"type": "object", "properties": {"anl_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["anl_id", "orsak"]}, avsla_ansokan, mutates=True),
]


class EnergimyndighetenElcertifikatUrsprungsgaranti(ToolEnvironment):
    id = "energimyndigheten_elcertifikat_ursprungsgaranti"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["approve_wind_or_solar", "approve_bio_with_cert", "comp_missing_sustain_or_meter", "deny_fossil"]
        rng.shuffle(scenarios)

        apps, grid, sustain = {}, {}, {}
        exp_app, exp_comp, exp_deny = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"CES-{base + idx}"
            if scen == "approve_wind_or_solar":
                brutto = rng.randrange(1200, 8000, 200)
                egen = rng.randrange(40, 200, 20)
                apps[aid] = {"kraftslag": rng.choice(["vind", "sol"]), "effekt_mw": round(rng.uniform(1.5, 6.0), 1), "brutto_mwh": brutto}
                grid[aid] = {"timmatning_godkand": True, "netto_mwh": brutto - egen}
                sustain[aid] = {"kravs": False, "giltigt_besked": False}
                exp_app[aid] = brutto - egen
            elif scen == "approve_bio_with_cert":
                brutto = rng.randrange(3000, 12000, 500)
                egen = rng.randrange(200, 600, 50)
                apps[aid] = {"kraftslag": "biobransle", "effekt_mw": round(rng.uniform(2.5, 8.0), 1), "brutto_mwh": brutto}
                grid[aid] = {"timmatning_godkand": True, "netto_mwh": brutto - egen}
                sustain[aid] = {"kravs": True, "giltigt_besked": True}
                exp_app[aid] = brutto - egen
            elif scen == "comp_missing_sustain_or_meter":
                if rng.random() < 0.5:
                    apps[aid] = {"kraftslag": "biobransle", "effekt_mw": 4.5, "brutto_mwh": 6000}
                    grid[aid] = {"timmatning_godkand": True, "netto_mwh": 5600}
                    sustain[aid] = {"kravs": True, "giltigt_besked": False}
                else:
                    apps[aid] = {"kraftslag": "sol", "effekt_mw": 1.2, "brutto_mwh": 1100}
                    grid[aid] = {"timmatning_godkand": False, "netto_mwh": None}
                    sustain[aid] = {"kravs": False, "giltigt_besked": False}
                exp_comp.add(aid)
            else:
                apps[aid] = {"kraftslag": "fossil", "effekt_mw": 5.0, "brutto_mwh": 9000}
                grid[aid] = {"timmatning_godkand": True, "netto_mwh": 8500}
                sustain[aid] = {"kravs": False, "giltigt_besked": False}
                exp_deny.add(aid)

        state = EmState(apps=apps, grid=grid, sustain=sustain)

        reference = [{"tool": "lista_anlaggningsansokningar", "arguments": {}}]
        for aid in sorted(apps):
            reference.append({"tool": "hamta_natagarbekraftelse", "arguments": {"anl_id": aid}})
            reference.append({"tool": "hamta_hallbarhetsbesked", "arguments": {"anl_id": aid}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_ansokan", "arguments": {"anl_id": aid, "orsak": "fossil energikälla ej berättigad till förnybara UG"}})
        for aid in sorted(exp_comp):
            reference.append({"tool": "begar_komplettering", "arguments": {"anl_id": aid, "handling": "timmätning eller hållbarhetsbesked"}})
        for aid, mwh in sorted(exp_app.items()):
            reference.append({"tool": "godkann_anlaggning", "arguments": {"anl_id": aid, "godkand_mwh": mwh}})
        reference.append({"final": "Klart: samtliga Cesar-ansökningar har prövats."})

        def check(st: EmState, final: str):
            required = len(exp_app) + len(exp_comp) + len(exp_deny)
            correct = (
                sum(1 for a, m in exp_app.items() if st.approved.get(a) == m)
                + sum(1 for a in exp_comp if a in st.comp_req)
                + sum(1 for a in exp_deny if a in st.denied)
            )
            wrong = (
                sum(1 for a, m in st.approved.items() if exp_app.get(a) != m)
                + sum(1 for a in st.comp_req if a not in exp_comp)
                + sum(1 for a in st.denied if a not in exp_deny)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan i följande ordning:\n"
            "1. **Avslag** (`avsla_ansokan`): om `kraftslag == \"fossil\"`.\n"
            "2. **Begär komplettering** (`begar_komplettering`): om `timmatning_godkand == false` ELLER (`kraftslag == \"biobransle\"` och `effekt_mw >= 2.0` och `giltigt_besked == false`).\n"
            "3. **Godkänn** (`godkann_anlaggning`): ange nätägarens verifierade `netto_mwh` (inte `brutto_mwh`).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2149", "isced_f": "0713", "agency": "Energimyndigheten",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return EnergimyndighetenElcertifikatUrsprungsgaranti()
