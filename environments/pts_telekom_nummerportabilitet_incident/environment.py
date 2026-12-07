"""Post- och telestyrelsen (PTS): driftsäkerhetsincidenter (LEK) och nummerportabilitet (SSYK 2511, ISCED-F 0612).

Authentic Swedish Post and Telecom Authority (PTS) supervision workflow under LEK:
- Lists operator incident & porting reports (`lista_pts_arenden`)
- Fetches outage telemetry (`hamta_driftdata`: affected users, duration in hours, emergency 112 impact, report delay)
- Fetches operator compliance history (`hamta_operator_status`)
- Actions: `avsluta_ej_rapporteringspliktig`, `godkann_incidentrapport`, `tillsynsforelaggande_lek`, `sanktionsavgift_112_eller_forsening`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Tillsynskö PTS ({kommun}, {lan}), handläggare {clerk}, bunt #{batch_no}: handlägg {n} driftsäkerhetsincidenter enligt Lag om elektronisk kommunikation (LEK).",
    "Driftsäkerhetsgranskning #{batch_no} (Post- och telestyrelsen, {clerk}): kontrollera PTS tröskelvärden, 112-påverkan och rapporteringsfrist.",
    "Incidentlista PTS ({clerk}, {kommun}): bedöm rapporteringsplikt, godkänn fullständiga rapporter eller inled tillsyn/sanktionsprövning enligt LEK.",
]


@dataclass
class PtsState:
    cases: dict
    telemetry: dict
    operator: dict
    closed_minor: set = field(default_factory=set)
    approved: set = field(default_factory=set)
    order_lek: set = field(default_factory=set)
    sanction: set = field(default_factory=set)


def lista_pts_arenden(state: PtsState):
    return [
        {
            "inc_id": iid,
            **c,
            "avslutad_ej_pliktig": iid in state.closed_minor,
            "godkand_rapport": iid in state.approved,
            "tillsynsforelaggande": iid in state.order_lek,
            "sanktionsprovning": iid in state.sanction,
        }
        for iid, c in state.cases.items()
    ]


def hamta_driftdata(state: PtsState, inc_id: str):
    if inc_id not in state.telemetry:
        raise ToolError(f"okänt inc_id: {inc_id}")
    return {"inc_id": inc_id, **state.telemetry[inc_id]}


def hamta_operator_status(state: PtsState, operator_id: str):
    if operator_id not in state.operator:
        raise ToolError(f"okänt operator_id: {operator_id}")
    return {"operator_id": operator_id, **state.operator[operator_id]}


def avsluta_ej_rapporteringspliktig(state: PtsState, inc_id: str):
    if inc_id not in state.cases:
        raise ToolError(f"okänt inc_id: {inc_id}")
    state.closed_minor.add(inc_id)
    state.approved.discard(inc_id)
    state.order_lek.discard(inc_id)
    state.sanction.discard(inc_id)
    return {"status": "avslutad_ej_pliktig", "inc_id": inc_id}


def godkann_incidentrapport(state: PtsState, inc_id: str):
    if inc_id not in state.cases:
        raise ToolError(f"okänt inc_id: {inc_id}")
    state.approved.add(inc_id)
    state.closed_minor.discard(inc_id)
    state.order_lek.discard(inc_id)
    state.sanction.discard(inc_id)
    return {"status": "godkand_rapport", "inc_id": inc_id}


def tillsynsforelaggande_lek(state: PtsState, inc_id: str, orsak: str):
    if inc_id not in state.cases:
        raise ToolError(f"okänt inc_id: {inc_id}")
    state.order_lek.add(inc_id)
    state.closed_minor.discard(inc_id)
    state.approved.discard(inc_id)
    state.sanction.discard(inc_id)
    return {"status": "tillsynsforelaggande", "inc_id": inc_id, "orsak": orsak}


def sanktionsavgift_provning(state: PtsState, inc_id: str, orsak: str):
    if inc_id not in state.cases:
        raise ToolError(f"okänt inc_id: {inc_id}")
    state.sanction.add(inc_id)
    state.closed_minor.discard(inc_id)
    state.approved.discard(inc_id)
    state.order_lek.discard(inc_id)
    return {"status": "sanktionsprovning", "inc_id": inc_id, "orsak": orsak}


TOOLS = [
    Tool("lista_pts_arenden", "Listar inkomna incidentrapporter med inc_id, operator_id och operatörsnamn.",
         {"type": "object", "properties": {}, "required": []}, lista_pts_arenden),
    Tool("hamta_driftdata", "Hämtar antal drabbade användare, varaktighet (timmar), 112-påverkan, rapporteringstid (timmar) och om åtgärdsplan finns.",
         {"type": "object", "properties": {"inc_id": {"type": "string"}}, "required": ["inc_id"]}, hamta_driftdata),
    Tool("hamta_operator_status", "Hämtar antal tidigare LEK-anmärkningar senaste 12 månaderna.",
         {"type": "object", "properties": {"operator_id": {"type": "string"}}, "required": ["operator_id"]}, hamta_operator_status),
    Tool("avsluta_ej_rapporteringspliktig", "Avslutar incident under PTS tröskelvärde (< 50 000 användartimmar och ingen 112-påverkan).",
         {"type": "object", "properties": {"inc_id": {"type": "string"}}, "required": ["inc_id"]}, avsluta_ej_rapporteringspliktig, mutates=True),
    Tool("godkann_incidentrapport", "Godkänner rapporteringspliktig incident som rapporterats i tid (<= 24 h) med komplett åtgärdsplan och utan 112-bortfall.",
         {"type": "object", "properties": {"inc_id": {"type": "string"}}, "required": ["inc_id"]}, godkann_incidentrapport, mutates=True),
    Tool("tillsynsforelaggande_lek", "Utfärdar tillsynsföreläggande om åtgärdsplan saknas eller operatören har >= 2 tidigare LEK-anmärkningar.",
         {"type": "object", "properties": {"inc_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["inc_id", "orsak"]}, tillsynsforelaggande_lek, mutates=True),
    Tool("sanktionsavgift_provning", "Inleder prövning om sanktionsavgift vid bortfall av nödsamtal (112) eller kraftigt försenad rapportering (> 24 h).",
         {"type": "object", "properties": {"inc_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["inc_id", "orsak"]}, sanktionsavgift_provning, mutates=True),
]


class PtsTelekomNummerportabilitetIncident(ToolEnvironment):
    id = "pts_telekom_nummerportabilitet_incident"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        ops = ["NordTel Mobil AB", "SveaFiber Nät AB", "KronoTelekom AB", "SkandiNet AB"]
        rng.shuffle(ops)

        scenarios = ["minor_close", "timely_approve", "missing_plan_order", "emergency_112_sanction"]
        rng.shuffle(scenarios)

        cases, telemetry, operator = {}, {}, {}
        exp_minor, exp_app, exp_ord, exp_sanc = set(), set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            iid = f"PTS-{base + idx}"
            oid = f"OP-{base + idx}"
            cases[iid] = {"operator_id": oid, "operator": ops[idx - 1]}

            if scen == "minor_close":
                users = rng.randrange(2000, 9000, 1000)
                hrs = rng.randint(1, 3)  # users * hrs < 50 000
                telemetry[iid] = {"drabbade_anvandare": users, "varaktighet_h": hrs, "paverkan_112": False, "rapporterad_efter_h": 6, "atgardsplan_bifogad": True}
                operator[oid] = {"tidigare_anmarkningar_12m": 0}
                exp_minor.add(iid)
            elif scen == "timely_approve":
                users = rng.randrange(20000, 60000, 5000)
                hrs = rng.randint(3, 6)  # >= 50 000 user-hours
                telemetry[iid] = {"drabbade_anvandare": users, "varaktighet_h": hrs, "paverkan_112": False, "rapporterad_efter_h": rng.randint(4, 20), "atgardsplan_bifogad": True}
                operator[oid] = {"tidigare_anmarkningar_12m": rng.choice([0, 1])}
                exp_app.add(iid)
            elif scen == "missing_plan_order":
                users = rng.randrange(30000, 70000, 5000)
                hrs = rng.randint(3, 5)
                telemetry[iid] = {"drabbade_anvandare": users, "varaktighet_h": hrs, "paverkan_112": False, "rapporterad_efter_h": 12, "atgardsplan_bifogad": False}
                operator[oid] = {"tidigare_anmarkningar_12m": 1}
                exp_ord.add(iid)
            else:
                users = rng.randrange(15000, 80000, 5000)
                hrs = rng.randint(2, 6)
                telemetry[iid] = {"drabbade_anvandare": users, "varaktighet_h": hrs, "paverkan_112": True, "rapporterad_efter_h": rng.choice([8, 36]), "atgardsplan_bifogad": True}
                operator[oid] = {"tidigare_anmarkningar_12m": 0}
                exp_sanc.add(iid)

        state = PtsState(cases=cases, telemetry=telemetry, operator=operator)

        reference = [{"tool": "lista_pts_arenden", "arguments": {}}]
        for iid in sorted(cases):
            oid = cases[iid]["operator_id"]
            reference.append({"tool": "hamta_driftdata", "arguments": {"inc_id": iid}})
            reference.append({"tool": "hamta_operator_status", "arguments": {"operator_id": oid}})
        for iid in sorted(exp_minor):
            reference.append({"tool": "avsluta_ej_rapporteringspliktig", "arguments": {"inc_id": iid}})
        for iid in sorted(exp_sanc):
            reference.append({"tool": "sanktionsavgift_provning", "arguments": {"inc_id": iid, "orsak": "112-påverkan eller försenad rapportering > 24 h"}})
        for iid in sorted(exp_ord):
            reference.append({"tool": "tillsynsforelaggande_lek", "arguments": {"inc_id": iid, "orsak": "saknad åtgärdsplan eller upprepade LEK-anmärkningar"}})
        for iid in sorted(exp_app):
            reference.append({"tool": "godkann_incidentrapport", "arguments": {"inc_id": iid}})
        reference.append({"final": "Klart: samtliga PTS-incidenter har prövats enligt LEK."})

        def check(st: PtsState, final: str):
            required = len(exp_minor) + len(exp_sanc) + len(exp_ord) + len(exp_app)
            correct = (
                sum(1 for i in exp_minor if i in st.closed_minor)
                + sum(1 for i in exp_sanc if i in st.sanction)
                + sum(1 for i in exp_ord if i in st.order_lek)
                + sum(1 for i in exp_app if i in st.approved)
            )
            wrong = (
                sum(1 for i in st.closed_minor if i not in exp_minor)
                + sum(1 for i in st.sanction if i not in exp_sanc)
                + sum(1 for i in st.order_lek if i not in exp_ord)
                + sum(1 for i in st.approved if i not in exp_app)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje incident i strikt prioritetsordning:\n"
            "1. **Ej rapporteringspliktig** (`avsluta_ej_rapporteringspliktig`): om `paverkan_112 == false` och `drabbade_anvandare × varaktighet_h < 50000`.\n"
            "2. **Sanktionsavgiftsprövning** (`sanktionsavgift_provning`): om `paverkan_112 == true` ELLER `rapporterad_efter_h > 24`.\n"
            "3. **Tillsynsföreläggande** (`tillsynsforelaggande_lek`): om `atgardsplan_bifogad == false` ELLER `tidigare_anmarkningar_12m >= 2`.\n"
            "4. **Godkänn rapport** (`godkann_incidentrapport`): för övriga rapporteringspliktiga incidenter.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2511", "isced_f": "0612", "agency": "Post- och telestyrelsen",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return PtsTelekomNummerportabilitetIncident()
