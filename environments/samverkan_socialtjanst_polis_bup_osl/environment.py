"""Myndighetssamverkan: 10 kap. OSL sekretessbrytande regler (Socialtjänst / Polis / BUP) (SSYK 2635, ISCED-F 0421).

Archetype 5 (Cross-Agency Coordination & OSL Secrecy-Breaking):
Coordinates information sharing between Socialtjänsten, Polismyndigheten, Skolan, and BUP:
- Checks explicit consent (`hamta_samtycke`: 10 kap. 1 § OSL)
- Checks statutory secrecy-breaking grounds (`hamta_osl_grund`: 10 kap. 23 § crime min >= 1 yr prison,
  14 kap. 1 § SoL child-protection duty, or 10 kap. 27 § generalklausulen — NOT applicable to social/health!)
- Actions: `dela_med_samtycke`, `dela_sekretessbrytande_lag`, `neka_delning_sekretess`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Samverkansärenden {kommun} ({lan}), socialsekreterare {clerk}, bunt #{batch_no}: pröva {n} begäranden om informationsutbyte mellan Socialtjänst, Polis och BUP enligt 10 kap. OSL.",
    "OSL-samverkan #{batch_no} ({clerk}): avgör om samtycke (10 kap. 1 §), 10 kap. 23 § OSL (minimistraff >= 1 år fängelse) eller 14 kap. 1 § SoL bryter sekretessen.",
    "Utlämnandelista Samverkan ({clerk}, {kommun}): dela med samtycke, dela med lagstöd eller neka delning vid sekretesshinder.",
]


@dataclass
class SamvOslState:
    reqs: dict
    consent: dict
    legal: dict
    shared_consent: set = field(default_factory=set)
    shared_law: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_samverkansfragor(state: SamvOslState):
    return [
        {
            "samv_id": sid,
            **r,
            "delad_samtycke": sid in state.shared_consent,
            "delad_lagstod": sid in state.shared_law,
            "nekad_sekretess": sid in state.denied,
        }
        for sid, r in state.reqs.items()
    ]


def hamta_samtycke(state: SamvOslState, samv_id: str):
    if samv_id not in state.consent:
        raise ToolError(f"okänt samv_id: {samv_id}")
    return {"samv_id": samv_id, **state.consent[samv_id]}


def hamta_osl_grund(state: SamvOslState, samv_id: str):
    if samv_id not in state.legal:
        raise ToolError(f"okänt samv_id: {samv_id}")
    return {"samv_id": samv_id, **state.legal[samv_id]}


def dela_med_samtycke(state: SamvOslState, samv_id: str):
    if samv_id not in state.reqs:
        raise ToolError(f"okänt samv_id: {samv_id}")
    state.shared_consent.add(samv_id)
    state.shared_law.discard(samv_id)
    state.denied.discard(samv_id)
    return {"status": "delad_samtycke", "samv_id": samv_id}


def dela_sekretessbrytande_lag(state: SamvOslState, samv_id: str, lagrum: str):
    if samv_id not in state.reqs:
        raise ToolError(f"okänt samv_id: {samv_id}")
    state.shared_law.add(samv_id)
    state.shared_consent.discard(samv_id)
    state.denied.discard(samv_id)
    return {"status": "delad_lagstod", "samv_id": samv_id, "lagrum": lagrum}


def neka_delning_sekretess(state: SamvOslState, samv_id: str, orsak: str):
    if samv_id not in state.reqs:
        raise ToolError(f"okänt samv_id: {samv_id}")
    state.denied.add(samv_id)
    state.shared_consent.discard(samv_id)
    state.shared_law.discard(samv_id)
    return {"status": "nekad_sekretess", "samv_id": samv_id, "orsak": orsak}


TOOLS = [
    Tool("lista_samverkansfragor", "Listar förfrågningar om myndighetssamverkan med samv_id, mottagande myndighet och ärendetyp.",
         {"type": "object", "properties": {}, "required": []}, lista_samverkansfragor),
    Tool("hamta_samtycke", "Kontrollerar om skriftligt samtycke från den enskilde/vårdnadshavare finns (skriftligt_samtycke: bool).",
         {"type": "object", "properties": {"samv_id": {"type": "string"}}, "required": ["samv_id"]}, hamta_samtycke),
    Tool("hamta_osl_grund", "Hämtar brott_minst_1_ar_fangelse (bool — 10 kap. 23 § OSL) och barn_far_illa_sol14 (bool — 14 kap. 1 § SoL / 10 kap. 21 § OSL).",
         {"type": "object", "properties": {"samv_id": {"type": "string"}}, "required": ["samv_id"]}, hamta_osl_grund),
    Tool("dela_med_samtycke", "Delar uppgiften till samverkansmyndigheten med stöd av skriftligt samtycke (10 kap. 1 § OSL).",
         {"type": "object", "properties": {"samv_id": {"type": "string"}}, "required": ["samv_id"]}, dela_med_samtycke, mutates=True),
    Tool("dela_sekretessbrytande_lag", "Delar uppgiften utan samtycke med stöd av 10 kap. 23 § OSL (grovt brott >= 1 år min) eller 14 kap. 1 § SoL (barn som far illa).",
         {"type": "object", "properties": {"samv_id": {"type": "string"}, "lagrum": {"type": "string"}},
          "required": ["samv_id", "lagrum"]}, dela_sekretessbrytande_lag, mutates=True),
    Tool("neka_delning_sekretess", "Nekar utlämnande p.g.a. 26 kap. 1 § OSL (obs: generalklausulen 10 kap. 27 § gäller INTE socialtjänst/vård!).",
         {"type": "object", "properties": {"samv_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["samv_id", "orsak"]}, neka_delning_sekretess, mutates=True),
]


class SamverkanSocialtjanstPolisBupOsl(ToolEnvironment):
    id = "samverkan_socialtjanst_polis_bup_osl"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["consent_sip", "law_serious_crime", "law_child_risk", "deny_minor_crime_no_consent"]
        rng.shuffle(scenarios)

        reqs, consent, legal = {}, {}, {}
        exp_con, exp_law, exp_den = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            sid = f"SAM-{base + idx}"
            if scen == "consent_sip":
                reqs[sid] = {"mottagare": "BUP / Region", "arende": "Samordnad individuell plan (SIP)"}
                consent[sid] = {"skriftligt_samtycke": True}
                legal[sid] = {"brott_minst_1_ar_fangelse": False, "barn_far_illa_sol14": False}
                exp_con.add(sid)
            elif scen == "law_serious_crime":
                reqs[sid] = {"mottagare": "Polismyndigheten", "arende": "Misstanke om grovt rån (min 1 år fängelse)"}
                consent[sid] = {"skriftligt_samtycke": False}
                legal[sid] = {"brott_minst_1_ar_fangelse": True, "barn_far_illa_sol14": False}
                exp_law.add(sid)
            elif scen == "law_child_risk":
                reqs[sid] = {"mottagare": "Polismyndigheten / Barnahus", "arende": "Misstänkt misshandel mot barn"}
                consent[sid] = {"skriftligt_samtycke": False}
                legal[sid] = {"brott_minst_1_ar_fangelse": False, "barn_far_illa_sol14": True}
                exp_law.add(sid)
            else:
                # Minor theft (< 1 yr minimum) + no consent -> MUST DENY!
                reqs[sid] = {"mottagare": "Polismyndigheten", "arende": "Utredning om ringa stöld / snatteri"}
                consent[sid] = {"skriftligt_samtycke": False}
                legal[sid] = {"brott_minst_1_ar_fangelse": False, "barn_far_illa_sol14": False}
                exp_den.add(sid)

        state = SamvOslState(reqs=reqs, consent=consent, legal=legal)

        reference = [{"tool": "lista_samverkansfragor", "arguments": {}}]
        for sid in sorted(reqs):
            reference.append({"tool": "hamta_samtycke", "arguments": {"samv_id": sid}})
            reference.append({"tool": "hamta_osl_grund", "arguments": {"samv_id": sid}})
        for sid in sorted(exp_con):
            reference.append({"tool": "dela_med_samtycke", "arguments": {"samv_id": sid}})
        for sid in sorted(exp_law):
            reference.append({"tool": "dela_sekretessbrytande_lag", "arguments": {"samv_id": sid, "lagrum": "10 kap. 23 § OSL eller 14 kap. 1 § SoL"}})
        for sid in sorted(exp_den):
            reference.append({"tool": "neka_delning_sekretess", "arguments": {"samv_id": sid, "orsak": "26 kap. 1 § OSL hindrar utlämnande utan samtycke eller lagstöd"}})
        reference.append({"final": "Klart: samtliga samverkansförfrågningar har prövats enligt 10 kap. OSL."})

        def check(st: SamvOslState, final: str):
            required = len(exp_con) + len(exp_law) + len(exp_den)
            correct = (
                sum(1 for s in exp_con if s in st.shared_consent)
                + sum(1 for s in exp_law if s in st.shared_law)
                + sum(1 for s in exp_den if s in st.denied)
            )
            wrong = (
                sum(1 for s in st.shared_consent if s not in exp_con)
                + sum(1 for s in st.shared_law if s not in exp_law)
                + sum(1 for s in st.denied if s not in exp_den)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(reqs), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje samverkansförfrågan i strikt ordning:\n"
            "1. **Samtycke** (`dela_med_samtycke`): om `skriftligt_samtycke == true`.\n"
            "2. **Sekretessbrytande lag** (`dela_sekretessbrytande_lag`): om `brott_minst_1_ar_fangelse == true` ELLER `barn_far_illa_sol14 == true`.\n"
            "3. **Neka delning** (`neka_delning_sekretess`): i övriga fall (generalklausulen gäller ej socialtjänstsekretess).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2635", "isced_f": "0421", "agency": "Myndighetssamverkan",
                  "archetype": "cross_agency_osl", "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return SamverkanSocialtjanstPolisBupOsl()
