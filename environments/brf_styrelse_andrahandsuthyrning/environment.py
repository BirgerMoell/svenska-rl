"""BRF-förvaltning: andrahandsuthyrning och ombyggnad enligt bostadsrättslagen (SSYK 3334, ISCED-F 0416).

Authentic Swedish real-estate / property-management office workflow (BRL):
Cross-references tenant-owner board applications (`lista_ansokningar`) against:
- Member ledger (`hamta_medlemsstatus`: overdue monthly fees, prior subletting years)
- Supporting certificates (`hamta_bilagor`: work/study certificate, structural engineer drawing for load-bearing wall)
- Association bylaws (`hamta_stadgar`: max annual subletting fee, max consecutive years)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Styrelseunderlag Brf Ekbacken i {kommun} ({lan}), fastighetsförvaltare {mgr}, möte #{batch_no}: bered {n} ansökningar om andrahandsuthyrning och lägenhetsombyggnad enligt 7 kap. BRL.",
    "Förvaltningsärenden #{batch_no} ({mgr}, {kommun}): pröva beaktansvärda skäl, obetalda årsavgifter och krav på konstruktionsritning vid bärande vägg.",
    "BRF-ärendelista {kommun} ({mgr}): avgör bifall, avslag eller begäran om konstruktionsritning inför kvällens styrelsemöte.",
]


@dataclass
class BrfState:
    apps: dict
    members: dict
    docs: dict
    bylaws: dict
    approved: set = field(default_factory=set)
    denied: set = field(default_factory=set)
    drawing_req: set = field(default_factory=set)


def lista_ansokningar(state: BrfState):
    return [
        {
            "arende_id": aid,
            **a,
            "beviljad": aid in state.approved,
            "avslag": aid in state.denied,
            "ritning_begard": aid in state.drawing_req,
        }
        for aid, a in state.apps.items()
    ]


def hamta_medlemsstatus(state: BrfState, lgh_nr: str):
    if lgh_nr not in state.members:
        raise ToolError(f"okänt lgh_nr: {lgh_nr}")
    return {"lgh_nr": lgh_nr, **state.members[lgh_nr]}


def hamta_bilagor(state: BrfState, arende_id: str):
    if arende_id not in state.docs:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.docs[arende_id]}


def hamta_stadgar(state: BrfState):
    return dict(state.bylaws)


def bevilja_ansokan(state: BrfState, arende_id: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.approved.add(arende_id)
    state.denied.discard(arende_id)
    state.drawing_req.discard(arende_id)
    return {"status": "beviljad", "arende_id": arende_id}


def avsla_ansokan(state: BrfState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.approved.discard(arende_id)
    state.drawing_req.discard(arende_id)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


def begar_konstruktionsritning(state: BrfState, arende_id: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.drawing_req.add(arende_id)
    state.approved.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "konstruktionsritning_begard", "arende_id": arende_id}


TOOLS = [
    Tool("lista_ansokningar", "Listar styrelseärenden med lgh_nr, medlem och ärendetyp ('andrahandsuthyrning'/'ombyggnad').",
         {"type": "object", "properties": {}, "required": []}, lista_ansokningar),
    Tool("hamta_medlemsstatus", "Hämtar obetalda månadsavgifter (kr) och antal tidigare år lägenheten varit uthyrd i andra hand.",
         {"type": "object", "properties": {"lgh_nr": {"type": "string"}}, "required": ["lgh_nr"]}, hamta_medlemsstatus),
    Tool("hamta_bilagor", "Hämtar intyg om skäl (t.ex. studier/arbete annan ort, provboende sambo, eller kommersiell Airbnb) samt för ombyggnad: om väggen är bärande och om konstruktionsritning bifogats.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_bilagor),
    Tool("hamta_stadgar", "Hämtar föreningens regler: max tillåtna år för andrahandsuthyrning och vilka skäl som är beaktansvärda.",
         {"type": "object", "properties": {}, "required": []}, hamta_stadgar),
    Tool("bevilja_ansokan", "Beviljar andrahandsuthyrning eller ombyggnad när samtliga BRL- och stadgekrav är uppfyllda.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         bevilja_ansokan, mutates=True),
    Tool("avsla_ansokan", "Avslår andrahandsuthyrning vid ogiltigt skäl (t.ex. korttidsuthyrning/Airbnb), överskriden maxtid eller obetalda avgifter.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_ansokan, mutates=True),
    Tool("begar_konstruktionsritning", "Begär in godkänd konstruktionsritning för ombyggnad som berör bärande vägg.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         begar_konstruktionsritning, mutates=True),
]


class BrfStyrelseAndrahandsuthyrning(ToolEnvironment):
    id = "brf_styrelse_andrahandsuthyrning"

    def generate(self, rng):
        mgr = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        bylaws = {
            "max_ar_andrahandsuthyrning": 2,
            "giltiga_skal": ["arbete_annan_ort", "studier_annan_ort", "provboende_sambo", "sjukdom"],
        }

        scenarios = ["sublet_ok", "sublet_airbnb", "sublet_over_max", "reno_loadbearing_nodraw", "reno_nonload_ok"]
        rng.shuffle(scenarios)

        apps, members, docs = {}, {}, {}
        exp_ok, exp_deny, exp_draw = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"BRF-{base + idx}"
            lgh = f"LGH-{1100 + idx}"
            mem = sample_persona(rng, split=self._split)

            if scen == "sublet_ok":
                apps[aid] = {"lgh_nr": lgh, "medlem": mem.name, "typ": "andrahandsuthyrning"}
                members[lgh] = {"obetalda_avgifter_kr": 0, "tidigare_uthyrningsar": rng.choice([0, 1])}
                docs[aid] = {"skal": rng.choice(["arbete_annan_ort", "studier_annan_ort", "provboende_sambo"]), "barande_vagg": False, "konstruktionsritning_bifogad": False}
                exp_ok.add(aid)
            elif scen == "sublet_airbnb":
                apps[aid] = {"lgh_nr": lgh, "medlem": mem.name, "typ": "andrahandsuthyrning"}
                members[lgh] = {"obetalda_avgifter_kr": 0, "tidigare_uthyrningsar": 0}
                docs[aid] = {"skal": "korttidsuthyrning_airbnb", "barande_vagg": False, "konstruktionsritning_bifogad": False}
                exp_deny.add(aid)
            elif scen == "sublet_over_max":
                apps[aid] = {"lgh_nr": lgh, "medlem": mem.name, "typ": "andrahandsuthyrning"}
                members[lgh] = {"obetalda_avgifter_kr": 0, "tidigare_uthyrningsar": rng.choice([2, 3])}
                docs[aid] = {"skal": "arbete_annan_ort", "barande_vagg": False, "konstruktionsritning_bifogad": False}
                exp_deny.add(aid)
            elif scen == "reno_loadbearing_nodraw":
                apps[aid] = {"lgh_nr": lgh, "medlem": mem.name, "typ": "ombyggnad"}
                members[lgh] = {"obetalda_avgifter_kr": 0, "tidigare_uthyrningsar": 0}
                docs[aid] = {"skal": None, "barande_vagg": True, "konstruktionsritning_bifogad": False}
                exp_draw.add(aid)
            else:
                apps[aid] = {"lgh_nr": lgh, "medlem": mem.name, "typ": "ombyggnad"}
                members[lgh] = {"obetalda_avgifter_kr": 0, "tidigare_uthyrningsar": 0}
                docs[aid] = {"skal": None, "barande_vagg": False, "konstruktionsritning_bifogad": False}
                exp_ok.add(aid)

        state = BrfState(apps=apps, members=members, docs=docs, bylaws=bylaws)

        reference = [
            {"tool": "lista_ansokningar", "arguments": {}},
            {"tool": "hamta_stadgar", "arguments": {}},
        ]
        for aid in sorted(apps):
            reference.append({"tool": "hamta_medlemsstatus", "arguments": {"lgh_nr": apps[aid]["lgh_nr"]}})
            reference.append({"tool": "hamta_bilagor", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "bevilja_ansokan", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_ansokan", "arguments": {"arende_id": aid, "orsak": "ej giltigt skäl eller maxtid överskriden"}})
        for aid in sorted(exp_draw):
            reference.append({"tool": "begar_konstruktionsritning", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: alla BRF-ärenden om andrahandsuthyrning och ombyggnad har beretts."})

        def check(st: BrfState, final: str):
            required = len(exp_ok) + len(exp_deny) + len(exp_draw)
            correct = (
                sum(1 for aid in exp_ok if aid in st.approved)
                + sum(1 for aid in exp_deny if aid in st.denied)
                + sum(1 for aid in exp_draw if aid in st.drawing_req)
            )
            wrong = (
                sum(1 for aid in st.approved if aid not in exp_ok)
                + sum(1 for aid in st.denied if aid not in exp_deny)
                + sum(1 for aid in st.drawing_req if aid not in exp_draw)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=mgr.kommun, lan=mgr.lan, mgr=mgr.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Bered varje ärende enligt 7 kap. bostadsrättslagen och föreningens stadgar:\n"
            "- **Andrahandsuthyrning**: anropa `avsla_ansokan` om `obetalda_avgifter_kr > 0` ELLER `tidigare_uthyrningsar >= max_ar_andrahandsuthyrning` ELLER `skal` inte ingår i `giltiga_skal`; annars `bevilja_ansokan`.\n"
            "- **Ombyggnad**: anropa `begar_konstruktionsritning` om `barande_vagg == true` och `konstruktionsritning_bifogad == false`; annars `bevilja_ansokan`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "3334", "isced_f": "0416", "persona_uuids": [mgr.uuid], "level": "hard"},
        )


def create():
    return BrfStyrelseAndrahandsuthyrning()
