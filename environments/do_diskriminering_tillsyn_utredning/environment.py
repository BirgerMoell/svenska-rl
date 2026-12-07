"""Diskrimineringsombudsmannen (DO): tillsyn enligt Diskrimineringslagen (DL) och facklig företrädesrätt (SSYK 2615, ISCED-F 0421).

Authentic Swedish Equality Ombudsman (DO) intake & supervision workflow (Diskrimineringslagen 2008:567):
- Lists incoming discrimination tips (`lista_do_anmalningar`)
- Checks legal criteria (`hamta_lagprovning`: statutory protected ground, <= 24 months old)
- Checks union-representation priority (`hamta_facklig_status`: 6 kap. 2 § DL — union represents member in workplace disputes!)
- Actions: `avskriv_anmalan`, `hanvisa_fackforbund`, `inled_tillsyn_do`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Anmälningskö DO ({kommun}, {lan}), jurist {clerk}, bunt #{batch_no}: bedöm {n} diskrimineringsanmälningar enligt diskrimineringslagen (2008:567).",
    "DO-triage #{batch_no} (Diskrimineringsombudsmannen, {clerk}): pröva diskrimineringsgrund, 2-årspreskription och fackförbunds företrädesrätt (6 kap. 2 § DL).",
    "Ärendelista DO ({clerk}, {kommun}): avskriv ej omfattade/preskriberade anmälningar, hänvisa fackligt anslutna i arbetslivet eller inled DO-tillsyn.",
]


@dataclass
class DoState:
    tips: dict
    legal: dict
    union: dict
    dismissed: set = field(default_factory=set)
    referred_union: set = field(default_factory=set)
    investigated: set = field(default_factory=set)


def lista_do_anmalningar(state: DoState):
    return [
        {
            "do_id": did,
            **t,
            "avskriven": did in state.dismissed,
            "hanvisad_fack": did in state.referred_union,
            "tillsyn_inledd": did in state.investigated,
        }
        for did, t in state.tips.items()
    ]


def hamta_lagprovning(state: DoState, do_id: str):
    if do_id not in state.legal:
        raise ToolError(f"okänt do_id: {do_id}")
    return {"do_id": do_id, **state.legal[do_id]}


def hamta_facklig_status(state: DoState, do_id: str):
    if do_id not in state.union:
        raise ToolError(f"okänt do_id: {do_id}")
    return {"do_id": do_id, **state.union[do_id]}


def avskriv_anmalan(state: DoState, do_id: str, orsak: str):
    if do_id not in state.tips:
        raise ToolError(f"okänt do_id: {do_id}")
    state.dismissed.add(do_id)
    state.referred_union.discard(do_id)
    state.investigated.discard(do_id)
    return {"status": "avskriven", "do_id": do_id, "orsak": orsak}


def hanvisa_fackforbund(state: DoState, do_id: str):
    if do_id not in state.tips:
        raise ToolError(f"okänt do_id: {do_id}")
    state.referred_union.add(do_id)
    state.dismissed.discard(do_id)
    state.investigated.discard(do_id)
    return {"status": "hanvisad_fack", "do_id": do_id}


def inled_tillsyn_do(state: DoState, do_id: str):
    if do_id not in state.tips:
        raise ToolError(f"okänt do_id: {do_id}")
    state.investigated.add(do_id)
    state.dismissed.discard(do_id)
    state.referred_union.discard(do_id)
    return {"status": "tillsyn_inledd", "do_id": do_id}


TOOLS = [
    Tool("lista_do_anmalningar", "Listar inkomna anmälningar med do_id, område ('arbetsliv', 'utbildning', 'bostad') och kort beskrivning.",
         {"type": "object", "properties": {}, "required": []}, lista_do_anmalningar),
    Tool("hamta_lagprovning", "Hämtar lagstadgad_diskrimineringsgrund (bool) och antal månader sedan händelsen (manader_sedan_handelse; preskription > 24 mån).",
         {"type": "object", "properties": {"do_id": {"type": "string"}}, "required": ["do_id"]}, hamta_lagprovning),
    Tool("hamta_facklig_status", "Hämtar fackmedlem (bool) och om fackförbundet avstått från att företräda medlemmen (fack_avstatt: bool).",
         {"type": "object", "properties": {"do_id": {"type": "string"}}, "required": ["do_id"]}, hamta_facklig_status),
    Tool("avskriv_anmalan", "Avskriver anmälan när lagstadgad diskrimineringsgrund saknas eller händelsen är preskriberad (> 24 mån).",
         {"type": "object", "properties": {"do_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["do_id", "orsak"]}, avskriv_anmalan, mutates=True),
    Tool("hanvisa_fackforbund", "Hänvisar arbetslivsärende till fackförbundet enligt 6 kap. 2 § DL när anmälaren är fackmedlem och facket inte avstått.",
         {"type": "object", "properties": {"do_id": {"type": "string"}}, "required": ["do_id"]}, hanvisa_fackforbund, mutates=True),
    Tool("inled_tillsyn_do", "Inleder DO-tillsyn för prövningsbart ärende där DO har talerätt.",
         {"type": "object", "properties": {"do_id": {"type": "string"}}, "required": ["do_id"]}, inled_tillsyn_do, mutates=True),
]


class DoDiskrimineringTillsynUtredning(ToolEnvironment):
    id = "do_diskriminering_tillsyn_utredning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["dismiss_no_ground_or_old", "refer_union", "investigate_union_declined", "investigate_housing"]
        rng.shuffle(scenarios)

        tips, legal, union = {}, {}, {}
        exp_dis, exp_ref, exp_inv = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            did = f"DO-{base + idx}/2026"
            if scen == "dismiss_no_ground_or_old":
                if rng.random() < 0.5:
                    tips[did] = {"omrade": "arbetsliv", "beskrivning": "Konflikt om semesterplanering (ej diskrimineringsgrund)"}
                    legal[did] = {"lagstadgad_diskrimineringsgrund": False, "manader_sedan_handelse": 4}
                else:
                    tips[did] = {"omrade": "utbildning", "beskrivning": "Åldersdiskriminering antagning (3 år sedan)"}
                    legal[did] = {"lagstadgad_diskrimineringsgrund": True, "manader_sedan_handelse": 36}
                union[did] = {"fackmedlem": False, "fack_avstatt": False}
                exp_dis.add(did)
            elif scen == "refer_union":
                tips[did] = {"omrade": "arbetsliv", "beskrivning": "Nekad förlängning vid graviditet (kön)"}
                legal[did] = {"lagstadgad_diskrimineringsgrund": True, "manader_sedan_handelse": rng.randint(2, 10)}
                union[did] = {"fackmedlem": True, "fack_avstatt": False}
                exp_ref.add(did)
            elif scen == "investigate_union_declined":
                tips[did] = {"omrade": "arbetsliv", "beskrivning": "Bristande tillgänglighet (funktionsnedsättning)"}
                legal[did] = {"lagstadgad_diskrimineringsgrund": True, "manader_sedan_handelse": rng.randint(3, 12)}
                union[did] = {"fackmedlem": True, "fack_avstatt": True}
                exp_inv.add(did)
            else:
                tips[did] = {"omrade": "bostad", "beskrivning": "Nekad lägenhetsvisning (etnisk tillhörighet)"}
                legal[did] = {"lagstadgad_diskrimineringsgrund": True, "manader_sedan_handelse": rng.randint(1, 8)}
                union[did] = {"fackmedlem": True, "fack_avstatt": False}  # Not arbetsliv -> union priority doesn't apply!
                exp_inv.add(did)

        state = DoState(tips=tips, legal=legal, union=union)

        reference = [{"tool": "lista_do_anmalningar", "arguments": {}}]
        for did in sorted(tips):
            reference.append({"tool": "hamta_lagprovning", "arguments": {"do_id": did}})
            reference.append({"tool": "hamta_facklig_status", "arguments": {"do_id": did}})
        for did in sorted(exp_dis):
            reference.append({"tool": "avskriv_anmalan", "arguments": {"do_id": did, "orsak": "saknar lagstadgad diskrimineringsgrund eller preskriberad (> 24 mån)"}})
        for did in sorted(exp_ref):
            reference.append({"tool": "hanvisa_fackforbund", "arguments": {"do_id": did}})
        for did in sorted(exp_inv):
            reference.append({"tool": "inled_tillsyn_do", "arguments": {"do_id": did}})
        reference.append({"final": "Klart: samtliga diskrimineringsanmälningar vid DO har prövats."})

        def check(st: DoState, final: str):
            required = len(exp_dis) + len(exp_ref) + len(exp_inv)
            correct = (
                sum(1 for d in exp_dis if d in st.dismissed)
                + sum(1 for d in exp_ref if d in st.referred_union)
                + sum(1 for d in exp_inv if d in st.investigated)
            )
            wrong = (
                sum(1 for d in st.dismissed if d not in exp_dis)
                + sum(1 for d in st.referred_union if d not in exp_ref)
                + sum(1 for d in st.investigated if d not in exp_inv)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(tips), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje anmälan i strikt prioritetsordning:\n"
            "1. **Avskriv** (`avskriv_anmalan`): om `lagstadgad_diskrimineringsgrund == false` ELLER `manader_sedan_handelse > 24`.\n"
            "2. **Hänvisa till fackförbund** (`hanvisa_fackforbund`): om `omrade == \"arbetsliv\"`, `fackmedlem == true` och `fack_avstatt == false`.\n"
            "3. **Inled DO-tillsyn** (`inled_tillsyn_do`): för övriga prövningsbara anmälningar (inkl. bostad/utbildning eller då facket avstått).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2615", "isced_f": "0421", "agency": "Diskrimineringsombudsmannen",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return DoDiskrimineringTillsynUtredning()
