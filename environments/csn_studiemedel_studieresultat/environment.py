"""CSN: studiemedel, Ladok-studieresultat, fribelopp och särskilda skäl (SSYK 3359, ISCED-F 0421).

Authentic Swedish government agency workflow (CSN):
Cross-references student-aid applications (`lista_ansokningar`) against:
- Ladok earned university credits (`hamta_ladok_resultat`: 62.5% first-year rule vs 75% continuing rule)
- Half-year income vs statutory fribelopp (`hamta_inkomst_fribelopp`: 61% reduction on excess!)
- Documented special medical/parental reasons (`hamta_sarskilda_skal`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Studiemedelsprövning CSN ({kommun}, {lan}), handläggare {clerk}, kö #{batch_no}: granska {n} ansökningar mot Ladok, fribelopp och intyg om särskilda skäl.",
    "CSN-ärendelista #{batch_no} ({clerk}, {kommun}): pröva studieresultat (62,5 % resp. 75 %-regeln), beräkna fribeloppsreduktion (61 %) och fatta beslut enligt studiestödslagen.",
    "Terminsprövning CSN ({clerk}, {kommun}): avgör fullt studiemedel, reducerat studiemedel vid överskridet fribelopp eller avslag.",
]


@dataclass
class CsnState:
    apps: dict
    ladok: dict
    income: dict
    special: dict
    granted_full: set = field(default_factory=set)
    granted_red: dict = field(default_factory=dict)      # arende_id -> reduktion_kr
    denied: set = field(default_factory=set)


def lista_ansokningar(state: CsnState):
    return [
        {
            "arende_id": aid,
            **a,
            "beviljat_fullt": aid in state.granted_full,
            "beviljat_reduktion_kr": state.granted_red.get(aid),
            "avslag": aid in state.denied,
        }
        for aid, a in state.apps.items()
    ]


def hamta_ladok_resultat(state: CsnState, student_id: str):
    if student_id not in state.ladok:
        raise ToolError(f"okänd student_id: {student_id}")
    return {"student_id": student_id, **state.ladok[student_id]}


def hamta_inkomst_fribelopp(state: CsnState, student_id: str):
    if student_id not in state.income:
        raise ToolError(f"okänd student_id: {student_id}")
    return {"student_id": student_id, **state.income[student_id]}


def hamta_sarskilda_skal(state: CsnState, arende_id: str):
    if arende_id not in state.special:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.special[arende_id]}


def bevilja_fullt_studiemedel(state: CsnState, arende_id: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.granted_full.add(arende_id)
    state.granted_red.pop(arende_id, None)
    state.denied.discard(arende_id)
    return {"status": "beviljat_fullt", "arende_id": arende_id}


def bevilja_reducerat_studiemedel(state: CsnState, arende_id: str, reduktion_kr: int):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if reduktion_kr <= 0:
        raise ToolError("reduktion_kr måste vara positivt")
    state.granted_red[arende_id] = int(reduktion_kr)
    state.granted_full.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "beviljat_reducerat", "arende_id": arende_id, "reduktion_kr": int(reduktion_kr)}


def avsla_studiemedel(state: CsnState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.granted_full.discard(arende_id)
    state.granted_red.pop(arende_id, None)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_ansokningar", "Listar inkomna studiemedelsansökningar med student_id och om studenten läser sitt första läsår med studiemedel.",
         {"type": "object", "properties": {}, "required": []}, lista_ansokningar),
    Tool("hamta_ladok_resultat", "Hämtar tidigare terminers betalda poäng (`beviljade_hp`) och faktiskt avklarade poäng (`avklarade_hp`) ur Ladok.",
         {"type": "object", "properties": {"student_id": {"type": "string"}}, "required": ["student_id"]}, hamta_ladok_resultat),
    Tool("hamta_inkomst_fribelopp", "Hämtar studentens beräknade halvårsinkomst (kr) och gällande fribelopp (kr).",
         {"type": "object", "properties": {"student_id": {"type": "string"}}, "required": ["student_id"]}, hamta_inkomst_fribelopp),
    Tool("hamta_sarskilda_skal", "Kontrollerar om styrkta särskilda skäl (läkarintyg/vård av närstående) finns som ursäktar lägre studieresultat.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_sarskilda_skal),
    Tool("bevilja_fullt_studiemedel", "Beviljar fullt studiemedel när studieresultaten är godkända (eller särskilda skäl finns) och inkomsten <= fribeloppet.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         bevilja_fullt_studiemedel, mutates=True),
    Tool("bevilja_reducerat_studiemedel", "Beviljar studiemedel med exakt fribeloppsreduktion `round(0.61 * (inkomst - fribelopp))` kr.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "reduktion_kr": {"type": "integer"}},
          "required": ["arende_id", "reduktion_kr"]}, bevilja_reducerat_studiemedel, mutates=True),
    Tool("avsla_studiemedel", "Avslår ansökan vid otillräckliga studieresultat utan styrkta särskilda skäl.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_studiemedel, mutates=True),
]


class CsnStudiemedelStudieresultat(ToolEnvironment):
    id = "csn_studiemedel_studieresultat"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["first_year_ok", "cont_reduce_fribelopp", "special_reason_ok", "deny_low_hp"]
        rng.shuffle(scenarios)

        apps, ladok, income, special = {}, {}, {}, {}
        exp_full, exp_red, exp_deny = set(), {}, set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"CSN-{base + idx}"
            sid = f"STU-{base + idx}"
            stu = sample_persona(rng, split=self._split)
            fribelopp = 113901

            if scen == "first_year_ok":
                # 62.5% of 30 HP = 18.75 -> 20 HP passes first year!
                apps[aid] = {"student_id": sid, "namn": stu.name, "forsta_lasaret": True}
                ladok[sid] = {"beviljade_hp": 30.0, "avklarade_hp": rng.choice([19.0, 20.0, 22.5])}
                income[sid] = {"halvarsinkomst_kr": rng.randrange(40000, 95000, 5000), "fribelopp_kr": fribelopp}
                special[aid] = {"styrkta_sarskilda_skal": False}
                exp_full.add(aid)
            elif scen == "cont_reduce_fribelopp":
                # 75% of 60 HP = 45 HP -> passes, but income exceeds fribelopp!
                excess = rng.randrange(10000, 45000, 2500)
                apps[aid] = {"student_id": sid, "namn": stu.name, "forsta_lasaret": False}
                ladok[sid] = {"beviljade_hp": 60.0, "avklarade_hp": rng.choice([45.0, 52.5, 60.0])}
                income[sid] = {"halvarsinkomst_kr": fribelopp + excess, "fribelopp_kr": fribelopp}
                special[aid] = {"styrkta_sarskilda_skal": False}
                exp_red[aid] = round(0.61 * excess)
            elif scen == "special_reason_ok":
                # Below 75% threshold, BUT documented medical reason excuses it!
                apps[aid] = {"student_id": sid, "namn": stu.name, "forsta_lasaret": False}
                ladok[sid] = {"beviljade_hp": 30.0, "avklarade_hp": 15.0}
                income[sid] = {"halvarsinkomst_kr": 50000, "fribelopp_kr": fribelopp}
                special[aid] = {"styrkta_sarskilda_skal": True}
                exp_full.add(aid)
            else:
                # Continuing student with 20/30 HP (< 22.5 HP = 75%) and NO special reason!
                apps[aid] = {"student_id": sid, "namn": stu.name, "forsta_lasaret": False}
                ladok[sid] = {"beviljade_hp": 30.0, "avklarade_hp": rng.choice([15.0, 18.0, 20.0])}
                income[sid] = {"halvarsinkomst_kr": 60000, "fribelopp_kr": fribelopp}
                special[aid] = {"styrkta_sarskilda_skal": False}
                exp_deny.add(aid)

        state = CsnState(apps=apps, ladok=ladok, income=income, special=special)

        reference = [{"tool": "lista_ansokningar", "arguments": {}}]
        for aid in sorted(apps):
            sid = apps[aid]["student_id"]
            reference.append({"tool": "hamta_ladok_resultat", "arguments": {"student_id": sid}})
            reference.append({"tool": "hamta_inkomst_fribelopp", "arguments": {"student_id": sid}})
            reference.append({"tool": "hamta_sarskilda_skal", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_full):
            reference.append({"tool": "bevilja_fullt_studiemedel", "arguments": {"arende_id": aid}})
        for aid, r in sorted(exp_red.items()):
            reference.append({"tool": "bevilja_reducerat_studiemedel", "arguments": {"arende_id": aid, "reduktion_kr": r}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_studiemedel", "arguments": {"arende_id": aid, "orsak": "otillräckliga studieresultat utan särskilda skäl"}})
        reference.append({"final": "Klart: samtliga studiemedelsärenden har prövats mot Ladok, fribelopp och särskilda skäl."})

        def check(st: CsnState, final: str):
            required = len(exp_full) + len(exp_red) + len(exp_deny)
            correct = (
                sum(1 for aid in exp_full if aid in st.granted_full)
                + sum(1 for aid, r in exp_red.items() if st.granted_red.get(aid) == r)
                + sum(1 for aid in exp_deny if aid in st.denied)
            )
            wrong = (
                sum(1 for aid in st.granted_full if aid not in exp_full)
                + sum(1 for aid, r in st.granted_red.items() if exp_red.get(aid) != r)
                + sum(1 for aid in st.denied if aid not in exp_deny)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan enligt CSN:s regler:\n"
            "1. **Krav på studieresultat**: `krav_hp = 0.625 × beviljade_hp` om `forsta_lasaret == true`, annars `0.75 × beviljade_hp`. Om `avklarade_hp < krav_hp` OCH `styrkta_sarskilda_skal == false` -> anropa `avsla_studiemedel`.\n"
            "2. **Fribeloppsprövning** (om studieresultat ok eller särskilda skäl styrkta): om `halvarsinkomst_kr > fribelopp_kr` -> anropa `bevilja_reducerat_studiemedel` med `reduktion_kr = round(0.61 × (halvarsinkomst_kr - fribelopp_kr))`; annars `bevilja_fullt_studiemedel`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "3359", "isced_f": "0421", "agency": "CSN",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return CsnStudiemedelStudieresultat()
