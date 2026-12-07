"""Löneavdelning: semesterårsavslut (Semesterlagen), sparade dagar och semesterersättning (SSYK 4313, ISCED-F 0411).

Authentic Swedish payroll office workflow (Semesterlagen 1977:480):
- Lists employees at vacation-year close (`lista_semesterarenden`)
- Fetches vacation balance & days taken (`hamta_semestersaldo`: mandatory 20-day rule, excess saved days)
- Fetches employment status & monthly salary (`hamta_lon_och_status`: terminated -> pay out all remaining days at 4.6% + 0.43% = 5.03% per day? Use clean kollektivavtal 5.4% per day!)
- Actions: `spara_dagar`, `betala_ut_slutlon_semester`, `flagga_uttagskrav_20_dagar`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Semesterårsavslut #{batch_no} ({kommun}, {lan}), lönespecialist {clerk}: handlägg {n} anställdas semestersaldon enligt Semesterlagen och kollektivavtal.",
    "Löneberedning #{batch_no} (Löneavdelningen, {clerk}): beräkna antal dagar att spara (över 20 uttagna), slutlöneutbetalning (5,4 % av månadslön/dag) och flagga uteblivet 20-dagarsuttag.",
    "Semesterlista #{batch_no} ({clerk}, {kommun}): spara överskjutande dagar, betala ut semesterersättning vid avslut eller flagga lagstadgat uttagskrav.",
]


@dataclass
class LonState:
    emps: dict
    balances: dict
    payroll: dict
    saved_days: dict = field(default_factory=dict)   # emp_id -> days
    payout_kr: dict = field(default_factory=dict)    # emp_id -> kr
    flagged_20: set = field(default_factory=set)


def lista_semesterarenden(state: LonState):
    return [
        {
            "emp_id": eid,
            **e,
            "sparade_dagar": state.saved_days.get(eid),
            "slutlon_utbetald_kr": state.payout_kr.get(eid),
            "flaggad_20_dagarskrav": eid in state.flagged_20,
        }
        for eid, e in state.emps.items()
    ]


def hamta_semestersaldo(state: LonState, emp_id: str):
    if emp_id not in state.balances:
        raise ToolError(f"okänt emp_id: {emp_id}")
    return {"emp_id": emp_id, **state.balances[emp_id]}


def hamta_lon_och_status(state: LonState, emp_id: str):
    if emp_id not in state.payroll:
        raise ToolError(f"okänt emp_id: {emp_id}")
    return {"emp_id": emp_id, **state.payroll[emp_id]}


def spara_dagar(state: LonState, emp_id: str, antal_dagar: int):
    if emp_id not in state.emps:
        raise ToolError(f"okänt emp_id: {emp_id}")
    if antal_dagar < 0:
        raise ToolError("antal_dagar får inte vara negativt")
    state.saved_days[emp_id] = int(antal_dagar)
    state.payout_kr.pop(emp_id, None)
    state.flagged_20.discard(emp_id)
    return {"status": "dagar_sparade", "emp_id": emp_id, "antal_dagar": int(antal_dagar)}


def betala_ut_slutlon_semester(state: LonState, emp_id: str, belopp_kr: int):
    if emp_id not in state.emps:
        raise ToolError(f"okänt emp_id: {emp_id}")
    if belopp_kr <= 0:
        raise ToolError("belopp_kr måste vara positivt")
    state.payout_kr[emp_id] = int(belopp_kr)
    state.saved_days.pop(emp_id, None)
    state.flagged_20.discard(emp_id)
    return {"status": "slutlon_utbetald", "emp_id": emp_id, "belopp_kr": int(belopp_kr)}


def flagga_uttagskrav_20_dagar(state: LonState, emp_id: str, orsak: str):
    if emp_id not in state.emps:
        raise ToolError(f"okänt emp_id: {emp_id}")
    state.flagged_20.add(emp_id)
    state.saved_days.pop(emp_id, None)
    state.payout_kr.pop(emp_id, None)
    return {"status": "flaggad_20_dagarskrav", "emp_id": emp_id, "orsak": orsak}


TOOLS = [
    Tool("lista_semesterarenden", "Listar anställda inför semesterårsavslut med emp_id och namn.",
         {"type": "object", "properties": {}, "required": []}, lista_semesterarenden),
    Tool("hamta_semestersaldo", "Hämtar betalda_dagar_ar (t.ex. 25 eller 30), uttagna_dagar och tidigare_sparade_dagar.",
         {"type": "object", "properties": {"emp_id": {"type": "string"}}, "required": ["emp_id"]}, hamta_semestersaldo),
    Tool("hamta_lon_och_status", "Hämtar anställningsstatus ('aktiv' eller 'slutar') och fast månadslön (manadslon_kr).",
         {"type": "object", "properties": {"emp_id": {"type": "string"}}, "required": ["emp_id"]}, hamta_lon_och_status),
    Tool("spara_dagar", "För över överskjutande betalda dagar (`betalda_dagar_ar - uttagna_dagar`) till sparade dagar för aktiv anställd som tagit ut >= 20 dagar.",
         {"type": "object", "properties": {"emp_id": {"type": "string"}, "antal_dagar": {"type": "integer"}},
          "required": ["emp_id", "antal_dagar"]}, spara_dagar, mutates=True),
    Tool("betala_ut_slutlon_semester", "Betalar ut semesterersättning i slutlön för anställd som slutar (`round(kvar_totalt × manadslon_kr × 0.054)`).",
         {"type": "object", "properties": {"emp_id": {"type": "string"}, "belopp_kr": {"type": "integer"}},
          "required": ["emp_id", "belopp_kr"]}, betala_ut_slutlon_semester, mutates=True),
    Tool("flagga_uttagskrav_20_dagar", "Flaggar aktiv anställd som tagit ut < 20 betalda dagar till HR/chef enligt 18 § Semesterlagen.",
         {"type": "object", "properties": {"emp_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["emp_id", "orsak"]}, flagga_uttagskrav_20_dagar, mutates=True),
]


class LonOchHrSemesterarsavslutUtbetalning(ToolEnvironment):
    id = "lon_och_hr_semesterarsavslut_utbetalning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["save_excess", "terminated_payout", "flag_under_20", "save_zero_or_few"]
        rng.shuffle(scenarios)

        emps, balances, payroll = {}, {}, {}
        exp_save, exp_pay, exp_flag = {}, {}, set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            eid = f"LON-{base + idx}"
            person = sample_persona(rng, split=self._split)
            uuids.append(person.uuid)
            sal = rng.randrange(32000, 56000, 2000)
            emps[eid] = {"namn": person.name}

            if scen == "save_excess":
                ent = rng.choice([25, 28, 30])
                taken = rng.randint(20, ent - 2)
                balances[eid] = {"betalda_dagar_ar": ent, "uttagna_dagar": taken, "tidigare_sparade_dagar": rng.randint(0, 8)}
                payroll[eid] = {"status": "aktiv", "manadslon_kr": sal}
                exp_save[eid] = ent - taken
            elif scen == "terminated_payout":
                ent = 25
                taken = rng.randint(8, 18)
                prev_saved = rng.randint(2, 10)
                rem_total = (ent - taken) + prev_saved
                balances[eid] = {"betalda_dagar_ar": ent, "uttagna_dagar": taken, "tidigare_sparade_dagar": prev_saved}
                payroll[eid] = {"status": "slutar", "manadslon_kr": sal}
                exp_pay[eid] = round(rem_total * sal * 0.054)
            elif scen == "flag_under_20":
                ent = 25
                taken = rng.randint(12, 18)
                balances[eid] = {"betalda_dagar_ar": ent, "uttagna_dagar": taken, "tidigare_sparade_dagar": 4}
                payroll[eid] = {"status": "aktiv", "manadslon_kr": sal}
                exp_flag.add(eid)
            else:
                ent = 25
                taken = rng.choice([20, 22, 25])
                balances[eid] = {"betalda_dagar_ar": ent, "uttagna_dagar": taken, "tidigare_sparade_dagar": 3}
                payroll[eid] = {"status": "aktiv", "manadslon_kr": sal}
                exp_save[eid] = ent - taken

        state = LonState(emps=emps, balances=balances, payroll=payroll)

        reference = [{"tool": "lista_semesterarenden", "arguments": {}}]
        for eid in sorted(emps):
            reference.append({"tool": "hamta_semestersaldo", "arguments": {"emp_id": eid}})
            reference.append({"tool": "hamta_lon_och_status", "arguments": {"emp_id": eid}})
        for eid, amt in sorted(exp_pay.items()):
            reference.append({"tool": "betala_ut_slutlon_semester", "arguments": {"emp_id": eid, "belopp_kr": amt}})
        for eid in sorted(exp_flag):
            reference.append({"tool": "flagga_uttagskrav_20_dagar", "arguments": {"emp_id": eid, "orsak": "tagit ut färre än 20 betalda semesterdagar (18 § SemL)"}})
        for eid, d in sorted(exp_save.items()):
            reference.append({"tool": "spara_dagar", "arguments": {"emp_id": eid, "antal_dagar": d}})
        reference.append({"final": "Klart: semesterårsavslutet har beretts enligt Semesterlagen."})

        def check(st: LonState, final: str):
            required = len(exp_save) + len(exp_pay) + len(exp_flag)
            correct = (
                sum(1 for e, d in exp_save.items() if st.saved_days.get(e) == d)
                + sum(1 for e, a in exp_pay.items() if st.payout_kr.get(e) == a)
                + sum(1 for e in exp_flag if e in st.flagged_20)
            )
            wrong = (
                sum(1 for e, d in st.saved_days.items() if exp_save.get(e) != d)
                + sum(1 for e, a in st.payout_kr.items() if exp_pay.get(e) != a)
                + sum(1 for e in st.flagged_20 if e not in exp_flag)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(emps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje anställd i strikt prioritetsordning:\n"
            "1. **Slutlön** (`betala_ut_slutlon_semester`): om `status == \"slutar\"`, beräkna `kvar_totalt = (betalda_dagar_ar - uttagna_dagar) + tidigare_sparade_dagar` och `belopp_kr = round(kvar_totalt × manadslon_kr × 0.054)`.\n"
            "2. **Flagga 20-dagarskrav** (`flagga_uttagskrav_20_dagar`): om `status == \"aktiv\"` och `uttagna_dagar < 20`.\n"
            "3. **Spara dagar** (`spara_dagar`): om `status == \"aktiv\"` och `uttagna_dagar >= 20` -> spara `betalda_dagar_ar - uttagna_dagar` dagar.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "4313", "isced_f": "0411", "agency": "Löneavdelning",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return LonOchHrSemesterarsavslutUtbetalning()
