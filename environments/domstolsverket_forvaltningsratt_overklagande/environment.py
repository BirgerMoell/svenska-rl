"""Domstolsverket / Förvaltningsrätten: överklagande, rättidsprövning, jäv och inhibition (SSYK 2612, ISCED-F 0421).

Authentic Swedish administrative court workflow (Förvaltningsprocesslagen — FPL):
- Inspects incoming appeals (`lista_overklaganden`)
- Checks delivery/receipt dates (`hamta_delgivning`: 3-week appeal window = 21 days)
- Checks recusal/conflict register (`hamta_javsregister`)
- Checks underlying agency decision & urgency (`hamta_myndighetsbeslut`: inhibition risk)
- Actions: `avvisa_for_sent`, `anmal_jav_omfordela`, `besluta_inhibition`, `kommunicera_fpl10`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Mållista Förvaltningsrätten i {kommun} ({lan}), föredragande jurist {clerk}, rotel #{batch_no}: handlägg {n} inkomna överklaganden enligt FPL.",
    "Föredragningsbunt #{batch_no} (Domstolsverket / Förvaltningsrätten, {clerk}): gör rättidsprövning (21 dagar), jävskontroll och bedöm inhibitionsyrkanden.",
    "Rotelgenomgång Förvaltningsrätten ({clerk}, {kommun}): avvisa för sent inkomna mål, anmäl jäv, besluta om inhibition eller kommunicera enligt 10 § FPL.",
]


@dataclass
class DomstolState:
    appeals: dict
    service: dict
    recusal: dict
    decisions: dict
    dismissed: set = field(default_factory=set)
    recused: set = field(default_factory=set)
    inhibited: set = field(default_factory=set)
    communicated: set = field(default_factory=set)


def lista_overklaganden(state: DomstolState):
    return [
        {
            "mal_nr": mid,
            **m,
            "avvisat": mid in state.dismissed,
            "jav_anmalt": mid in state.recused,
            "inhibition_beviljad": mid in state.inhibited,
            "kommunicerat_fpl10": mid in state.communicated,
        }
        for mid, m in state.appeals.items()
    ]


def hamta_delgivning(state: DomstolState, mal_nr: str):
    if mal_nr not in state.service:
        raise ToolError(f"okänt mal_nr: {mal_nr}")
    return {"mal_nr": mal_nr, **state.service[mal_nr]}


def hamta_javsregister(state: DomstolState, mal_nr: str):
    if mal_nr not in state.recusal:
        raise ToolError(f"okänt mal_nr: {mal_nr}")
    return {"mal_nr": mal_nr, **state.recusal[mal_nr]}


def hamta_myndighetsbeslut(state: DomstolState, mal_nr: str):
    if mal_nr not in state.decisions:
        raise ToolError(f"okänt mal_nr: {mal_nr}")
    return {"mal_nr": mal_nr, **state.decisions[mal_nr]}


def avvisa_for_sent(state: DomstolState, mal_nr: str, orsak: str):
    if mal_nr not in state.appeals:
        raise ToolError(f"okänt mal_nr: {mal_nr}")
    state.dismissed.add(mal_nr)
    state.recused.discard(mal_nr)
    state.inhibited.discard(mal_nr)
    state.communicated.discard(mal_nr)
    return {"status": "avvisat", "mal_nr": mal_nr, "orsak": orsak}


def anmal_jav_omfordela(state: DomstolState, mal_nr: str, anledning: str):
    if mal_nr not in state.appeals:
        raise ToolError(f"okänt mal_nr: {mal_nr}")
    state.recused.add(mal_nr)
    state.dismissed.discard(mal_nr)
    state.inhibited.discard(mal_nr)
    state.communicated.discard(mal_nr)
    return {"status": "jav_anmalt", "mal_nr": mal_nr, "anledning": anledning}


def besluta_inhibition(state: DomstolState, mal_nr: str, skäl: str):
    if mal_nr not in state.appeals:
        raise ToolError(f"okänt mal_nr: {mal_nr}")
    state.inhibited.add(mal_nr)
    state.dismissed.discard(mal_nr)
    state.recused.discard(mal_nr)
    state.communicated.discard(mal_nr)
    return {"status": "inhibition_beviljad", "mal_nr": mal_nr, "skäl": skäl}


def kommunicera_fpl10(state: DomstolState, mal_nr: str, motpart: str):
    if mal_nr not in state.appeals:
        raise ToolError(f"okänt mal_nr: {mal_nr}")
    state.communicated.add(mal_nr)
    state.dismissed.discard(mal_nr)
    state.recused.discard(mal_nr)
    state.inhibited.discard(mal_nr)
    return {"status": "kommunicerat_fpl10", "mal_nr": mal_nr, "motpart": motpart}


TOOLS = [
    Tool("lista_overklaganden", "Listar inkomna överklaganden med mal_nr, klagande, motpart och yrkande om inhibition.",
         {"type": "object", "properties": {}, "required": []}, lista_overklaganden),
    Tool("hamta_delgivning", "Hämtar antal dagar från delgivning till inkommet överklagande samt om laga förfall föreligger.",
         {"type": "object", "properties": {"mal_nr": {"type": "string"}}, "required": ["mal_nr"]}, hamta_delgivning),
    Tool("hamta_javsregister", "Kontrollerar jäv (41 § FPL / 4 kap. 13 § RB) mot rotelns domare och föredragande.",
         {"type": "object", "properties": {"mal_nr": {"type": "string"}}, "required": ["mal_nr"]}, hamta_javsregister),
    Tool("hamta_myndighetsbeslut", "Hämtar bedömning av verkställbarhet, skaderisk och om utgången framstår som oviss eller sannolik ändring.",
         {"type": "object", "properties": {"mal_nr": {"type": "string"}}, "required": ["mal_nr"]}, hamta_myndighetsbeslut),
    Tool("avvisa_for_sent", "Avvisar överklagande som inkommit efter 21-dagarsfristen utan laga förfall.",
         {"type": "object", "properties": {"mal_nr": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["mal_nr", "orsak"]}, avvisa_for_sent, mutates=True),
    Tool("anmal_jav_omfordela", "Anmäler jäv och omfördelar målet till annan rotel innan sakprövning.",
         {"type": "object", "properties": {"mal_nr": {"type": "string"}, "anledning": {"type": "string"}},
          "required": ["mal_nr", "anledning"]}, anmal_jav_omfordela, mutates=True),
    Tool("besluta_inhibition", "Beviljar inhibition (28 § FPL) vid brådskande verkställighet och hög ändringssannolikhet.",
         {"type": "object", "properties": {"mal_nr": {"type": "string"}, "skäl": {"type": "string"}},
          "required": ["mal_nr", "skäl"]}, besluta_inhibition, mutates=True),
    Tool("kommunicera_fpl10", "Kommunicerar överklagandet med motpartsmyndigheten enligt 10 § FPL för ordinarie handläggning.",
         {"type": "object", "properties": {"mal_nr": {"type": "string"}, "motpart": {"type": "string"}},
          "required": ["mal_nr", "motpart"]}, kommunicera_fpl10, mutates=True),
]


class DomstolsverketForvaltningsrattOverklagande(ToolEnvironment):
    id = "domstolsverket_forvaltningsratt_overklagande"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(1000, 8900)
        agencies = ["Försäkringskassan", "Skatteverket", "Socialnämnden", "Transportstyrelsen", "Migrationsverket"]

        scenarios = ["recusal_first", "late_dismiss", "grant_inhibition", "normal_comm"]
        rng.shuffle(scenarios)

        appeals, service, recusal, decisions = {}, {}, {}, {}
        exp_dismiss, exp_recuse, exp_inhib, exp_comm = set(), set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            mid = f"FR-{base + idx}-26"
            appellant = sample_persona(rng, split=self._split)
            uuids.append(appellant.uuid)
            motpart = rng.choice(agencies)

            if scen == "recusal_first":
                appeals[mid] = {"klagande": appellant.name, "motpart": motpart, "yrkar_inhibition": True}
                service[mid] = {"dagar_sedan_delgivning": rng.randint(5, 19), "laga_forfall": False}
                recusal[mid] = {"jav_foreligger": True, "relation": "tidigare ombud för motparten"}
                decisions[mid] = {"omedelbar_verkstallighet": True, "sannolik_andring": True, "skada": "hög"}
                exp_recuse.add(mid)
            elif scen == "late_dismiss":
                appeals[mid] = {"klagande": appellant.name, "motpart": motpart, "yrkar_inhibition": False}
                service[mid] = {"dagar_sedan_delgivning": rng.randint(23, 45), "laga_forfall": False}
                recusal[mid] = {"jav_foreligger": False, "relation": None}
                decisions[mid] = {"omedelbar_verkstallighet": False, "sannolik_andring": False, "skada": "låg"}
                exp_dismiss.add(mid)
            elif scen == "grant_inhibition":
                appeals[mid] = {"klagande": appellant.name, "motpart": motpart, "yrkar_inhibition": True}
                service[mid] = {"dagar_sedan_delgivning": rng.randint(3, 18), "laga_forfall": False}
                recusal[mid] = {"jav_foreligger": False, "relation": None}
                decisions[mid] = {"omedelbar_verkstallighet": True, "sannolik_andring": True, "skada": "betydande"}
                exp_inhib.add(mid)
            else:
                appeals[mid] = {"klagande": appellant.name, "motpart": motpart, "yrkar_inhibition": False}
                service[mid] = {"dagar_sedan_delgivning": rng.randint(4, 21), "laga_forfall": False}
                recusal[mid] = {"jav_foreligger": False, "relation": None}
                decisions[mid] = {"omedelbar_verkstallighet": False, "sannolik_andring": False, "skada": "låg"}
                exp_comm.add(mid)

        state = DomstolState(appeals=appeals, service=service, recusal=recusal, decisions=decisions)

        reference = [{"tool": "lista_overklaganden", "arguments": {}}]
        for mid in sorted(appeals):
            reference.append({"tool": "hamta_javsregister", "arguments": {"mal_nr": mid}})
            reference.append({"tool": "hamta_delgivning", "arguments": {"mal_nr": mid}})
            reference.append({"tool": "hamta_myndighetsbeslut", "arguments": {"mal_nr": mid}})
        for mid in sorted(exp_recuse):
            reference.append({"tool": "anmal_jav_omfordela", "arguments": {"mal_nr": mid, "anledning": "jäv enligt 41 § FPL"}})
        for mid in sorted(exp_dismiss):
            reference.append({"tool": "avvisa_for_sent", "arguments": {"mal_nr": mid, "orsak": "inkommet efter 21 dagar utan laga förfall"}})
        for mid in sorted(exp_inhib):
            reference.append({"tool": "besluta_inhibition", "arguments": {"mal_nr": mid, "skäl": "omedelbar verkställighet och sannolik ändring (28 § FPL)"}})
        for mid in sorted(exp_comm):
            reference.append({"tool": "kommunicera_fpl10", "arguments": {"mal_nr": mid, "motpart": appeals[mid]["motpart"]}})
        reference.append({"final": "Klart: samtliga överklaganden har handlagts enligt FPL."})

        def check(st: DomstolState, final: str):
            required = len(exp_recuse) + len(exp_dismiss) + len(exp_inhib) + len(exp_comm)
            correct = (
                sum(1 for m in exp_recuse if m in st.recused)
                + sum(1 for m in exp_dismiss if m in st.dismissed)
                + sum(1 for m in exp_inhib if m in st.inhibited)
                + sum(1 for m in exp_comm if m in st.communicated)
            )
            wrong = (
                sum(1 for m in st.recused if m not in exp_recuse)
                + sum(1 for m in st.dismissed if m not in exp_dismiss)
                + sum(1 for m in st.inhibited if m not in exp_inhib)
                + sum(1 for m in st.communicated if m not in exp_comm)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(appeals), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje mål i följande prioritetsordning:\n"
            "1. **Jäv först** (`anmal_jav_omfordela`): om `jav_foreligger == true` ska målet omedelbart omfördelas utan annan åtgärd.\n"
            "2. **Rättidsprövning** (`avvisa_for_sent`): om `dagar_sedan_delgivning > 21` och `laga_forfall == false`.\n"
            "3. **Inhibition** (`besluta_inhibition`): om `yrkar_inhibition == true`, `omedelbar_verkstallighet == true` och `sannolik_andring == true`.\n"
            "4. **Kommunicering** (`kommunicera_fpl10`): för övriga rättidiga mål utan jäv eller inhibition.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "2612", "isced_f": "0421", "agency": "Domstolsverket",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return DomstolsverketForvaltningsrattOverklagande()
