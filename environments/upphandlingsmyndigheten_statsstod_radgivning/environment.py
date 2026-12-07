"""Upphandlingsmyndigheten (UHM): statsstödsprövning (Art. 107.1 FEUF), GBER och EU-anmälan (SSYK 2615, ISCED-F 0421).

Authentic National Agency for Public Procurement (Upphandlingsmyndigheten) state-aid advisory workflow:
- Lists municipal/regional support proposals (`lista_statsstodsfragor`)
- Fetches the 4 cumulative Art. 107.1 FEUF criteria (`hamta_feuf107_kriterier`: offentliga_medel, selektiv_gynnande, snedvrider_konkurrens, samhandelspaverkan_eu)
- Checks GBER / de minimis exemption (`hamta_gber_undantag`)
- Actions: `ej_statsstod`, `godkant_gber_undantag`, `krav_eu_anmalan`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Statsstödsrådgivning #{batch_no}, Upphandlingsmyndigheten ({kommun}, {lan}), jurist {clerk}: bedöm {n} kommunala stödåtgärder enligt art. 107.1 FEUF och GBER.",
    "UHM-beredning #{batch_no} ({clerk}): pröva samtliga fyra kumulativa statsstödskriterier samt gruppundantag (GBER) innan kommunalt beslut.",
    "Ärendelista Upphandlingsmyndigheten ({clerk}, {kommun}): bedöm ej statsstöd, GBER-undantag eller krav på förhandsanmälan till EU-kommissionen.",
]


@dataclass
class UhmState:
    cases: dict
    criteria: dict
    gber: dict
    no_aid: set = field(default_factory=set)
    gber_ok: set = field(default_factory=set)
    eu_notify: set = field(default_factory=set)


def lista_statsstodsfragor(state: UhmState):
    return [
        {
            "uhm_id": uid,
            **c,
            "ej_statsstod": uid in state.no_aid,
            "gber_undantag": uid in state.gber_ok,
            "krav_eu_anmalan": uid in state.eu_notify,
        }
        for uid, c in state.cases.items()
    ]


def hamta_feuf107_kriterier(state: UhmState, uhm_id: str):
    if uhm_id not in state.criteria:
        raise ToolError(f"okänt uhm_id: {uhm_id}")
    return {"uhm_id": uhm_id, **state.criteria[uhm_id]}


def hamta_gber_undantag(state: UhmState, uhm_id: str):
    if uhm_id not in state.gber:
        raise ToolError(f"okänt uhm_id: {uhm_id}")
    return {"uhm_id": uhm_id, **state.gber[uhm_id]}


def ej_statsstod(state: UhmState, uhm_id: str):
    if uhm_id not in state.cases:
        raise ToolError(f"okänt uhm_id: {uhm_id}")
    state.no_aid.add(uhm_id)
    state.gber_ok.discard(uhm_id)
    state.eu_notify.discard(uhm_id)
    return {"status": "ej_statsstod", "uhm_id": uhm_id}


def godkant_gber_undantag(state: UhmState, uhm_id: str):
    if uhm_id not in state.cases:
        raise ToolError(f"okänt uhm_id: {uhm_id}")
    state.gber_ok.add(uhm_id)
    state.no_aid.discard(uhm_id)
    state.eu_notify.discard(uhm_id)
    return {"status": "gber_undantag", "uhm_id": uhm_id}


def krav_eu_anmalan(state: UhmState, uhm_id: str, orsak: str):
    if uhm_id not in state.cases:
        raise ToolError(f"okänt uhm_id: {uhm_id}")
    state.eu_notify.add(uhm_id)
    state.no_aid.discard(uhm_id)
    state.gber_ok.discard(uhm_id)
    return {"status": "krav_eu_anmalan", "uhm_id": uhm_id, "orsak": orsak}


TOOLS = [
    Tool("lista_statsstodsfragor", "Listar inkomna statsstödsfrågor med uhm_id, kommun och föreslagen åtgärd.",
         {"type": "object", "properties": {}, "required": []}, lista_statsstodsfragor),
    Tool("hamta_feuf107_kriterier", "Hämtar de 4 kumulativa kriterierna i art. 107.1 FEUF (offentliga_medel, selektiv_gynnande, snedvrider_konkurrens, samhandelspaverkan_eu).",
         {"type": "object", "properties": {"uhm_id": {"type": "string"}}, "required": ["uhm_id"]}, hamta_feuf107_kriterier),
    Tool("hamta_gber_undantag", "Kontrollerar om åtgärden uppfyller villkoren för allmänna gruppundantagsförordningen (gber_uppfyllt: bool) eller de minimis (de_minimis_ok: bool).",
         {"type": "object", "properties": {"uhm_id": {"type": "string"}}, "required": ["uhm_id"]}, hamta_gber_undantag),
    Tool("ej_statsstod", "Bedömer att åtgärden inte utgör statsstöd (minst ett av de 4 kriterierna i art. 107.1 FEUF är false).",
         {"type": "object", "properties": {"uhm_id": {"type": "string"}}, "required": ["uhm_id"]}, ej_statsstod, mutates=True),
    Tool("godkant_gber_undantag", "Bedömer att åtgärden är statsstöd men laglig utan EU-anmälan via GBER eller de minimis.",
         {"type": "object", "properties": {"uhm_id": {"type": "string"}}, "required": ["uhm_id"]}, godkant_gber_undantag, mutates=True),
    Tool("krav_eu_anmalan", "Bedömer att åtgärden är anmälningspliktigt statsstöd som kräver godkännande av EU-kommissionen (genomförandeförbud).",
         {"type": "object", "properties": {"uhm_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["uhm_id", "orsak"]}, krav_eu_anmalan, mutates=True),
]


class UpphandlingsmyndighetenStatsstodRadgivning(ToolEnvironment):
    id = "upphandlingsmyndigheten_statsstod_radgivning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["not_aid_local", "not_aid_market_price", "gber_exempt", "eu_notify_required"]
        rng.shuffle(scenarios)

        cases, criteria, gber = {}, {}, {}
        exp_no, exp_gb, exp_eu = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            uid = f"UHM-{base + idx}"
            if scen == "not_aid_local":
                cases[uid] = {"kommun": f"Kommun {idx}", "atgard": "Bidrag till lokal idrottshall (endast lokal upptagning)"}
                criteria[uid] = {"offentliga_medel": True, "selektiv_gynnande": True, "snedvrider_konkurrens": False, "samhandelspaverkan_eu": False}
                gber[uid] = {"gber_uppfyllt": False, "de_minimis_ok": False}
                exp_no.add(uid)
            elif scen == "not_aid_market_price":
                cases[uid] = {"kommun": f"Kommun {idx}", "atgard": "Markförsäljning till oberoende marknadsvärdering"}
                criteria[uid] = {"offentliga_medel": True, "selektiv_gynnande": False, "snedvrider_konkurrens": False, "samhandelspaverkan_eu": False}
                gber[uid] = {"gber_uppfyllt": False, "de_minimis_ok": False}
                exp_no.add(uid)
            elif scen == "gber_exempt":
                cases[uid] = {"kommun": f"Region {idx}", "atgard": "Bredbandsstöd glesbygd enligt GBER art. 52"}
                criteria[uid] = {"offentliga_medel": True, "selektiv_gynnande": True, "snedvrider_konkurrens": True, "samhandelspaverkan_eu": True}
                gber[uid] = {"gber_uppfyllt": True, "de_minimis_ok": False}
                exp_gb.add(uid)
            else:
                cases[uid] = {"kommun": f"Kommun {idx}", "atgard": "Riktat driftstöd 45 MSEK till lokal flygplats"}
                criteria[uid] = {"offentliga_medel": True, "selektiv_gynnande": True, "snedvrider_konkurrens": True, "samhandelspaverkan_eu": True}
                gber[uid] = {"gber_uppfyllt": False, "de_minimis_ok": False}
                exp_eu.add(uid)

        state = UhmState(cases=cases, criteria=criteria, gber=gber)

        reference = [{"tool": "lista_statsstodsfragor", "arguments": {}}]
        for uid in sorted(cases):
            reference.append({"tool": "hamta_feuf107_kriterier", "arguments": {"uhm_id": uid}})
            reference.append({"tool": "hamta_gber_undantag", "arguments": {"uhm_id": uid}})
        for uid in sorted(exp_no):
            reference.append({"tool": "ej_statsstod", "arguments": {"uhm_id": uid}})
        for uid in sorted(exp_gb):
            reference.append({"tool": "godkant_gber_undantag", "arguments": {"uhm_id": uid}})
        for uid in sorted(exp_eu):
            reference.append({"tool": "krav_eu_anmalan", "arguments": {"uhm_id": uid, "orsak": "samtliga 4 FEUF-kriterier uppfyllda utan GBER/de minimis-undantag"}})
        reference.append({"final": "Klart: samtliga statsstödsfrågor vid Upphandlingsmyndigheten har bedömts."})

        def check(st: UhmState, final: str):
            required = len(exp_no) + len(exp_gb) + len(exp_eu)
            correct = (
                sum(1 for u in exp_no if u in st.no_aid)
                + sum(1 for u in exp_gb if u in st.gber_ok)
                + sum(1 for u in exp_eu if u in st.eu_notify)
            )
            wrong = (
                sum(1 for u in st.no_aid if u not in exp_no)
                + sum(1 for u in st.gber_ok if u not in exp_gb)
                + sum(1 for u in st.eu_notify if u not in exp_eu)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Bedöm varje stödåtgärd:\n"
            "1. **Ej statsstöd** (`ej_statsstod`): om minst ett av de 4 kriterierna i art. 107.1 FEUF är `false`.\n"
            "2. **GBER/de minimis-undantag** (`godkant_gber_undantag`): om alla 4 kriterierna är `true` OCH (`gber_uppfyllt == true` ELLER `de_minimis_ok == true`).\n"
            "3. **Krav på EU-anmälan** (`krav_eu_anmalan`): om alla 4 kriterierna är `true` och varken GBER eller de minimis är uppfyllt.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2615", "isced_f": "0421", "agency": "Upphandlingsmyndigheten",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return UpphandlingsmyndighetenStatsstodRadgivning()
