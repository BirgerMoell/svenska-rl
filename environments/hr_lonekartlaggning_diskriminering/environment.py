"""Årlig lönekartläggning enligt 3 kap. diskrimineringslagen (SSYK 2423, ISCED-F 0413).

Authentic Swedish HR / office workflow (Diskrimineringslagen):
Cross-references equal-work role groups (`lista_befattningsgrupper`) against:
- Payroll salaries (`hamta_lonelista`)
- Objective justification factors (`hamta_sakliga_faktorer`: years of experience, specialist responsibility, market premium)
Identifies unexplained pay gaps (`>= 5.0 %` below group benchmark without
objective justification), approves justified differences, and flags unjustified
gaps for salary adjustment (`flagga_lonejustering`) with exact kronor adjustment!
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Årlig lönekartläggning #{batch_no} ({kommun}, {lan}), HR-specialist {hr}: granska löneskillnader inom lika arbete enligt 3 kap. diskrimineringslagen.",
    "Löneöversyn och saklighetsprövning #{batch_no} ({hr}, {kommun}): korsgranska månadslöner mot erfarenhet, ansvar och befattningsgruppens jämförelselön.",
    "HR-uppdrag lönekartläggning ({hr}, {kommun}): skilj mellan sakligt motiverade löneskillnader och osakliga lönegap (>= 5 %) som kräver lönejustering.",
]


@dataclass
class PaySurveyState:
    groups: dict
    salaries: dict
    factors: dict
    adjusted: dict = field(default_factory=dict)          # anstalld_id -> justering_kr
    justified: set = field(default_factory=set)           # {anstalld_id}
    no_gap: set = field(default_factory=set)              # {anstalld_id}


def lista_befattningsgrupper(state: PaySurveyState):
    return [{"grupp_id": gid, **g} for gid, g in state.groups.items()]


def hamta_lonelista(state: PaySurveyState, grupp_id: str):
    if grupp_id not in state.salaries:
        raise ToolError(f"okänd grupp_id: {grupp_id}")
    return [
        {
            "anstalld_id": eid,
            **e,
            "justering_kr": state.adjusted.get(eid),
            "sakligt_motiverad": eid in state.justified,
            "ingen_avvikelse": eid in state.no_gap,
        }
        for eid, e in state.salaries[grupp_id].items()
    ]


def hamta_sakliga_faktorer(state: PaySurveyState, anstalld_id: str):
    if anstalld_id not in state.factors:
        raise ToolError(f"okänd anstalld_id: {anstalld_id}")
    return {"anstalld_id": anstalld_id, **state.factors[anstalld_id]}


def flagga_lonejustering(state: PaySurveyState, anstalld_id: str, justering_kr: int):
    if anstalld_id not in state.factors:
        raise ToolError(f"okänd anstalld_id: {anstalld_id}")
    if justering_kr <= 0:
        raise ToolError("justering_kr måste vara positivt")
    state.adjusted[anstalld_id] = int(justering_kr)
    state.justified.discard(anstalld_id)
    state.no_gap.discard(anstalld_id)
    return {"status": "lonejustering_flaggad", "anstalld_id": anstalld_id, "justering_kr": int(justering_kr)}


def dokumentera_saklig_skillnad(state: PaySurveyState, anstalld_id: str, orsak: str):
    if anstalld_id not in state.factors:
        raise ToolError(f"okänd anstalld_id: {anstalld_id}")
    state.justified.add(anstalld_id)
    state.adjusted.pop(anstalld_id, None)
    state.no_gap.discard(anstalld_id)
    return {"status": "saklig_skillnad", "anstalld_id": anstalld_id, "orsak": orsak}


def godkann_utan_avvikelse(state: PaySurveyState, anstalld_id: str):
    if anstalld_id not in state.factors:
        raise ToolError(f"okänd anstalld_id: {anstalld_id}")
    state.no_gap.add(anstalld_id)
    state.adjusted.pop(anstalld_id, None)
    state.justified.discard(anstalld_id)
    return {"status": "ingen_avvikelse", "anstalld_id": anstalld_id}


TOOLS = [
    Tool("lista_befattningsgrupper", "Listar befattningsgrupper (lika arbete) med gruppens jämförelselön (median/riktlön i kr/mån).",
         {"type": "object", "properties": {}, "required": []}, lista_befattningsgrupper),
    Tool("hamta_lonelista", "Listar anställda i en befattningsgrupp med aktuell månadslön (kr).",
         {"type": "object", "properties": {"grupp_id": {"type": "string"}}, "required": ["grupp_id"]}, hamta_lonelista),
    Tool("hamta_sakliga_faktorer", "Hämtar sakliga lönesättningsfaktorer: `erfarenhet_ar` (krav >= 3 för full lön) och `sakligt_skal_dokumenterat` (true/false).",
         {"type": "object", "properties": {"anstalld_id": {"type": "string"}}, "required": ["anstalld_id"]}, hamta_sakliga_faktorer),
    Tool("flagga_lonejustering", "Flaggar osaklig löneskillnad (>= 5 % under jämförelselön utan sakligt skäl) med exakt justeringsbelopp (`jamforelselon - manadslon`).",
         {"type": "object", "properties": {"anstalld_id": {"type": "string"}, "justering_kr": {"type": "integer"}},
          "required": ["anstalld_id", "justering_kr"]}, flagga_lonejustering, mutates=True),
    Tool("dokumentera_saklig_skillnad", "Dokumenterar att löneskillnad >= 5 % under jämförelselön är sakligt motiverad (t.ex. < 3 års erfarenhet eller dokumenterat sakligt skäl).",
         {"type": "object", "properties": {"anstalld_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["anstalld_id", "orsak"]}, dokumentera_saklig_skillnad, mutates=True),
    Tool("godkann_utan_avvikelse", "Godkänner anställd vars lön ligger inom 5 % av jämförelselönen (eller över den).",
         {"type": "object", "properties": {"anstalld_id": {"type": "string"}}, "required": ["anstalld_id"]},
         godkann_utan_avvikelse, mutates=True),
]


class HrLonekartlaggningDiskriminering(ToolEnvironment):
    id = "hr_lonekartlaggning_diskriminering"

    def generate(self, rng):
        hr = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        gid = f"GRP-{base}"
        bench = rng.randrange(38000, 52000, 1000)
        groups = {gid: {"befattning": rng.choice(["Handläggare", "Systemutvecklare", "Controller", "Projektledare"]), "jamforelselon_kr": bench}}

        scenarios = ["unjustified_gap", "justified_junior", "within_band", rng.choice(["unjustified_gap", "justified_other"])]
        rng.shuffle(scenarios)

        salaries = {gid: {}}
        factors = {}
        exp_adj, exp_just, exp_ok = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            eid = f"ANS-{base + idx}"
            emp = sample_persona(rng, split=self._split)
            if scen == "unjustified_gap":
                gap = round(bench * rng.choice([0.07, 0.09, 0.11]))
                sal = bench - gap
                salaries[gid][eid] = {"namn": emp.name, "manadslon_kr": sal}
                factors[eid] = {"erfarenhet_ar": rng.randint(4, 12), "sakligt_skal_dokumenterat": False}
                exp_adj[eid] = bench - sal
            elif scen == "justified_junior":
                gap = round(bench * rng.choice([0.08, 0.10]))
                sal = bench - gap
                salaries[gid][eid] = {"namn": emp.name, "manadslon_kr": sal}
                factors[eid] = {"erfarenhet_ar": rng.choice([1, 2]), "sakligt_skal_dokumenterat": False}
                exp_just.add(eid)
            elif scen == "justified_other":
                gap = round(bench * 0.08)
                sal = bench - gap
                salaries[gid][eid] = {"namn": emp.name, "manadslon_kr": sal}
                factors[eid] = {"erfarenhet_ar": 5, "sakligt_skal_dokumenterat": True}
                exp_just.add(eid)
            else:
                sal = bench - round(bench * rng.choice([0.0, 0.02, 0.03]))
                salaries[gid][eid] = {"namn": emp.name, "manadslon_kr": sal}
                factors[eid] = {"erfarenhet_ar": rng.randint(4, 10), "sakligt_skal_dokumenterat": False}
                exp_ok.add(eid)

        state = PaySurveyState(groups=groups, salaries=salaries, factors=factors)

        reference = [
            {"tool": "lista_befattningsgrupper", "arguments": {}},
            {"tool": "hamta_lonelista", "arguments": {"grupp_id": gid}},
        ]
        for eid in sorted(factors):
            reference.append({"tool": "hamta_sakliga_faktorer", "arguments": {"anstalld_id": eid}})
        for eid, adj in sorted(exp_adj.items()):
            reference.append({"tool": "flagga_lonejustering", "arguments": {"anstalld_id": eid, "justering_kr": adj}})
        for eid in sorted(exp_just):
            reference.append({"tool": "dokumentera_saklig_skillnad", "arguments": {"anstalld_id": eid, "orsak": "kortare erfarenhet eller dokumenterat sakligt skäl"}})
        for eid in sorted(exp_ok):
            reference.append({"tool": "godkann_utan_avvikelse", "arguments": {"anstalld_id": eid}})
        reference.append({"final": "Klart: lönekartläggningen är genomförd enligt 3 kap. diskrimineringslagen."})

        def check(st: PaySurveyState, final: str):
            required = len(exp_adj) + len(exp_just) + len(exp_ok)
            correct = (
                sum(1 for eid, a in exp_adj.items() if st.adjusted.get(eid) == a)
                + sum(1 for eid in exp_just if eid in st.justified)
                + sum(1 for eid in exp_ok if eid in st.no_gap)
            )
            wrong = (
                sum(1 for eid, a in st.adjusted.items() if exp_adj.get(eid) != a)
                + sum(1 for eid in st.justified if eid not in exp_just)
                + sum(1 for eid in st.no_gap if eid not in exp_ok)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=hr.kommun, lan=hr.lan, hr=hr.name, batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Granska varje anställd i befattningsgruppen mot `jamforelselon_kr`:\n"
            "1. Beräkna lönegap i procent: `100 × (jamforelselon_kr - manadslon_kr) / jamforelselon_kr`.\n"
            "2. Om lönegapet är `< 5.0 %` (eller lönen >= jämförelselönen): anropa `godkann_utan_avvikelse`.\n"
            "3. Om lönegapet är `>= 5.0 %`: kontrollera `hamta_sakliga_faktorer`. Om `erfarenhet_ar < 3` ELLER `sakligt_skal_dokumenterat == true` -> anropa `dokumentera_saklig_skillnad`. Annars anropa `flagga_lonejustering` med `justering_kr = jamforelselon_kr - manadslon_kr`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=18,
            meta={"ssyk_code": "2423", "isced_f": "0413", "persona_uuids": [hr.uuid], "level": "hard"},
        )


def create():
    return HrLonekartlaggningDiskriminering()
