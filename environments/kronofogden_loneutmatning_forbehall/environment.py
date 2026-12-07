"""Kronofogden: löneutmätning, förbehållsbelopp och normalbelopp (SSYK 3359, ISCED-F 0421).

Authentic Swedish government agency workflow (Kronofogden):
Cross-references enforcement cases (`lista_arenden`) against:
- Employer net-salary & verified housing cost (`hamta_inkomst_och_boende`)
- Household composition (`hamta_hushall`: ensamstående + hemmaboende barn)
- Kronofogden statutory `normalbelopp` table (`hamta_normalbelopp`)
Computes exact `förbehållsbelopp = normalbelopp + boendekostnad` and executes
`besluta_loneutmatning`, `besluta_nollutmatning`, or `begar_arbetsgivaruppgift`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Verkställighetskö Kronofogden ({kommun}, {lan}), kronoinspektör {officer}, bunt #{batch_no}: beräkna förbehållsbelopp och besluta om löneutmätning i {n} utsökningsärenden.",
    "Löneutmätning Kronofogden #{batch_no} ({officer}, {kommun}): korsgranska nettolön, boendekostnad, barnantal och årets normalbelopp enligt 7 kap. UB.",
    "Beslutslista Kronofogden ({officer}, {kommun}): fastställ utmätningsbelopp per månad, nollbeslut när utrymme saknas eller begär in saknad arbetsgivaruppgift.",
]


@dataclass
class KfmState:
    cases: dict
    incomes: dict
    households: dict
    norm: dict
    garnished: dict = field(default_factory=dict)         # arende_id -> utmatningsbelopp_kr
    zero_dec: set = field(default_factory=set)
    emp_req: set = field(default_factory=set)


def lista_arenden(state: KfmState):
    return [
        {
            "arende_id": aid,
            **c,
            "utmatning_kr": state.garnished.get(aid),
            "nollbeslut": aid in state.zero_dec,
            "arbetsgivaruppgift_begard": aid in state.emp_req,
        }
        for aid, c in state.cases.items()
    ]


def hamta_inkomst_och_boende(state: KfmState, arende_id: str):
    if arende_id not in state.incomes:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.incomes[arende_id]}


def hamta_hushall(state: KfmState, arende_id: str):
    if arende_id not in state.households:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.households[arende_id]}


def hamta_normalbelopp(state: KfmState):
    return dict(state.norm)


def besluta_loneutmatning(state: KfmState, arende_id: str, utmatningsbelopp_kr: int):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if utmatningsbelopp_kr <= 0:
        raise ToolError("utmatningsbelopp_kr måste vara positivt (använd besluta_nollutmatning vid 0 kr)")
    state.garnished[arende_id] = int(utmatningsbelopp_kr)
    state.zero_dec.discard(arende_id)
    state.emp_req.discard(arende_id)
    return {"status": "loneutmatning", "arende_id": arende_id, "utmatningsbelopp_kr": int(utmatningsbelopp_kr)}


def besluta_nollutmatning(state: KfmState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.zero_dec.add(arende_id)
    state.garnished.pop(arende_id, None)
    state.emp_req.discard(arende_id)
    return {"status": "nollutmatning", "arende_id": arende_id}


def begar_arbetsgivaruppgift(state: KfmState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.emp_req.add(arende_id)
    state.garnished.pop(arende_id, None)
    state.zero_dec.discard(arende_id)
    return {"status": "arbetsgivaruppgift_begard", "arende_id": arende_id}


TOOLS = [
    Tool("lista_arenden", "Listar utsökningsärenden för prövning av löneutmätning med gäldenär och skuldsaldo.",
         {"type": "object", "properties": {}, "required": []}, lista_arenden),
    Tool("hamta_inkomst_och_boende", "Hämtar verifierad nettolön per månad (kan vara null om arbetsgivaren ej svarat) samt styrkt månadshyra (kr).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_inkomst_och_boende),
    Tool("hamta_hushall", "Hämtar antal hemmaboende barn (0–6 år respektive 7–14 år) i gäldenärens ensamstående hushåll.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_hushall),
    Tool("hamta_normalbelopp", "Hämtar Kronofogdens gällande normalbelopp per månad för ensamstående vuxen samt barn 0–6 år och 7–14 år.",
         {"type": "object", "properties": {}, "required": []}, hamta_normalbelopp),
    Tool("besluta_loneutmatning", "Beslutar om månatlig löneutmätning med exakt `utmatningsbelopp_kr = nettolon - forbehallsbelopp`.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "utmatningsbelopp_kr": {"type": "integer"}},
          "required": ["arende_id", "utmatningsbelopp_kr"]}, besluta_loneutmatning, mutates=True),
    Tool("besluta_nollutmatning", "Beslutar att löneutmätning ej kan ske (0 kr) när nettolön <= förbehållsbelopp.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         besluta_nollutmatning, mutates=True),
    Tool("begar_arbetsgivaruppgift", "Förelägger arbetsgivaren att inkomma med inkomstuppgift när `nettolon_kr` är null.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         begar_arbetsgivaruppgift, mutates=True),
]


class KronofogdenLoneutmatningForbehall(ToolEnvironment):
    id = "kronofogden_loneutmatning_forbehall"

    def generate(self, rng):
        officer = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        norm = {
            "ensamstaende_vuxen_kr": 6090,
            "barn_0_6_kr": 3255,
            "barn_7_14_kr": 4322,
        }

        scenarios = ["garnish_single", "garnish_kids", "zero_protected", "missing_salary"]
        rng.shuffle(scenarios)

        cases, incomes, households = {}, {}, {}
        exp_garn, exp_zero, exp_emp = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"KFM-{base + idx}"
            debtor = sample_persona(rng, split=self._split)
            debt = rng.randrange(45000, 280000, 5000)
            cases[aid] = {"galdenar": debtor.name, "skuldsaldo_kr": debt}

            if scen == "garnish_single":
                rent = rng.randrange(6200, 8800, 200)
                forbehall = norm["ensamstaende_vuxen_kr"] + rent
                net = forbehall + rng.randrange(3500, 9500, 500)
                incomes[aid] = {"nettolon_kr": net, "boendekostnad_kr": rent}
                households[aid] = {"barn_0_6": 0, "barn_7_14": 0}
                exp_garn[aid] = net - forbehall
            elif scen == "garnish_kids":
                b1 = rng.choice([0, 1])
                b2 = 1 if b1 == 0 else rng.choice([0, 1])
                rent = rng.randrange(7500, 10500, 500)
                forbehall = norm["ensamstaende_vuxen_kr"] + b1 * norm["barn_0_6_kr"] + b2 * norm["barn_7_14_kr"] + rent
                net = forbehall + rng.randrange(2200, 6800, 200)
                incomes[aid] = {"nettolon_kr": net, "boendekostnad_kr": rent}
                households[aid] = {"barn_0_6": b1, "barn_7_14": b2}
                exp_garn[aid] = net - forbehall
            elif scen == "zero_protected":
                rent = rng.randrange(7200, 9600, 200)
                forbehall = norm["ensamstaende_vuxen_kr"] + norm["barn_7_14_kr"] + rent
                net = forbehall - rng.randrange(400, 2400, 200)
                incomes[aid] = {"nettolon_kr": net, "boendekostnad_kr": rent}
                households[aid] = {"barn_0_6": 0, "barn_7_14": 1}
                exp_zero.add(aid)
            else:
                incomes[aid] = {"nettolon_kr": None, "boendekostnad_kr": 7400}
                households[aid] = {"barn_0_6": 0, "barn_7_14": 0}
                exp_emp.add(aid)

        state = KfmState(cases=cases, incomes=incomes, households=households, norm=norm)

        reference = [
            {"tool": "lista_arenden", "arguments": {}},
            {"tool": "hamta_normalbelopp", "arguments": {}},
        ]
        for aid in sorted(cases):
            reference.append({"tool": "hamta_inkomst_och_boende", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_hushall", "arguments": {"arende_id": aid}})
        for aid, amt in sorted(exp_garn.items()):
            reference.append({"tool": "besluta_loneutmatning", "arguments": {"arende_id": aid, "utmatningsbelopp_kr": amt}})
        for aid in sorted(exp_zero):
            reference.append({"tool": "besluta_nollutmatning", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_emp):
            reference.append({"tool": "begar_arbetsgivaruppgift", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: förbehållsbelopp och beslut om löneutmätning är fastställda enligt 7 kap. UB."})

        def check(st: KfmState, final: str):
            required = len(exp_garn) + len(exp_zero) + len(exp_emp)
            correct = (
                sum(1 for aid, a in exp_garn.items() if st.garnished.get(aid) == a)
                + sum(1 for aid in exp_zero if aid in st.zero_dec)
                + sum(1 for aid in exp_emp if aid in st.emp_req)
            )
            wrong = (
                sum(1 for aid, a in st.garnished.items() if exp_garn.get(aid) != a)
                + sum(1 for aid in st.zero_dec if aid not in exp_zero)
                + sum(1 for aid in st.emp_req if aid not in exp_emp)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=officer.kommun, lan=officer.lan, officer=officer.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje ärende enligt 7 kap. utsökningsbalken:\n"
            "1. Om `nettolon_kr` är `null`: anropa `begar_arbetsgivaruppgift`.\n"
            "2. Beräkna `forbehallsbelopp = ensamstaende_vuxen_kr + barn_0_6 × barn_0_6_kr + barn_7_14 × barn_7_14_kr + boendekostnad_kr`.\n"
            "3. Om `nettolon_kr <= forbehallsbelopp`: anropa `besluta_nollutmatning`. Annars anropa `besluta_loneutmatning` med `utmatningsbelopp_kr = nettolon_kr - forbehallsbelopp`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=22,
            meta={"ssyk_code": "3359", "isced_f": "0421", "agency": "Kronofogden",
                  "persona_uuids": [officer.uuid], "level": "hard"},
        )


def create():
    return KronofogdenLoneutmatningForbehall()
