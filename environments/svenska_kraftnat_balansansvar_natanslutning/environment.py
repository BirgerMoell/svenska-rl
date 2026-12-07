"""Svenska kraftnät (SvK): stamnätsanslutning, effektkapacitet (SE1–SE4) och villkorade flexavtal (SSYK 2151, ISCED-F 0713).

Authentic Swedish national transmission grid operator (Svenska kraftnät) connection workflow:
- Lists high-voltage grid connection applications (`lista_natanslutningar`)
- Fetches regional substation capacity (`hamta_natkapacitet`: ledig_effekt_mw, flex_utrymme_mw)
- Fetches project maturity & collateral check (`hamta_mognad_och_sakerhet`: ekonomisk_sakerhet_ok, miljotillstand_ok)
- Actions: `bevilja_fast_anslutning`, `bevilja_villkorad_flex`, `avvisa_ansokan`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Stamnätsanslutning #{batch_no}, Svenska kraftnät ({kommun}, {lan}), nätplaneringsingenjör {clerk}: pröva {n} effektansökningar i elområdena SE1–SE4.",
    "Kapacitetsberedning #{batch_no} (Svenska kraftnät, {clerk}): stäm av sökt effekt (MW) mot ledig fast kapacitet, villkorat flexutrymme och ställd säkerhet.",
    "Anslutningskö SvK ({clerk}, {kommun}): bevilja fast anslutning, villkorad anslutning eller avvisa projekt utan kapacitet/säkerhet.",
]


@dataclass
class SvkState:
    apps: dict
    capacity: dict
    maturity: dict
    firm: set = field(default_factory=set)
    flex: set = field(default_factory=set)
    rejected: set = field(default_factory=set)


def lista_natanslutningar(state: SvkState):
    return [
        {
            "ans_id": aid,
            **a,
            "fast_anslutning": aid in state.firm,
            "villkorad_flex": aid in state.flex,
            "avvisad": aid in state.rejected,
        }
        for aid, a in state.apps.items()
    ]


def hamta_natkapacitet(state: SvkState, ans_id: str):
    if ans_id not in state.capacity:
        raise ToolError(f"okänt ans_id: {ans_id}")
    return {"ans_id": ans_id, **state.capacity[ans_id]}


def hamta_mognad_och_sakerhet(state: SvkState, ans_id: str):
    if ans_id not in state.maturity:
        raise ToolError(f"okänt ans_id: {ans_id}")
    return {"ans_id": ans_id, **state.maturity[ans_id]}


def bevilja_fast_anslutning(state: SvkState, ans_id: str):
    if ans_id not in state.apps:
        raise ToolError(f"okänt ans_id: {ans_id}")
    state.firm.add(ans_id)
    state.flex.discard(ans_id)
    state.rejected.discard(ans_id)
    return {"status": "fast_anslutning", "ans_id": ans_id}


def bevilja_villkorad_flex(state: SvkState, ans_id: str, villkor: str):
    if ans_id not in state.apps:
        raise ToolError(f"okänt ans_id: {ans_id}")
    state.flex.add(ans_id)
    state.firm.discard(ans_id)
    state.rejected.discard(ans_id)
    return {"status": "villkorad_flex", "ans_id": ans_id, "villkor": villkor}


def avvisa_ansokan(state: SvkState, ans_id: str, orsak: str):
    if ans_id not in state.apps:
        raise ToolError(f"okänt ans_id: {ans_id}")
    state.rejected.add(ans_id)
    state.firm.discard(ans_id)
    state.flex.discard(ans_id)
    return {"status": "avvisad", "ans_id": ans_id, "orsak": orsak}


TOOLS = [
    Tool("lista_natanslutningar", "Listar effektansökningar med ans_id, elområde (SE1–SE4), anläggningstyp och sökt effekt (sokt_mw).",
         {"type": "object", "properties": {}, "required": []}, lista_natanslutningar),
    Tool("hamta_natkapacitet", "Hämtar ledig fast kapacitet (ledig_fast_mw) och tillgängligt villkorat flexutrymme (flex_utrymme_mw) i stationen.",
         {"type": "object", "properties": {"ans_id": {"type": "string"}}, "required": ["ans_id"]}, hamta_natkapacitet),
    Tool("hamta_mognad_och_sakerhet", "Hämtar ekonomisk_sakerhet_ok (bool) och om sökanden accepterar villkorad frånkoppling (accepterar_flex: bool).",
         {"type": "object", "properties": {"ans_id": {"type": "string"}}, "required": ["ans_id"]}, hamta_mognad_och_sakerhet),
    Tool("bevilja_fast_anslutning", "Beviljar fast anslutning när säkerhet är OK och `sokt_mw <= ledig_fast_mw`.",
         {"type": "object", "properties": {"ans_id": {"type": "string"}}, "required": ["ans_id"]}, bevilja_fast_anslutning, mutates=True),
    Tool("bevilja_villkorad_flex", "Beviljar villkorad anslutning när säkerhet är OK, `sokt_mw > ledig_fast_mw`, `sokt_mw <= ledig_fast_mw + flex_utrymme_mw` och `accepterar_flex == true`.",
         {"type": "object", "properties": {"ans_id": {"type": "string"}, "villkor": {"type": "string"}},
          "required": ["ans_id", "villkor"]}, bevilja_villkorad_flex, mutates=True),
    Tool("avvisa_ansokan", "Avvisar ansökan vid saknad säkerhet, otillräcklig total kapacitet eller nekad flexibilitet.",
         {"type": "object", "properties": {"ans_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["ans_id", "orsak"]}, avvisa_ansokan, mutates=True),
]


class SvenskaKraftnatBalansansvarNatanslutning(ToolEnvironment):
    id = "svenska_kraftnat_balansansvar_natanslutning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["firm_approve", "flex_approve", "reject_no_collateral", "reject_no_capacity"]
        rng.shuffle(scenarios)

        apps, capacity, maturity = {}, {}, {}
        exp_firm, exp_flex, exp_rej = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"SVK-{base + idx}"
            if scen == "firm_approve":
                mw = rng.randrange(60, 140, 20)
                apps[aid] = {"elomrade": "SE1", "typ": "Vätgas / grönt stål", "sokt_mw": mw}
                capacity[aid] = {"ledig_fast_mw": mw + 40, "flex_utrymme_mw": 50}
                maturity[aid] = {"ekonomisk_sakerhet_ok": True, "accepterar_flex": False}
                exp_firm.add(aid)
            elif scen == "flex_approve":
                mw = rng.randrange(100, 180, 20)
                apps[aid] = {"elomrade": "SE3", "typ": "Batterilager / datacenter", "sokt_mw": mw}
                capacity[aid] = {"ledig_fast_mw": mw - 40, "flex_utrymme_mw": 80}
                maturity[aid] = {"ekonomisk_sakerhet_ok": True, "accepterar_flex": True}
                exp_flex.add(aid)
            elif scen == "reject_no_collateral":
                apps[aid] = {"elomrade": "SE2", "typ": "Vindkraftspark", "sokt_mw": 80}
                capacity[aid] = {"ledig_fast_mw": 150, "flex_utrymme_mw": 50}
                maturity[aid] = {"ekonomisk_sakerhet_ok": False, "accepterar_flex": True}
                exp_rej.add(aid)
            else:
                apps[aid] = {"elomrade": "SE4", "typ": "Industriutbyggnad", "sokt_mw": 220}
                capacity[aid] = {"ledig_fast_mw": 60, "flex_utrymme_mw": 80}
                maturity[aid] = {"ekonomisk_sakerhet_ok": True, "accepterar_flex": True}
                exp_rej.add(aid)

        state = SvkState(apps=apps, capacity=capacity, maturity=maturity)

        reference = [{"tool": "lista_natanslutningar", "arguments": {}}]
        for aid in sorted(apps):
            reference.append({"tool": "hamta_natkapacitet", "arguments": {"ans_id": aid}})
            reference.append({"tool": "hamta_mognad_och_sakerhet", "arguments": {"ans_id": aid}})
        for aid in sorted(exp_rej):
            reference.append({"tool": "avvisa_ansokan", "arguments": {"ans_id": aid, "orsak": "saknad säkerhet eller otillräcklig kapacitet"}})
        for aid in sorted(exp_firm):
            reference.append({"tool": "bevilja_fast_anslutning", "arguments": {"ans_id": aid}})
        for aid in sorted(exp_flex):
            reference.append({"tool": "bevilja_villkorad_flex", "arguments": {"ans_id": aid, "villkor": "villkorad effektbegränsning vid flaskhals"}})
        reference.append({"final": "Klart: samtliga stamnätsanslutningar vid Svenska kraftnät har beretts."})

        def check(st: SvkState, final: str):
            required = len(exp_firm) + len(exp_flex) + len(exp_rej)
            correct = (
                sum(1 for a in exp_firm if a in st.firm)
                + sum(1 for a in exp_flex if a in st.flex)
                + sum(1 for a in exp_rej if a in st.rejected)
            )
            wrong = (
                sum(1 for a in st.firm if a not in exp_firm)
                + sum(1 for a in st.flex if a not in exp_flex)
                + sum(1 for a in st.rejected if a not in exp_rej)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje effektansökan i strikt prioritetsordning:\n"
            "1. **Avvisa direkt** (`avvisa_ansokan`): om `ekonomisk_sakerhet_ok == false`.\n"
            "2. **Fast anslutning** (`bevilja_fast_anslutning`): om `sokt_mw <= ledig_fast_mw`.\n"
            "3. **Villkorad flexanslutning** (`bevilja_villkorad_flex`): om `sokt_mw <= ledig_fast_mw + flex_utrymme_mw` och `accepterar_flex == true`.\n"
            "4. **Avvisa** (`avvisa_ansokan`): i övriga fall.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2151", "isced_f": "0713", "agency": "Svenska kraftnät",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return SvenskaKraftnatBalansansvarNatanslutning()
