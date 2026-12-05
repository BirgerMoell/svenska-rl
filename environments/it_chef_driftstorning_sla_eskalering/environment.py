"""IT-driftstörningar: jourtilldelning, driftmeddelande och IMY-anmälan (SSYK 1312, ISCED-F 0719).

Grounded in `task_catalogue` blueprint `1312-06` (IT-chefer, nivå 2: "Följa upp
driftstatus och systemtillgänglighet, leda incidenthantering och besluta om
personuppgiftsanmälan till IMY") + `naiss-se/swedish-personas-v3`.

Deep 8-tool IT incident-management workflow requiring cross-referencing 4 sources:
- Open incidents (`lista_incidenter`)
- Service business impact (`hamta_tjanstestatus`)
- Security & GDPR breach log (`hamta_sakerhetslogg`)
- On-call engineer roster (`lista_jourhavande`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Incidentöversikt #{batch_no} hos IT-chef {mgr} i {kommun} ({lan}): {n} aktiva incidenter kräver jourtilldelning, statussidemeddelande eller IMY-anmälan.",
    "Krismöte IT-drift #{batch_no} ({mgr}, {kommun}): korsgranska tjänstepåverkan, säkerhetsloggar (personuppgiftsläcka) och lediga jouringenjörer.",
    "Morgonrapport IT-avdelningen i {kommun} ({mgr}): prioritera pågående incidenter, anmäl GDPR-incidenter till IMY inom 72 h och nedgradera lågpåverkande ärenden.",
]


@dataclass
class ItOpsState:
    incidents: dict
    services: dict
    seclogs: dict
    oncall: dict
    assigned: dict = field(default_factory=dict)          # incident_id -> ingenjor_id
    imy_reported: set = field(default_factory=set)        # {incident_id}
    status_pub: set = field(default_factory=set)          # {incident_id}
    downgraded: set = field(default_factory=set)          # {incident_id}


def lista_incidenter(state: ItOpsState):
    return [
        {
            "incident_id": iid,
            **inc,
            "tilldelad_jour": state.assigned.get(iid),
            "imy_anmald": iid in state.imy_reported,
            "driftmeddelande_publicerat": iid in state.status_pub,
            "nedgraderad": iid in state.downgraded,
        }
        for iid, inc in state.incidents.items()
    ]


def hamta_tjanstestatus(state: ItOpsState, tjanst_id: str):
    if tjanst_id not in state.services:
        raise ToolError(f"okänd tjanst_id: {tjanst_id}")
    return {"tjanst_id": tjanst_id, **state.services[tjanst_id]}


def hamta_sakerhetslogg(state: ItOpsState, incident_id: str):
    if incident_id not in state.seclogs:
        raise ToolError(f"okänd incident_id: {incident_id}")
    return {"incident_id": incident_id, **state.seclogs[incident_id]}


def lista_jourhavande(state: ItOpsState):
    busy = set(state.assigned.values())
    return [
        {"ingenjor_id": eid, **e, "ledig_nu": (not e["upptagen"]) and (eid not in busy)}
        for eid, e in state.oncall.items()
    ]


def tilldela_jour(state: ItOpsState, incident_id: str, ingenjor_id: str):
    if incident_id not in state.incidents:
        raise ToolError(f"okänd incident_id: {incident_id}")
    if ingenjor_id not in state.oncall:
        raise ToolError(f"okänd ingenjor_id: {ingenjor_id}")
    eng = state.oncall[ingenjor_id]
    if eng["upptagen"]:
        raise ToolError(f"ingenjör {ingenjor_id} är redan upptagen")
    state.assigned[incident_id] = ingenjor_id
    state.downgraded.discard(incident_id)
    return {"status": "tilldelad", "incident_id": incident_id, "ingenjor_id": ingenjor_id}


def anmal_imy_personuppgiftsincident(state: ItOpsState, incident_id: str):
    if incident_id not in state.incidents:
        raise ToolError(f"okänd incident_id: {incident_id}")
    state.imy_reported.add(incident_id)
    return {"status": "imy_anmald", "incident_id": incident_id}


def publicera_driftmeddelande(state: ItOpsState, incident_id: str):
    if incident_id not in state.incidents:
        raise ToolError(f"okänd incident_id: {incident_id}")
    state.status_pub.add(incident_id)
    return {"status": "publicerat", "incident_id": incident_id}


def nedgradera_och_schemalagg(state: ItOpsState, incident_id: str):
    if incident_id not in state.incidents:
        raise ToolError(f"okänd incident_id: {incident_id}")
    state.downgraded.add(incident_id)
    state.assigned.pop(incident_id, None)
    return {"status": "nedgraderad", "incident_id": incident_id}


TOOLS = [
    Tool("lista_incidenter", "Listar öppna IT-incidenter med tjanst_id och nödvändig specialistkompetens ('databas'/'natverk'/'sakerhet').",
         {"type": "object", "properties": {}, "required": []}, lista_incidenter),
    Tool("hamta_tjanstestatus", "Hämtar tjänstens påverkan: extern_tjanst (true/false) och antal påverkade användare.",
         {"type": "object", "properties": {"tjanst_id": {"type": "string"}}, "required": ["tjanst_id"]}, hamta_tjanstestatus),
    Tool("hamta_sakerhetslogg", "Hämtar säkerhetsbedömning: om obehörig åtkomst/exfiltrering av personuppgifter skett.",
         {"type": "object", "properties": {"incident_id": {"type": "string"}}, "required": ["incident_id"]}, hamta_sakerhetslogg),
    Tool("lista_jourhavande", "Listar jourhavande ingenjörer med kompetens och om de är lediga nu.",
         {"type": "object", "properties": {}, "required": []}, lista_jourhavande),
    Tool("tilldela_jour", "Tilldelar en ledig jouringenjör med rätt kompetens till en kritisk incident.",
         {"type": "object", "properties": {"incident_id": {"type": "string"}, "ingenjor_id": {"type": "string"}},
          "required": ["incident_id", "ingenjor_id"]}, tilldela_jour, mutates=True),
    Tool("anmal_imy_personuppgiftsincident", "Registrerar 72-timmars personuppgiftsanmälan till IMY vid exfiltrering/obehörig åtkomst till personuppgifter.",
         {"type": "object", "properties": {"incident_id": {"type": "string"}}, "required": ["incident_id"]},
         anmal_imy_personuppgiftsincident, mutates=True),
    Tool("publicera_driftmeddelande", "Publicerar externt driftmeddelande när en extern tjänst har > 100 påverkade användare.",
         {"type": "object", "properties": {"incident_id": {"type": "string"}}, "required": ["incident_id"]},
         publicera_driftmeddelande, mutates=True),
    Tool("nedgradera_och_schemalagg", "Nedgraderar till kontorstid utan jourutryckning när < 10 användare påverkas och ingen personuppgiftsincident skett.",
         {"type": "object", "properties": {"incident_id": {"type": "string"}}, "required": ["incident_id"]},
         nedgradera_och_schemalagg, mutates=True),
]


class ItChefDriftstorningSlaEskalering(ToolEnvironment):
    id = "it_chef_driftstorning_sla_eskalering"

    def generate(self, rng):
        mgr = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        e_sec = f"ING-{base}1"
        e_db = f"ING-{base}2"
        e_db_busy = f"ING-{base}3"
        e_net = f"ING-{base}4"

        oncall = {
            e_sec: {"namn": sample_persona(rng, split=self._split).name, "kompetens": "sakerhet", "upptagen": False},
            e_db: {"namn": sample_persona(rng, split=self._split).name, "kompetens": "databas", "upptagen": False},
            e_db_busy: {"namn": sample_persona(rng, split=self._split).name, "kompetens": "databas", "upptagen": True},
            e_net: {"namn": sample_persona(rng, split=self._split).name, "kompetens": "natverk", "upptagen": False},
        }

        scenarios = ["gdpr_breach", "ext_outage", "internal_db", "low_downgrade"]
        rng.shuffle(scenarios)

        incidents, services, seclogs = {}, {}, {}
        exp_ass, exp_imy, exp_pub, exp_down = {}, set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            iid = f"INC-{base + idx}"
            tid = f"TJN-{base + idx}"
            if scen == "gdpr_breach":
                incidents[iid] = {"tjanst_id": tid, "rubrik": "Obehörig export från kundportal", "kompetens": "sakerhet"}
                services[tid] = {"extern_tjanst": True, "paverkade_anvandare": rng.randint(250, 900)}
                seclogs[iid] = {"personuppgifter_exfiltrerade": True}
                exp_ass[iid] = e_sec
                exp_imy.add(iid)
                exp_pub.add(iid)
            elif scen == "ext_outage":
                incidents[iid] = {"tjanst_id": tid, "rubrik": "Avbrott i publik e-tjänst", "kompetens": "natverk"}
                services[tid] = {"extern_tjanst": True, "paverkade_anvandare": rng.randint(300, 1500)}
                seclogs[iid] = {"personuppgifter_exfiltrerade": False}
                exp_ass[iid] = e_net
                exp_pub.add(iid)
            elif scen == "internal_db":
                incidents[iid] = {"tjanst_id": tid, "rubrik": "Låst databas i internt ekonomisystem", "kompetens": "databas"}
                services[tid] = {"extern_tjanst": False, "paverkade_anvandare": rng.randint(45, 180)}
                seclogs[iid] = {"personuppgifter_exfiltrerade": False}
                exp_ass[iid] = e_db
            else:
                incidents[iid] = {"tjanst_id": tid, "rubrik": "Långsam rapportgenerering för testkonto", "kompetens": "databas"}
                services[tid] = {"extern_tjanst": False, "paverkade_anvandare": rng.randint(2, 7)}
                seclogs[iid] = {"personuppgifter_exfiltrerade": False}
                exp_down.add(iid)

        state = ItOpsState(incidents=incidents, services=services, seclogs=seclogs, oncall=oncall)

        reference = [
            {"tool": "lista_incidenter", "arguments": {}},
            {"tool": "lista_jourhavande", "arguments": {}},
        ]
        for iid in sorted(incidents):
            reference.append({"tool": "hamta_tjanstestatus", "arguments": {"tjanst_id": incidents[iid]["tjanst_id"]}})
            reference.append({"tool": "hamta_sakerhetslogg", "arguments": {"incident_id": iid}})
        for iid, eid in sorted(exp_ass.items()):
            reference.append({"tool": "tilldela_jour", "arguments": {"incident_id": iid, "ingenjor_id": eid}})
        for iid in sorted(exp_imy):
            reference.append({"tool": "anmal_imy_personuppgiftsincident", "arguments": {"incident_id": iid}})
        for iid in sorted(exp_pub):
            reference.append({"tool": "publicera_driftmeddelande", "arguments": {"incident_id": iid}})
        for iid in sorted(exp_down):
            reference.append({"tool": "nedgradera_och_schemalagg", "arguments": {"incident_id": iid}})
        reference.append({"final": "Klart: alla IT-incidenter har tilldelats jour, anmälts till IMY eller nedgraderats."})

        def check(st: ItOpsState, final: str):
            required = len(exp_ass) + len(exp_imy) + len(exp_pub) + len(exp_down)
            correct = (
                sum(1 for iid, e in exp_ass.items() if st.assigned.get(iid) == e)
                + sum(1 for iid in exp_imy if iid in st.imy_reported)
                + sum(1 for iid in exp_pub if iid in st.status_pub)
                + sum(1 for iid in exp_down if iid in st.downgraded)
            )
            wrong = (
                sum(1 for iid, e in st.assigned.items() if exp_ass.get(iid) != e)
                + sum(1 for iid in st.imy_reported if iid not in exp_imy)
                + sum(1 for iid in st.status_pub if iid not in exp_pub)
                + sum(1 for iid in st.downgraded if iid not in exp_down)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(mgr=mgr.name, kommun=mgr.kommun, lan=mgr.lan, n=len(incidents), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Hantera varje incident enligt IT-driftens incidentrutin:\n"
            "1. **Nedgradera** (`nedgradera_och_schemalagg`): om `paverkade_anvandare < 10` OCH `personuppgifter_exfiltrerade == false`.\n"
            "2. **Kritiska incidenter** (övriga): tilldela en ledig jouringenjör med matchande `kompetens` via `tilldela_jour`.\n"
            "3. **IMY-anmälan** (`anmal_imy_personuppgiftsincident`): obligatoriskt för varje incident där `personuppgifter_exfiltrerade == true`.\n"
            "4. **Externt driftmeddelande** (`publicera_driftmeddelande`): obligatoriskt för varje incident där `extern_tjanst == true` OCH `paverkade_anvandare > 100`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "1312", "isced_f": "0719", "task_catalogue_id": "1312-06",
                  "persona_uuids": [mgr.uuid], "level": "hard"},
        )


def create():
    return ItChefDriftstorningSlaEskalering()
