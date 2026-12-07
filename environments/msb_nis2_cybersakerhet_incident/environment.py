"""MSB / CERT-SE: NIS2-incidenthantering, 24h tidig varning och tillsynsanmälan (SSYK 2512, ISCED-F 0612).

Authentic Swedish Civil Contingencies Agency (MSB / CERT-SE) cybersecurity workflow under NIS2:
- Lists incoming NIS2 cyber incidents (`lista_nis2_incidenter`)
- Fetches entity classification & criticality (`hamta_verksamhetsklassning`: väsentlig vs viktig entitet)
- Fetches CERT-SE technical triage (`hamta_cert_analys`: ransomware/outage severity, 24h warning delay, cross-border)
- Actions: `avsluta_ej_betydande`, `aktivera_cert_se_stod`, `tillsynsanmalan_nis2`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "CERT-SE incidentkö #{batch_no}, MSB ({kommun}, {lan}), cybersäkerhetshandläggare {clerk}: handlägg {n} inkomna NIS2-incidenter.",
    "NIS2-triage #{batch_no} (MSB / CERT-SE, {clerk}): kontrollera 24-timmars tidig varning, samhällskritisk driftpåverkan och behov av tekniskt CERT-stöd.",
    "Incidentlista MSB ({clerk}, {kommun}): avsluta ej betydande incidenter, aktivera CERT-SE-stöd eller gör tillsynsanmälan vid försenad/bristfällig NIS2-rapportering.",
]


@dataclass
class MsbState:
    incidents: dict
    entities: dict
    cert: dict
    closed_minor: set = field(default_factory=set)
    cert_support: set = field(default_factory=set)
    supervision: set = field(default_factory=set)


def lista_nis2_incidenter(state: MsbState):
    return [
        {
            "inc_id": iid,
            **c,
            "avslutad_ej_betydande": iid in state.closed_minor,
            "cert_se_stod": iid in state.cert_support,
            "tillsynsanmalan": iid in state.supervision,
        }
        for iid, c in state.incidents.items()
    ]


def hamta_verksamhetsklassning(state: MsbState, org_id: str):
    if org_id not in state.entities:
        raise ToolError(f"okänt org_id: {org_id}")
    return {"org_id": org_id, **state.entities[org_id]}


def hamta_cert_analys(state: MsbState, inc_id: str):
    if inc_id not in state.cert:
        raise ToolError(f"okänt inc_id: {inc_id}")
    return {"inc_id": inc_id, **state.cert[inc_id]}


def avsluta_ej_betydande(state: MsbState, inc_id: str):
    if inc_id not in state.incidents:
        raise ToolError(f"okänt inc_id: {inc_id}")
    state.closed_minor.add(inc_id)
    state.cert_support.discard(inc_id)
    state.supervision.discard(inc_id)
    return {"status": "avslutad_ej_betydande", "inc_id": inc_id}


def aktivera_cert_se_stod(state: MsbState, inc_id: str, orsak: str):
    if inc_id not in state.incidents:
        raise ToolError(f"okänt inc_id: {inc_id}")
    state.cert_support.add(inc_id)
    state.closed_minor.discard(inc_id)
    state.supervision.discard(inc_id)
    return {"status": "cert_se_stod", "inc_id": inc_id, "orsak": orsak}


def tillsynsanmalan_nis2(state: MsbState, inc_id: str, orsak: str):
    if inc_id not in state.incidents:
        raise ToolError(f"okänt inc_id: {inc_id}")
    state.supervision.add(inc_id)
    state.closed_minor.discard(inc_id)
    state.cert_support.discard(inc_id)
    return {"status": "tillsynsanmalan", "inc_id": inc_id, "orsak": orsak}


TOOLS = [
    Tool("lista_nis2_incidenter", "Listar inkomna NIS2-incidenter med inc_id, org_id och händelsetyp.",
         {"type": "object", "properties": {}, "required": []}, lista_nis2_incidenter),
    Tool("hamta_verksamhetsklassning", "Hämtar NIS2-klassning ('vasentlig' eller 'viktig') och sektor (energi, vatten, sjukvård, kommun).",
         {"type": "object", "properties": {"org_id": {"type": "string"}}, "required": ["org_id"]}, hamta_verksamhetsklassning),
    Tool("hamta_cert_analys", "Hämtar betydande_paverkan (bool), tidig_varning_timmar (int) och om incidenten pågår med aktiv intrångsrisk.",
         {"type": "object", "properties": {"inc_id": {"type": "string"}}, "required": ["inc_id"]}, hamta_cert_analys),
    Tool("avsluta_ej_betydande", "Avslutar incident som inte utgör en betydande NIS2-incident (`betydande_paverkan == false`).",
         {"type": "object", "properties": {"inc_id": {"type": "string"}}, "required": ["inc_id"]}, avsluta_ej_betydande, mutates=True),
    Tool("aktivera_cert_se_stod", "Aktiverar CERT-SE tekniskt stöd och uppföljning när betydande incident rapporterats inom 24 h.",
         {"type": "object", "properties": {"inc_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["inc_id", "orsak"]}, aktivera_cert_se_stod, mutates=True),
    Tool("tillsynsanmalan_nis2", "Överlämnar till tillsynsmyndighet när betydande incident rapporterats efter > 24 h eller utan åtgärdad intrångsrisk vid upprepad försummelse.",
         {"type": "object", "properties": {"inc_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["inc_id", "orsak"]}, tillsynsanmalan_nis2, mutates=True),
]


class MsbNis2CybersakerhetIncident(ToolEnvironment):
    id = "msb_nis2_cybersakerhet_incident"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["minor_close", "timely_cert_support", "late_24h_supervision", "timely_cert_health"]
        rng.shuffle(scenarios)

        incidents, entities, cert = {}, {}, {}
        exp_min, exp_cert, exp_sup = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            iid = f"MSB-{base + idx}"
            oid = f"ENT-{base + idx}"
            if scen == "minor_close":
                incidents[iid] = {"org_id": oid, "typ": "DDoS-försök avvärjt"}
                entities[oid] = {"klassning": "viktig", "sektor": "kommun"}
                cert[iid] = {"betydande_paverkan": False, "tidig_varning_timmar": 10, "pagaende_intrang": False}
                exp_min.add(iid)
            elif scen == "timely_cert_support":
                incidents[iid] = {"org_id": oid, "typ": "Ransomware i SCADA-zon"}
                entities[oid] = {"klassning": "vasentlig", "sektor": "energi"}
                cert[iid] = {"betydande_paverkan": True, "tidig_varning_timmar": rng.randint(3, 18), "pagaende_intrang": True}
                exp_cert.add(iid)
            elif scen == "late_24h_supervision":
                incidents[iid] = {"org_id": oid, "typ": "Dataexfiltrering kunddatabas"}
                entities[oid] = {"klassning": "vasentlig", "sektor": "vatten"}
                cert[iid] = {"betydande_paverkan": True, "tidig_varning_timmar": rng.randint(30, 96), "pagaende_intrang": False}
                exp_sup.add(iid)
            else:
                incidents[iid] = {"org_id": oid, "typ": "Journalsystem otillgängligt"}
                entities[oid] = {"klassning": "vasentlig", "sektor": "sjukvård"}
                cert[iid] = {"betydande_paverkan": True, "tidig_varning_timmar": rng.randint(2, 16), "pagaende_intrang": True}
                exp_cert.add(iid)

        state = MsbState(incidents=incidents, entities=entities, cert=cert)

        reference = [{"tool": "lista_nis2_incidenter", "arguments": {}}]
        for iid in sorted(incidents):
            oid = incidents[iid]["org_id"]
            reference.append({"tool": "hamta_verksamhetsklassning", "arguments": {"org_id": oid}})
            reference.append({"tool": "hamta_cert_analys", "arguments": {"inc_id": iid}})
        for iid in sorted(exp_min):
            reference.append({"tool": "avsluta_ej_betydande", "arguments": {"inc_id": iid}})
        for iid in sorted(exp_sup):
            reference.append({"tool": "tillsynsanmalan_nis2", "arguments": {"inc_id": iid, "orsak": "tidig varning inkom efter > 24 timmar"}})
        for iid in sorted(exp_cert):
            reference.append({"tool": "aktivera_cert_se_stod", "arguments": {"inc_id": iid, "orsak": "betydande NIS2-incident rapporterad i tid"}})
        reference.append({"final": "Klart: samtliga NIS2-incidenter har triagerats hos MSB / CERT-SE."})

        def check(st: MsbState, final: str):
            required = len(exp_min) + len(exp_cert) + len(exp_sup)
            correct = (
                sum(1 for i in exp_min if i in st.closed_minor)
                + sum(1 for i in exp_cert if i in st.cert_support)
                + sum(1 for i in exp_sup if i in st.supervision)
            )
            wrong = (
                sum(1 for i in st.closed_minor if i not in exp_min)
                + sum(1 for i in st.cert_support if i not in exp_cert)
                + sum(1 for i in st.supervision if i not in exp_sup)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(incidents), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje incident i strikt prioritetsordning:\n"
            "1. **Ej betydande** (`avsluta_ej_betydande`): om `betydande_paverkan == false`.\n"
            "2. **Tillsynsanmälan** (`tillsynsanmalan_nis2`): om `betydande_paverkan == true` och `tidig_varning_timmar > 24`.\n"
            "3. **CERT-SE-stöd** (`aktivera_cert_se_stod`): om `betydande_paverkan == true` och `tidig_varning_timmar <= 24`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2512", "isced_f": "0612", "agency": "MSB",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return MsbNis2CybersakerhetIncident()
