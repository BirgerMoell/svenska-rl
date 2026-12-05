"""Enhetschef LSS/HVB: Lex Sarah, IVO-anmälan och behörig vikarietillsättning (SSYK 1522, ISCED-F 0921).

Grounded in `task_catalogue` blueprint `1522-01` (Enhetschefer inom socialt och
kurativt arbete, nivå 2: "Planera och schemalägga behörig bemanning med
dygnsvila samt utreda missförhållanden enligt Lex Sarah och anmäla till IVO") +
`naiss-se/swedish-personas-v3`.

Deep 8-tool social-care management workflow requiring cross-referencing 4 tables:
- Incident reports (`lista_avvikelser`)
- Unfilled shifts (`lista_obemannade_pass`)
- Substitute pool: medication delegation & rest-time hours (`lista_vikarier`)
- Lex Sarah / IVO rubric (`hamta_lex_sarah_regler`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Verksamhetsöversikt LSS-boendet i {kommun} ({lan}), enhetschef {mgr} (vecka {week}): handlägg inkomna avvikelser (Lex Sarah/IVO) och täck obemannade pass med behöriga vikarier.",
    "Morgonärenden social omsorg #{batch_no} ({mgr}, {kommun}): skilj mellan mindre avvikelser, Lex Sarah-utredning och IVO-anmälan samt säkra 11 timmars dygnsvila och läkemedelsdelegation vid bokning.",
    "Enhetsledning {kommun} ({mgr}): granska händelserapporter och vikariepoolen innan kvällens schema låses.",
]


@dataclass
class SocialMgrState:
    incidents: dict
    shifts: dict
    subs: dict
    rubric: dict
    lex_sarah: set = field(default_factory=set)
    ivo_reported: set = field(default_factory=set)
    minor_logged: set = field(default_factory=set)
    shift_filled: dict = field(default_factory=dict)     # pass_id -> vikarie_id


def lista_avvikelser(state: SocialMgrState):
    return [
        {
            "avvikelse_id": aid,
            **inc,
            "lex_sarah": aid in state.lex_sarah,
            "ivo_anmald": aid in state.ivo_reported,
            "mindre_avvikelse": aid in state.minor_logged,
        }
        for aid, inc in state.incidents.items()
    ]


def lista_obemannade_pass(state: SocialMgrState):
    return [
        {"pass_id": pid, **s, "tillsatt_vikarie": state.shift_filled.get(pid)}
        for pid, s in state.shifts.items()
    ]


def lista_vikarier(state: SocialMgrState):
    taken = set(state.shift_filled.values())
    return [
        {"vikarie_id": vid, **v, "redan_bokad": vid in taken}
        for vid, v in state.subs.items()
    ]


def hamta_lex_sarah_regler(state: SocialMgrState):
    return dict(state.rubric)


def registrera_lex_sarah_utredning(state: SocialMgrState, avvikelse_id: str):
    if avvikelse_id not in state.incidents:
        raise ToolError(f"okänd avvikelse_id: {avvikelse_id}")
    state.lex_sarah.add(avvikelse_id)
    state.minor_logged.discard(avvikelse_id)
    return {"status": "lex_sarah_utredning", "avvikelse_id": avvikelse_id}


def anmal_ivo(state: SocialMgrState, avvikelse_id: str):
    if avvikelse_id not in state.incidents:
        raise ToolError(f"okänd avvikelse_id: {avvikelse_id}")
    state.ivo_reported.add(avvikelse_id)
    return {"status": "ivo_anmald", "avvikelse_id": avvikelse_id}


def dokumentera_mindre_avvikelse(state: SocialMgrState, avvikelse_id: str):
    if avvikelse_id not in state.incidents:
        raise ToolError(f"okänd avvikelse_id: {avvikelse_id}")
    state.minor_logged.add(avvikelse_id)
    state.lex_sarah.discard(avvikelse_id)
    state.ivo_reported.discard(avvikelse_id)
    return {"status": "mindre_avvikelse", "avvikelse_id": avvikelse_id}


def boka_vikarie(state: SocialMgrState, pass_id: str, vikarie_id: str):
    if pass_id not in state.shifts:
        raise ToolError(f"okänd pass_id: {pass_id}")
    if vikarie_id not in state.subs:
        raise ToolError(f"okänd vikarie_id: {vikarie_id}")
    used = {v for k, v in state.shift_filled.items() if k != pass_id}
    if vikarie_id in used:
        raise ToolError(f"vikarie {vikarie_id} är redan bokad på ett annat pass")
    state.shift_filled[pass_id] = vikarie_id
    return {"status": "bokad", "pass_id": pass_id, "vikarie_id": vikarie_id}


TOOLS = [
    Tool("lista_avvikelser", "Listar inkomna händelserapporter med skada/risknivå ('ringa'/'missforhallande'/'allvarligt_missforhallande').",
         {"type": "object", "properties": {}, "required": []}, lista_avvikelser),
    Tool("lista_obemannade_pass", "Listar obemannade arbetspass med krav på läkemedelsdelegation (true/false).",
         {"type": "object", "properties": {}, "required": []}, lista_obemannade_pass),
    Tool("lista_vikarier", "Listar tillgängliga vikarier med giltig läkemedelsdelegation (true/false) och sammanhängande dygnsvila i timmar.",
         {"type": "object", "properties": {}, "required": []}, lista_vikarier),
    Tool("hamta_lex_sarah_regler", "Hämtar regler för Lex Sarah-utredning, IVO-anmälan och lagstadgad minsta dygnsvila (timmar).",
         {"type": "object", "properties": {}, "required": []}, hamta_lex_sarah_regler),
    Tool("registrera_lex_sarah_utredning", "Startar formell Lex Sarah-utredning vid missförhållande eller allvarligt missförhållande.",
         {"type": "object", "properties": {"avvikelse_id": {"type": "string"}}, "required": ["avvikelse_id"]},
         registrera_lex_sarah_utredning, mutates=True),
    Tool("anmal_ivo", "Skickar obligatorisk Lex Sarah-anmälan till IVO vid allvarligt missförhållande.",
         {"type": "object", "properties": {"avvikelse_id": {"type": "string"}}, "required": ["avvikelse_id"]},
         anmal_ivo, mutates=True),
    Tool("dokumentera_mindre_avvikelse", "Dokumenterar en ringa avvikelse i enhetens kvalitetslogg (utan Lex Sarah).",
         {"type": "object", "properties": {"avvikelse_id": {"type": "string"}}, "required": ["avvikelse_id"]},
         dokumentera_mindre_avvikelse, mutates=True),
    Tool("boka_vikarie", "Bokar en vikarie på ett obemannat pass (kräver >= minsta dygnsvila och delegation om passet kräver det).",
         {"type": "object", "properties": {"pass_id": {"type": "string"}, "vikarie_id": {"type": "string"}},
          "required": ["pass_id", "vikarie_id"]}, boka_vikarie, mutates=True),
]


class EnhetschefSocialtBemanningLexSarah(ToolEnvironment):
    id = "enhetschef_socialt_bemanning_lex_sarah"

    def generate(self, rng):
        mgr = sample_persona(rng, split=self._split, employed_only=True)
        week = rng.randint(2, 50)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        rubric = {
            "minsta_dygnsvila_timmar": 11,
            "lex_sarah_nivaer": ["missforhallande", "allvarligt_missforhallande"],
            "ivo_anmalan_nivaer": ["allvarligt_missforhallande"],
        }

        inc_types = [
            ("allvarligt_missforhallande", "Brukare utebliven livsviktig insulinmedicinering och förd till akuten"),
            ("missforhallande", "Upprepade brister i genomförandeplan och bemötande"),
            ("ringa", "Försenad middagsservering med 20 minuter p.g.a. leveransstrul"),
        ]
        rng.shuffle(inc_types)
        incidents = {}
        exp_lex, exp_ivo, exp_min = set(), set(), set()
        for idx, (lvl, desc) in enumerate(inc_types, 1):
            aid = f"AVV-{base + idx}"
            incidents[aid] = {"niva": lvl, "beskrivning": desc}
            if lvl == "allvarligt_missforhallande":
                exp_lex.add(aid)
                exp_ivo.add(aid)
            elif lvl == "missforhallande":
                exp_lex.add(aid)
            else:
                exp_min.add(aid)

        p_med = f"PAS-{base}A"
        p_std = f"PAS-{base}B"
        shifts = {
            p_med: {"tid": "Kväll 15:00–22:00", "kraver_lakemedelsdelegation": True},
            p_std: {"tid": "Dag 07:30–15:00", "kraver_lakemedelsdelegation": False},
        }

        v_med_ok = f"VIK-{base}1"
        v_med_tired = f"VIK-{base}2"
        v_std_ok = f"VIK-{base}3"
        subs = {
            v_med_ok: {"namn": sample_persona(rng, split=self._split).name, "giltig_delegation": True, "dygnsvila_timmar": rng.randint(12, 24)},
            v_med_tired: {"namn": sample_persona(rng, split=self._split).name, "giltig_delegation": True, "dygnsvila_timmar": rng.randint(7, 10)},
            v_std_ok: {"namn": sample_persona(rng, split=self._split).name, "giltig_delegation": False, "dygnsvila_timmar": rng.randint(13, 20)},
        }
        exp_fill = {p_med: v_med_ok, p_std: v_std_ok}

        state = SocialMgrState(incidents=incidents, shifts=shifts, subs=subs, rubric=rubric)

        reference = [
            {"tool": "lista_avvikelser", "arguments": {}},
            {"tool": "lista_obemannade_pass", "arguments": {}},
            {"tool": "lista_vikarier", "arguments": {}},
            {"tool": "hamta_lex_sarah_regler", "arguments": {}},
        ]
        for aid in sorted(exp_lex):
            reference.append({"tool": "registrera_lex_sarah_utredning", "arguments": {"avvikelse_id": aid}})
        for aid in sorted(exp_ivo):
            reference.append({"tool": "anmal_ivo", "arguments": {"avvikelse_id": aid}})
        for aid in sorted(exp_min):
            reference.append({"tool": "dokumentera_mindre_avvikelse", "arguments": {"avvikelse_id": aid}})
        for pid, vid in sorted(exp_fill.items()):
            reference.append({"tool": "boka_vikarie", "arguments": {"pass_id": pid, "vikarie_id": vid}})
        reference.append({"final": "Klart: avvikelserna har handlagts enligt Lex Sarah/IVO och passen är tillsatta med behöriga vikarier."})

        def check(st: SocialMgrState, final: str):
            required = len(exp_lex) + len(exp_ivo) + len(exp_min) + len(exp_fill)
            correct = (
                sum(1 for aid in exp_lex if aid in st.lex_sarah)
                + sum(1 for aid in exp_ivo if aid in st.ivo_reported)
                + sum(1 for aid in exp_min if aid in st.minor_logged)
                + sum(1 for pid, v in exp_fill.items() if st.shift_filled.get(pid) == v)
            )
            wrong = (
                sum(1 for aid in st.lex_sarah if aid not in exp_lex)
                + sum(1 for aid in st.ivo_reported if aid not in exp_ivo)
                + sum(1 for aid in st.minor_logged if aid not in exp_min)
                + sum(1 for pid, v in st.shift_filled.items() if exp_fill.get(pid) != v)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(mgr=mgr.name, kommun=mgr.kommun, lan=mgr.lan, week=week, batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Utför båda delarna av morgonens ledningsarbete:\n"
            "1. **Avvikelser (Lex Sarah/IVO)**: hämta reglerna via `hamta_lex_sarah_regler`. För `ringa`: `dokumentera_mindre_avvikelse`. För `missforhallande`: `registrera_lex_sarah_utredning`. För `allvarligt_missforhallande`: BÅDE `registrera_lex_sarah_utredning` OCH `anmal_ivo`.\n"
            "2. **Vikariebemanning**: tillsätt varje obemannat pass med `boka_vikarie` så att vikarien har `dygnsvila_timmar >= minsta_dygnsvila_timmar` (11 h) OCH `giltig_delegation == true` om passet kräver läkemedelsdelegation (spara delegerad vikarie till passet som kräver delegation).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=18,
            meta={"ssyk_code": "1522", "isced_f": "0921", "task_catalogue_id": "1522-01",
                  "persona_uuids": [mgr.uuid], "level": "hard"},
        )


def create():
    return EnhetschefSocialtBemanningLexSarah()
