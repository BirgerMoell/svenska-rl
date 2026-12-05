"""IAM-behörighetsgranskning, säkerhetsklassning och SoD-konflikter (SSYK 2511, ISCED-F 0613).

Grounded in `task_catalogue` blueprint `2511-02` (Systemanalytiker och IT-arkitekter
m.fl.: "Granska behörighetsansökningar, säkerhetsklassning och funktionsseparation
(SoD) i verksamhetskritiska system") + `naiss-se/swedish-personas-v3`.

Deep 7-tool environment requiring cross-referencing 4 IAM tables:
- Access requests (`lista_ansokningar`)
- HR employee record (`hamta_anstalld`)
- System security & SoD policy (`hamta_systempolicy`)
- Current user roles & manager approval (`hamta_anvandarroller`, `hamta_chefsgodkannande`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "IAM-granskningskö #{batch_no} ({kommun}, {lan}) — ansvarig IT-arkitekt {arch}: behandla inkomna behörighetsansökningar enligt säkerhetspolicyn.",
    "Veckans behörighetskontroll ({arch}, {kommun}): verifiera anställningsstatus, säkerhetsklass, SoD-konflikter och chefsgodkännande innan rättigheter delas ut.",
    "Säkerhetsärende IAM-{batch_no} ({kommun}, {arch}): korsgranska {n} systemansökningar mot HR-register, nuvarande roller och godkännandelogg.",
]


@dataclass
class IamState:
    requests: dict
    employees: dict
    policies: dict
    current_roles: dict
    approvals: dict
    granted: set = field(default_factory=set)
    denied: set = field(default_factory=set)
    approval_requested: dict = field(default_factory=dict)  # arende_id -> chef_id


def lista_ansokningar(state: IamState):
    return [
        {
            "arende_id": aid,
            **r,
            "beviljad": aid in state.granted,
            "avslagen": aid in state.denied,
            "chefsgodkannande_begart": aid in state.approval_requested,
        }
        for aid, r in state.requests.items()
    ]


def hamta_anstalld(state: IamState, anvandare_id: str):
    if anvandare_id not in state.employees:
        raise ToolError(f"okänd anvandare_id: {anvandare_id}")
    return {"anvandare_id": anvandare_id, **state.employees[anvandare_id]}


def hamta_systempolicy(state: IamState, system_id: str):
    if system_id not in state.policies:
        raise ToolError(f"okänt system_id: {system_id}")
    return {"system_id": system_id, **state.policies[system_id]}


def hamta_anvandarroller(state: IamState, anvandare_id: str):
    if anvandare_id not in state.current_roles:
        raise ToolError(f"okänd anvandare_id: {anvandare_id}")
    return {"anvandare_id": anvandare_id, "nuvarande_roller": state.current_roles[anvandare_id]}


def hamta_chefsgodkannande(state: IamState, arende_id: str):
    if arende_id not in state.approvals:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.approvals[arende_id]}


def bevilja_behorighet(state: IamState, arende_id: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.granted.add(arende_id)
    state.denied.discard(arende_id)
    state.approval_requested.pop(arende_id, None)
    return {"status": "beviljad", "arende_id": arende_id}


def avsla_ansokan(state: IamState, arende_id: str, orsak: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.granted.discard(arende_id)
    state.approval_requested.pop(arende_id, None)
    return {"status": "avslagen", "arende_id": arende_id, "orsak": orsak}


def begar_chefsgodkannande(state: IamState, arende_id: str, chef_id: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.approval_requested[arende_id] = chef_id
    state.granted.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "chefsgodkannande_begart", "arende_id": arende_id, "chef_id": chef_id}


TOOLS = [
    Tool("lista_ansokningar", "Listar öppna behörighetsansökningar med anvandare_id, system_id och begärd roll.",
         {"type": "object", "properties": {}, "required": []}, lista_ansokningar),
    Tool("hamta_anstalld", "Hämtar HR-uppgifter (aktiv anställning, säkerhetsklass 1–3, chef_id).",
         {"type": "object", "properties": {"anvandare_id": {"type": "string"}}, "required": ["anvandare_id"]}, hamta_anstalld),
    Tool("hamta_systempolicy", "Hämtar systemets krav: lägsta säkerhetsklass, SoD-konflikter och om chefsgodkännande krävs.",
         {"type": "object", "properties": {"system_id": {"type": "string"}}, "required": ["system_id"]}, hamta_systempolicy),
    Tool("hamta_anvandarroller", "Listar användarens befintliga roller i organisationens system.",
         {"type": "object", "properties": {"anvandare_id": {"type": "string"}}, "required": ["anvandare_id"]}, hamta_anvandarroller),
    Tool("hamta_chefsgodkannande", "Kontrollerar om närmaste chef har godkänt ansökan i ärendeloggen.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_chefsgodkannande),
    Tool("bevilja_behorighet", "Beviljar behörigheten när samtliga säkerhets-, SoD- och godkännandekrav är uppfyllda.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         bevilja_behorighet, mutates=True),
    Tool("avsla_ansokan", "Avslår ansökan vid inaktiv anställning, för låg säkerhetsklass eller SoD-rollkonflikt.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_ansokan, mutates=True),
    Tool("begar_chefsgodkannande", "Begär saknat chefsgodkännande från användarens chef_id när övriga krav är uppfyllda.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "chef_id": {"type": "string"}},
          "required": ["arende_id", "chef_id"]}, begar_chefsgodkannande, mutates=True),
]


class ItArkitektIncidentBehorighet(ToolEnvironment):
    id = "it_arkitekt_incident_behorighet"

    def generate(self, rng):
        arch = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        policies = {
            "ERP-FIN": {"min_sakerhetsklass": 2, "kraver_chefsgodkannande": True, "sod_konflikter": {"utbetalare": ["leverantorsregister_admin"]}},
            "PROD-DB": {"min_sakerhetsklass": 3, "kraver_chefsgodkannande": True, "sod_konflikter": {"prod_deploy": ["kodgranskare_admin"]}},
            "BI-READ": {"min_sakerhetsklass": 1, "kraver_chefsgodkannande": False, "sod_konflikter": {}},
        }

        scenarios = ["grant_high", "deny_sod", "need_mgr", rng.choice(["deny_clearance", "deny_inactive", "grant_low_no_mgr"])]
        rng.shuffle(scenarios)

        requests, employees, current_roles, approvals = {}, {}, {}, {}
        exp_grant, exp_deny, exp_mgr = set(), set(), {}

        for idx, scen in enumerate(scenarios, 1):
            aid = f"IAM-{base + idx}"
            uid = f"USR-{base + idx}"
            cid = f"CHEF-{base + idx}"
            emp = sample_persona(rng, split=self._split)
            if scen == "grant_high":
                requests[aid] = {"anvandare_id": uid, "namn": emp.name, "system_id": "ERP-FIN", "begard_roll": "utbetalare"}
                employees[uid] = {"aktiv": True, "sakerhetsklass": rng.choice([2, 3]), "chef_id": cid}
                current_roles[uid] = ["faktura_lasare"]
                approvals[aid] = {"godkand_av_chef": True, "signerad_av": cid}
                exp_grant.add(aid)
            elif scen == "grant_low_no_mgr":
                requests[aid] = {"anvandare_id": uid, "namn": emp.name, "system_id": "BI-READ", "begard_roll": "analytiker"}
                employees[uid] = {"aktiv": True, "sakerhetsklass": 1, "chef_id": cid}
                current_roles[uid] = []
                approvals[aid] = {"godkand_av_chef": False, "signerad_av": None}  # not required for BI-READ!
                exp_grant.add(aid)
            elif scen == "deny_sod":
                requests[aid] = {"anvandare_id": uid, "namn": emp.name, "system_id": "ERP-FIN", "begard_roll": "utbetalare"}
                employees[uid] = {"aktiv": True, "sakerhetsklass": 3, "chef_id": cid}
                current_roles[uid] = ["leverantorsregister_admin"]
                approvals[aid] = {"godkand_av_chef": True, "signerad_av": cid}
                exp_deny.add(aid)
            elif scen == "need_mgr":
                requests[aid] = {"anvandare_id": uid, "namn": emp.name, "system_id": "PROD-DB", "begard_roll": "prod_deploy"}
                employees[uid] = {"aktiv": True, "sakerhetsklass": 3, "chef_id": cid}
                current_roles[uid] = ["utvecklare"]
                approvals[aid] = {"godkand_av_chef": False, "signerad_av": None}
                exp_mgr[aid] = cid
            elif scen == "deny_clearance":
                requests[aid] = {"anvandare_id": uid, "namn": emp.name, "system_id": "PROD-DB", "begard_roll": "prod_deploy"}
                employees[uid] = {"aktiv": True, "sakerhetsklass": 2, "chef_id": cid}
                current_roles[uid] = ["utvecklare"]
                approvals[aid] = {"godkand_av_chef": True, "signerad_av": cid}
                exp_deny.add(aid)
            else:
                requests[aid] = {"anvandare_id": uid, "namn": emp.name, "system_id": "BI-READ", "begard_roll": "analytiker"}
                employees[uid] = {"aktiv": False, "sakerhetsklass": 2, "chef_id": cid}
                current_roles[uid] = []
                approvals[aid] = {"godkand_av_chef": True, "signerad_av": cid}
                exp_deny.add(aid)

        state = IamState(requests=requests, employees=employees, policies=policies,
                         current_roles=current_roles, approvals=approvals)

        reference = [{"tool": "lista_ansokningar", "arguments": {}}]
        for sys_id in sorted({r["system_id"] for r in requests.values()}):
            reference.append({"tool": "hamta_systempolicy", "arguments": {"system_id": sys_id}})
        for aid in sorted(requests):
            uid = requests[aid]["anvandare_id"]
            reference.append({"tool": "hamta_anstalld", "arguments": {"anvandare_id": uid}})
            reference.append({"tool": "hamta_anvandarroller", "arguments": {"anvandare_id": uid}})
            reference.append({"tool": "hamta_chefsgodkannande", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_grant):
            reference.append({"tool": "bevilja_behorighet", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_ansokan", "arguments": {"arende_id": aid, "orsak": "policybrott eller inaktiv"}})
        for aid, cid in sorted(exp_mgr.items()):
            reference.append({"tool": "begar_chefsgodkannande", "arguments": {"arende_id": aid, "chef_id": cid}})
        reference.append({"final": "Klart: alla behörighetsansökningar är granskade enligt IAM- och SoD-policyn."})

        def check(st: IamState, final: str):
            required = len(exp_grant) + len(exp_deny) + len(exp_mgr)
            correct = (
                sum(1 for aid in exp_grant if aid in st.granted)
                + sum(1 for aid in exp_deny if aid in st.denied)
                + sum(1 for aid, cid in exp_mgr.items() if st.approval_requested.get(aid) == cid)
            )
            wrong = (
                sum(1 for aid in st.granted if aid not in exp_grant)
                + sum(1 for aid in st.denied if aid not in exp_deny)
                + sum(1 for aid, cid in st.approval_requested.items() if exp_mgr.get(aid) != cid)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(arch=arch.name, kommun=arch.kommun, lan=arch.lan, n=len(requests), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Utvärdera varje ansökan i följande prioritetsordning:\n"
            "1. **Avslå** (`avsla_ansokan`): om `aktiv == false`, ELLER `sakerhetsklass < min_sakerhetsklass`, ELLER om användarens `nuvarande_roller` innehåller en roll som står i SoD-konflikt med `begard_roll` i systempolicyn.\n"
            "2. **Begär chefsgodkännande** (`begar_chefsgodkannande` med användarens `chef_id`): om ansökan passerar steg 1, `kraver_chefsgodkannande == true` och `godkand_av_chef == false`.\n"
            "3. **Bevilja** (`bevilja_behorighet`): om samtliga krav är uppfyllda (obs: om `kraver_chefsgodkannande == false` behövs inget chefsgodkännande).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "2511", "isced_f": "0613", "task_catalogue_id": "2511-02",
                  "persona_uuids": [arch.uuid], "level": "hard"},
        )


def create():
    return ItArkitektIncidentBehorighet()
