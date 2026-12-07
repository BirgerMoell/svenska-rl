"""Arbetsförmedlingen: aktivitetsrapport, handlingsplan och sanktionstrappa (SSYK 2423, ISCED-F 0413).

Authentic Swedish government agency workflow (Arbetsförmedlingen):
Cross-references monthly activity reports (`hamta_aktivitetsrapport`) against
each jobseeker's individual action plan (`hamta_handlingsplan`) and prior
sanction history (`hamta_sanktionshistorik`) to approve reports, request a
25 § FL statement on excused absence, issue a formal warning (`varning`), or
decide 1-day / 5-day benefit suspension (`avstängning`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Kontrolllista Arbetsförmedlingen ({kommun}, {lan}), arbetsförmedlare {officer}, kö #{batch_no}: granska {n} inkomna aktivitetsrapporter mot handlingsplan och sanktionshistorik.",
    "Arbetsförmedlingens uppföljning #{batch_no} ({officer}, {kommun}): pröva sökaktivitet, eventuella giltiga skäl och tillämpa åtgärdstrappan (varning / 1 dag / 5 dagar avstängning).",
    "Månadens granskning Arbetsförmedlingen ({officer}, {kommun}): kontrollera om arbetssökande uppfyllt sin handlingsplan eller ska kommuniceras/sanktioneras.",
]


@dataclass
class AfState:
    cases: dict
    reports: dict
    plans: dict
    history: dict
    approved: set = field(default_factory=set)
    warned: set = field(default_factory=set)
    suspended: dict = field(default_factory=dict)        # arende_id -> dagar
    statement_req: set = field(default_factory=set)      # {arende_id}


def lista_arenden(state: AfState):
    return [
        {
            "arende_id": aid,
            **c,
            "godkand": aid in state.approved,
            "varning": aid in state.warned,
            "avstangning_dagar": state.suspended.get(aid),
            "yttrande_begart": aid in state.statement_req,
        }
        for aid, c in state.cases.items()
    ]


def hamta_aktivitetsrapport(state: AfState, arende_id: str):
    if arende_id not in state.reports:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.reports[arende_id]}


def hamta_handlingsplan(state: AfState, sokande_id: str):
    if sokande_id not in state.plans:
        raise ToolError(f"okänd sokande_id: {sokande_id}")
    return {"sokande_id": sokande_id, **state.plans[sokande_id]}


def hamta_sanktionshistorik(state: AfState, sokande_id: str):
    if sokande_id not in state.history:
        raise ToolError(f"okänd sokande_id: {sokande_id}")
    return {"sokande_id": sokande_id, **state.history[sokande_id]}


def godkann_aktivitetsrapport(state: AfState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.approved.add(arende_id)
    state.warned.discard(arende_id)
    state.suspended.pop(arende_id, None)
    state.statement_req.discard(arende_id)
    return {"status": "godkand", "arende_id": arende_id}


def utfarda_varning(state: AfState, arende_id: str, orsak: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.warned.add(arende_id)
    state.approved.discard(arende_id)
    state.suspended.pop(arende_id, None)
    state.statement_req.discard(arende_id)
    return {"status": "varning", "arende_id": arende_id, "orsak": orsak}


def besluta_avstangning(state: AfState, arende_id: str, dagar: int):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if dagar not in (1, 5):
        raise ToolError("dagar måste vara 1 eller 5 enligt åtgärdstrappan")
    state.suspended[arende_id] = int(dagar)
    state.approved.discard(arende_id)
    state.warned.discard(arende_id)
    state.statement_req.discard(arende_id)
    return {"status": "avstangning", "arende_id": arende_id, "dagar": int(dagar)}


def begar_yttrande_fl25(state: AfState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.statement_req.add(arende_id)
    state.approved.discard(arende_id)
    state.warned.discard(arende_id)
    state.suspended.pop(arende_id, None)
    return {"status": "yttrande_begart", "arende_id": arende_id}


TOOLS = [
    Tool("lista_arenden", "Listar månadens aktivitetsrapportärenden med sokande_id och namn.",
         {"type": "object", "properties": {}, "required": []}, lista_arenden),
    Tool("hamta_aktivitetsrapport", "Hämtar antal sökta jobb, om rapporten lämnades i tid och om sökanden angett sjukdom/giltigt skäl (med eller utan läkarintyg).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_aktivitetsrapport),
    Tool("hamta_handlingsplan", "Hämtar överenskommet minsta antal sökta jobb per månad samt om undantag (heltidsstudier/sjukskrivning) gäller.",
         {"type": "object", "properties": {"sokande_id": {"type": "string"}}, "required": ["sokande_id"]}, hamta_handlingsplan),
    Tool("hamta_sanktionshistorik", "Hämtar antal tidigare sanktioner (varningar/avstängningar) under pågående ersättningsperiod.",
         {"type": "object", "properties": {"sokande_id": {"type": "string"}}, "required": ["sokande_id"]}, hamta_sanktionshistorik),
    Tool("godkann_aktivitetsrapport", "Godkänner rapporten när kravet i handlingsplanen är uppfyllt eller verifierat undantag/läkarintyg föreligger.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         godkann_aktivitetsrapport, mutates=True),
    Tool("utfarda_varning", "Utfärdar varning (steg 1) vid misskötsamhet med 0 tidigare sanktioner.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, utfarda_varning, mutates=True),
    Tool("besluta_avstangning", "Beslutar om avstängning från ersättning: 1 dag (vid 1 tidigare sanktion) eller 5 dagar (vid >= 2 tidigare sanktioner).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "dagar": {"type": "integer"}},
          "required": ["arende_id", "dagar"]}, besluta_avstangning, mutates=True),
    Tool("begar_yttrande_fl25", "Begär kompletterande yttrande/läkarintyg enligt 25 § FL när sökanden uppgett sjukdom men ännu ej styrkt detta med intyg.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         begar_yttrande_fl25, mutates=True),
]


class ArbetsformedlingenAktivitetsrapportSanktion(ToolEnvironment):
    id = "arbetsformedlingen_aktivitetsrapport_sanktion"

    def generate(self, rng):
        officer = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["ok_met", "warn_first", "suspend_1d", "suspend_5d", "need_fl25_sick"]
        rng.shuffle(scenarios)

        cases, reports, plans, history = {}, {}, {}, {}
        exp_ok, exp_warn, exp_susp, exp_stmt = set(), set(), {}, set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"AF-{base + idx}"
            sid = f"SOK-{base + idx}"
            seeker = sample_persona(rng, split=self._split)
            req_jobs = rng.choice([6, 8, 10])
            cases[aid] = {"sokande_id": sid, "namn": seeker.name}

            if scen == "ok_met":
                reports[aid] = {"sokta_jobb": req_jobs + rng.randint(0, 4), "inlamnad_i_tid": True, "uppgett_sjukdom": False, "lakarintyg_bifogat": False}
                plans[sid] = {"min_sokta_jobb": req_jobs, "undantag_aktivt": False}
                history[sid] = {"tidigare_sanktioner": rng.choice([0, 1])}
                exp_ok.add(aid)
            elif scen == "warn_first":
                reports[aid] = {"sokta_jobb": max(1, req_jobs - rng.randint(3, 5)), "inlamnad_i_tid": True, "uppgett_sjukdom": False, "lakarintyg_bifogat": False}
                plans[sid] = {"min_sokta_jobb": req_jobs, "undantag_aktivt": False}
                history[sid] = {"tidigare_sanktioner": 0}
                exp_warn.add(aid)
            elif scen == "suspend_1d":
                reports[aid] = {"sokta_jobb": req_jobs, "inlamnad_i_tid": False, "uppgett_sjukdom": False, "lakarintyg_bifogat": False}
                plans[sid] = {"min_sokta_jobb": req_jobs, "undantag_aktivt": False}
                history[sid] = {"tidigare_sanktioner": 1}
                exp_susp[aid] = 1
            elif scen == "suspend_5d":
                reports[aid] = {"sokta_jobb": 1, "inlamnad_i_tid": True, "uppgett_sjukdom": False, "lakarintyg_bifogat": False}
                plans[sid] = {"min_sokta_jobb": req_jobs, "undantag_aktivt": False}
                history[sid] = {"tidigare_sanktioner": rng.choice([2, 3])}
                exp_susp[aid] = 5
            else:
                reports[aid] = {"sokta_jobb": 2, "inlamnad_i_tid": True, "uppgett_sjukdom": True, "lakarintyg_bifogat": False}
                plans[sid] = {"min_sokta_jobb": req_jobs, "undantag_aktivt": False}
                history[sid] = {"tidigare_sanktioner": 1}
                exp_stmt.add(aid)

        state = AfState(cases=cases, reports=reports, plans=plans, history=history)

        reference = [{"tool": "lista_arenden", "arguments": {}}]
        for aid in sorted(cases):
            sid = cases[aid]["sokande_id"]
            reference.append({"tool": "hamta_aktivitetsrapport", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_handlingsplan", "arguments": {"sokande_id": sid}})
            reference.append({"tool": "hamta_sanktionshistorik", "arguments": {"sokande_id": sid}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "godkann_aktivitetsrapport", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_warn):
            reference.append({"tool": "utfarda_varning", "arguments": {"arende_id": aid, "orsak": "ej uppfylld handlingsplan"}})
        for aid, d in sorted(exp_susp.items()):
            reference.append({"tool": "besluta_avstangning", "arguments": {"arende_id": aid, "dagar": d}})
        for aid in sorted(exp_stmt):
            reference.append({"tool": "begar_yttrande_fl25", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: samtliga aktivitetsrapporter har granskats och beslutats enligt åtgärdstrappan."})

        def check(st: AfState, final: str):
            required = len(exp_ok) + len(exp_warn) + len(exp_susp) + len(exp_stmt)
            correct = (
                sum(1 for aid in exp_ok if aid in st.approved)
                + sum(1 for aid in exp_warn if aid in st.warned)
                + sum(1 for aid, d in exp_susp.items() if st.suspended.get(aid) == d)
                + sum(1 for aid in exp_stmt if aid in st.statement_req)
            )
            wrong = (
                sum(1 for aid in st.approved if aid not in exp_ok)
                + sum(1 for aid in st.warned if aid not in exp_warn)
                + sum(1 for aid, d in st.suspended.items() if exp_susp.get(aid) != d)
                + sum(1 for aid in st.statement_req if aid not in exp_stmt)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=officer.kommun, lan=officer.lan, officer=officer.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ärende enligt Arbetsförmedlingens rutiner:\n"
            "1. **Godkänn** (`godkann_aktivitetsrapport`): om `undantag_aktivt == true`, ELLER (`inlamnad_i_tid == true` OCH `sokta_jobb >= min_sokta_jobb`), ELLER (`uppgett_sjukdom == true` OCH `lakarintyg_bifogat == true`).\n"
            "2. **Begär yttrande/intyg** (`begar_yttrande_fl25`): om brister finns men `uppgett_sjukdom == true` och `lakarintyg_bifogat == false`.\n"
            "3. **Åtgärdstrappa** (vid ej uppfylld handlingsplan eller för sen rapport utan giltigt skäl): `0` tidigare sanktioner -> `utfarda_varning`; `1` tidigare sanktion -> `besluta_avstangning(dagar=1)`; `>= 2` tidigare sanktioner -> `besluta_avstangning(dagar=5)`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=28,
            meta={"ssyk_code": "2423", "isced_f": "0413", "agency": "Arbetsförmedlingen",
                  "persona_uuids": [officer.uuid], "level": "hard"},
        )


def create():
    return ArbetsformedlingenAktivitetsrapportSanktion()
