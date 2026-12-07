"""Folkhälsomyndigheten (FHM): SmiNet-utbrottstriage, smittskyddslagen och WHO IHR-larm (SSYK 2211, ISCED-F 0912).

Authentic Public Health Agency of Sweden (Folkhälsomyndigheten) outbreak triage workflow:
- Lists incoming SmiNet epidemiological clusters (`lista_sminet_kluster`)
- Fetches microbiology lab confirmation & legal classification (`hamta_labbklassning`: samhällsfarlig / allmänfarlig / övrig)
- Fetches regional spread across Swedish regions (`hamta_regional_spridning`)
- Actions: `rutinovervakning`, `nationell_utbrottssamordning`, `akut_larm_who_ihr`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "SmiNet-bevakning #{batch_no}, Folkhälsomyndigheten ({kommun}, {lan}), utredare {clerk}: triagera {n} smittskyddskluster enligt smittskyddslagen (2004:168).",
    "Utbrottstriage #{batch_no} (Folkhälsomyndigheten, {clerk}): stäm av mikrobiologisk klassning och regional spridning för beslut om rutinövervakning, nationell samordning eller WHO IHR-larm.",
    "Epidemiologisk lista FHM ({clerk}, {kommun}): bedöm samhällsfarlig/allmänfarlig sjukdom och flerrregional spridning i SmiNet.",
]


@dataclass
class FhmState:
    clusters: dict
    labs: dict
    spread: dict
    routine: set = field(default_factory=set)
    national: set = field(default_factory=set)
    who_ihr: set = field(default_factory=set)


def lista_sminet_kluster(state: FhmState):
    return [
        {
            "kluster_id": kid,
            **c,
            "rutinovervakning": kid in state.routine,
            "nationell_samordning": kid in state.national,
            "who_ihr_larm": kid in state.who_ihr,
        }
        for kid, c in state.clusters.items()
    ]


def hamta_labbklassning(state: FhmState, kluster_id: str):
    if kluster_id not in state.labs:
        raise ToolError(f"okänt kluster_id: {kluster_id}")
    return {"kluster_id": kluster_id, **state.labs[kluster_id]}


def hamta_regional_spridning(state: FhmState, kluster_id: str):
    if kluster_id not in state.spread:
        raise ToolError(f"okänt kluster_id: {kluster_id}")
    return {"kluster_id": kluster_id, **state.spread[kluster_id]}


def rutinovervakning(state: FhmState, kluster_id: str):
    if kluster_id not in state.clusters:
        raise ToolError(f"okänt kluster_id: {kluster_id}")
    state.routine.add(kluster_id)
    state.national.discard(kluster_id)
    state.who_ihr.discard(kluster_id)
    return {"status": "rutinovervakning", "kluster_id": kluster_id}


def nationell_utbrottssamordning(state: FhmState, kluster_id: str, orsak: str):
    if kluster_id not in state.clusters:
        raise ToolError(f"okänt kluster_id: {kluster_id}")
    state.national.add(kluster_id)
    state.routine.discard(kluster_id)
    state.who_ihr.discard(kluster_id)
    return {"status": "nationell_samordning", "kluster_id": kluster_id, "orsak": orsak}


def akut_larm_who_ihr(state: FhmState, kluster_id: str, orsak: str):
    if kluster_id not in state.clusters:
        raise ToolError(f"okänt kluster_id: {kluster_id}")
    state.who_ihr.add(kluster_id)
    state.routine.discard(kluster_id)
    state.national.discard(kluster_id)
    return {"status": "who_ihr_larm", "kluster_id": kluster_id, "orsak": orsak}


TOOLS = [
    Tool("lista_sminet_kluster", "Listar SmiNet-kluster med kluster_id, patogen och antal anmälda fall.",
         {"type": "object", "properties": {}, "required": []}, lista_sminet_kluster),
    Tool("hamta_labbklassning", "Hämtar laglig klassning ('samhallsfarlig', 'allmanfarlig', 'anmalningspliktig') och om helgenomsekvensering (WGS) bekräftar gemensam smittkälla.",
         {"type": "object", "properties": {"kluster_id": {"type": "string"}}, "required": ["kluster_id"]}, hamta_labbklassning),
    Tool("hamta_regional_spridning", "Hämtar antal berörda regioner i Sverige samt om internationell smittkoppling finns.",
         {"type": "object", "properties": {"kluster_id": {"type": "string"}}, "required": ["kluster_id"]}, hamta_regional_spridning),
    Tool("rutinovervakning", "Lägger klustret på fortsatt regional rutinövervakning.",
         {"type": "object", "properties": {"kluster_id": {"type": "string"}}, "required": ["kluster_id"]}, rutinovervakning, mutates=True),
    Tool("nationell_utbrottssamordning", "Startar nationell utbrottssamordning med regionala smittskyddsläkare vid >= 3 regioner (eller allmänfarlig sjukdom med >= 2 regioner + WGS-koppling).",
         {"type": "object", "properties": {"kluster_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["kluster_id", "orsak"]}, nationell_utbrottssamordning, mutates=True),
    Tool("akut_larm_who_ihr", "Skickar akut larm enligt WHO IHR (24 h) vid bekräftad samhällsfarlig sjukdom eller allmänfarlig med internationell koppling.",
         {"type": "object", "properties": {"kluster_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["kluster_id", "orsak"]}, akut_larm_who_ihr, mutates=True),
]


class FolkhalsomyndighetenSmittskyddUtbrottTillsyn(ToolEnvironment):
    id = "folkhalsomyndigheten_smittskydd_utbrott_tillsyn"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["routine_local", "national_multi_region", "national_wgs_allman", "who_ihr_urgent"]
        rng.shuffle(scenarios)

        clusters, labs, spread = {}, {}, {}
        exp_rout, exp_nat, exp_who = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            kid = f"SMI-{base + idx}"
            if scen == "routine_local":
                clusters[kid] = {"patogen": "Campylobacter", "antal_fall": rng.randint(4, 12)}
                labs[kid] = {"klassning": "anmalningspliktig", "wgs_gemensam_kalla": False}
                spread[kid] = {"antal_regioner": 1, "internationell_koppling": False}
                exp_rout.add(kid)
            elif scen == "national_multi_region":
                clusters[kid] = {"patogen": "Salmonella Enteritidis", "antal_fall": rng.randint(18, 45)}
                labs[kid] = {"klassning": "allmanfarlig", "wgs_gemensam_kalla": True}
                spread[kid] = {"antal_regioner": rng.randint(3, 7), "internationell_koppling": False}
                exp_nat.add(kid)
            elif scen == "national_wgs_allman":
                clusters[kid] = {"patogen": "EHEC O157", "antal_fall": rng.randint(8, 20)}
                labs[kid] = {"klassning": "allmanfarlig", "wgs_gemensam_kalla": True}
                spread[kid] = {"antal_regioner": 2, "internationell_koppling": False}
                exp_nat.add(kid)
            else:
                if rng.random() < 0.5:
                    clusters[kid] = {"patogen": "Viral hemorragisk feber (misstänkt)", "antal_fall": 2}
                    labs[kid] = {"klassning": "samhallsfarlig", "wgs_gemensam_kalla": True}
                    spread[kid] = {"antal_regioner": 1, "internationell_koppling": True}
                else:
                    clusters[kid] = {"patogen": "Mässling", "antal_fall": rng.randint(5, 11)}
                    labs[kid] = {"klassning": "allmanfarlig", "wgs_gemensam_kalla": True}
                    spread[kid] = {"antal_regioner": 2, "internationell_koppling": True}
                exp_who.add(kid)

        state = FhmState(clusters=clusters, labs=labs, spread=spread)

        reference = [{"tool": "lista_sminet_kluster", "arguments": {}}]
        for kid in sorted(clusters):
            reference.append({"tool": "hamta_labbklassning", "arguments": {"kluster_id": kid}})
            reference.append({"tool": "hamta_regional_spridning", "arguments": {"kluster_id": kid}})
        for kid in sorted(exp_who):
            reference.append({"tool": "akut_larm_who_ihr", "arguments": {"kluster_id": kid, "orsak": "samhällsfarlig sjukdom eller internationell smittkoppling"}})
        for kid in sorted(exp_nat):
            reference.append({"tool": "nationell_utbrottssamordning", "arguments": {"kluster_id": kid, "orsak": "flerrregionalt utbrott / WGS-kopplat allmänfarligt kluster"}})
        for kid in sorted(exp_rout):
            reference.append({"tool": "rutinovervakning", "arguments": {"kluster_id": kid}})
        reference.append({"final": "Klart: samtliga SmiNet-kluster har triagerats enligt smittskyddslagen."})

        def check(st: FhmState, final: str):
            required = len(exp_rout) + len(exp_nat) + len(exp_who)
            correct = (
                sum(1 for k in exp_rout if k in st.routine)
                + sum(1 for k in exp_nat if k in st.national)
                + sum(1 for k in exp_who if k in st.who_ihr)
            )
            wrong = (
                sum(1 for k in st.routine if k not in exp_rout)
                + sum(1 for k in st.national if k not in exp_nat)
                + sum(1 for k in st.who_ihr if k not in exp_who)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(clusters), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Triagera varje kluster i strikt prioritetsordning:\n"
            "1. **WHO IHR-larm** (`akut_larm_who_ihr`): om `klassning == \"samhallsfarlig\"` ELLER (`klassning == \"allmanfarlig\"` och `internationell_koppling == true`).\n"
            "2. **Nationell utbrottssamordning** (`nationell_utbrottssamordning`): om `antal_regioner >= 3` ELLER (`klassning == \"allmanfarlig\"` och `antal_regioner >= 2` och `wgs_gemensam_kalla == true`).\n"
            "3. **Rutinövervakning** (`rutinovervakning`): för övriga lokala kluster.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2211", "isced_f": "0912", "agency": "Folkhälsomyndigheten",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return FolkhalsomyndighetenSmittskyddUtbrottTillsyn()
