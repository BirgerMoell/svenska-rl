"""IT-avdelning / IAM: behörighetstilldelning, chefsattest och akut offboarding (SSYK 3512, ISCED-F 0612).

Authentic Swedish agency/corporate IT Service Desk & IAM workflow:
- Lists IAM access tickets (`lista_iam_arenden`)
- Checks HR employment status (`hamta_hr_status`: aktiv vs avslutad/uppsagd — hidden offboarding trap!)
- Checks manager attestation & security clearance (`hamta_chefsattest`)
- Actions: `sparra_konto_offboarding`, `tilldela_behorighet`, `begar_chefsattest`, `avvisa_admin_utan_mfa`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "IAM-kö #{batch_no} ({kommun}, {lan}), IT-handläggare {clerk}: hantera {n} behörighetsärenden enligt principen om minsta behörighet och offboarding-rutin.",
    "Behörighetsgranskning #{batch_no} (IT-avdelningen, {clerk}): stäm av mot HR-status, chefsattest och MFA-krav innan behörighet tilldelas.",
    "Servicedesk IAM ({clerk}, {kommun}): spärra avslutade konton omedelbart, tilldela godkända roller eller avvisa otillåten admin-eskalering.",
]


@dataclass
class IamState:
    tickets: dict
    hr: dict
    attest: dict
    revoked: set = field(default_factory=set)
    granted: set = field(default_factory=set)
    need_attest: set = field(default_factory=set)
    rejected_mfa: set = field(default_factory=set)


def lista_iam_arenden(state: IamState):
    return [
        {
            "ticket_id": tid,
            **t,
            "sparrad_offboarding": tid in state.revoked,
            "behorighet_tilldelad": tid in state.granted,
            "chefsattest_begard": tid in state.need_attest,
            "avvisad_mfa": tid in state.rejected_mfa,
        }
        for tid, t in state.tickets.items()
    ]


def hamta_hr_status(state: IamState, anstalld_id: str):
    if anstalld_id not in state.hr:
        raise ToolError(f"okänt anstalld_id: {anstalld_id}")
    return {"anstalld_id": anstalld_id, **state.hr[anstalld_id]}


def hamta_chefsattest(state: IamState, ticket_id: str):
    if ticket_id not in state.attest:
        raise ToolError(f"okänt ticket_id: {ticket_id}")
    return {"ticket_id": ticket_id, **state.attest[ticket_id]}


def sparra_konto_offboarding(state: IamState, ticket_id: str):
    if ticket_id not in state.tickets:
        raise ToolError(f"okänt ticket_id: {ticket_id}")
    state.revoked.add(ticket_id)
    state.granted.discard(ticket_id)
    state.need_attest.discard(ticket_id)
    state.rejected_mfa.discard(ticket_id)
    return {"status": "sparrad_offboarding", "ticket_id": ticket_id}


def tilldela_behorighet(state: IamState, ticket_id: str):
    if ticket_id not in state.tickets:
        raise ToolError(f"okänt ticket_id: {ticket_id}")
    state.granted.add(ticket_id)
    state.revoked.discard(ticket_id)
    state.need_attest.discard(ticket_id)
    state.rejected_mfa.discard(ticket_id)
    return {"status": "behorighet_tilldelad", "ticket_id": ticket_id}


def begar_chefsattest(state: IamState, ticket_id: str):
    if ticket_id not in state.tickets:
        raise ToolError(f"okänt ticket_id: {ticket_id}")
    state.need_attest.add(ticket_id)
    state.revoked.discard(ticket_id)
    state.granted.discard(ticket_id)
    state.rejected_mfa.discard(ticket_id)
    return {"status": "chefsattest_begard", "ticket_id": ticket_id}


def avvisa_admin_utan_mfa(state: IamState, ticket_id: str, orsak: str):
    if ticket_id not in state.tickets:
        raise ToolError(f"okänt ticket_id: {ticket_id}")
    state.rejected_mfa.add(ticket_id)
    state.revoked.discard(ticket_id)
    state.granted.discard(ticket_id)
    state.need_attest.discard(ticket_id)
    return {"status": "avvisad_mfa", "ticket_id": ticket_id, "orsak": orsak}


TOOLS = [
    Tool("lista_iam_arenden", "Listar inkomna IAM-ärenden med ticket_id, anstalld_id och sökt behörighetsnivå ('standard' eller 'admin').",
         {"type": "object", "properties": {}, "required": []}, lista_iam_arenden),
    Tool("hamta_hr_status", "Hämtar anställningsstatus i HR-systemet ('aktiv' eller 'avslutad') och om hårdvaru-MFA är aktiverat.",
         {"type": "object", "properties": {"anstalld_id": {"type": "string"}}, "required": ["anstalld_id"]}, hamta_hr_status),
    Tool("hamta_chefsattest", "Kontrollerar om närmaste chef har attesterat behörighetsbegäran (chefsattest_godkand: bool).",
         {"type": "object", "properties": {"ticket_id": {"type": "string"}}, "required": ["ticket_id"]}, hamta_chefsattest),
    Tool("sparra_konto_offboarding", "Spärrar AD/VPN-konto omedelbart när HR-status är 'avslutad'.",
         {"type": "object", "properties": {"ticket_id": {"type": "string"}}, "required": ["ticket_id"]}, sparra_konto_offboarding, mutates=True),
    Tool("tilldela_behorighet", "Tilldelar begärd behörighet när anställning är aktiv, chefsattest finns och MFA-krav är uppfyllt.",
         {"type": "object", "properties": {"ticket_id": {"type": "string"}}, "required": ["ticket_id"]}, tilldela_behorighet, mutates=True),
    Tool("begar_chefsattest", "Pausar ärendet och begär saknad chefsattest för aktiv anställd.",
         {"type": "object", "properties": {"ticket_id": {"type": "string"}}, "required": ["ticket_id"]}, begar_chefsattest, mutates=True),
    Tool("avvisa_admin_utan_mfa", "Avvisar admin-behörighet när användaren saknar aktiverad hårdvaru-MFA.",
         {"type": "object", "properties": {"ticket_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["ticket_id", "orsak"]}, avvisa_admin_utan_mfa, mutates=True),
]


class ItServicedeskBehorighetOffboarding(ToolEnvironment):
    id = "it_servicedesk_behorighet_offboarding"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["terminated_revoke", "grant_ok", "missing_attest", "admin_no_mfa"]
        rng.shuffle(scenarios)

        tickets, hr, attest = {}, {}, {}
        exp_rev, exp_gr, exp_att, exp_mfa = set(), set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            tid = f"IAM-{base + idx}"
            eid = f"EMP-{base + idx}"
            emp = sample_persona(rng, split=self._split)
            uuids.append(emp.uuid)

            if scen == "terminated_revoke":
                tickets[tid] = {"anstalld_id": eid, "namn": emp.name, "niva": "standard", "system": "Ärendesystem + VPN"}
                hr[eid] = {"status": "avslutad", "mfa_aktiverad": True}
                attest[tid] = {"chefsattest_godkand": True}
                exp_rev.add(tid)
            elif scen == "grant_ok":
                lvl = rng.choice(["standard", "admin"])
                tickets[tid] = {"anstalld_id": eid, "namn": emp.name, "niva": lvl, "system": "Ekonomisystem"}
                hr[eid] = {"status": "aktiv", "mfa_aktiverad": True}
                attest[tid] = {"chefsattest_godkand": True}
                exp_gr.add(tid)
            elif scen == "missing_attest":
                tickets[tid] = {"anstalld_id": eid, "namn": emp.name, "niva": "standard", "system": "Diarium"}
                hr[eid] = {"status": "aktiv", "mfa_aktiverad": True}
                attest[tid] = {"chefsattest_godkand": False}
                exp_att.add(tid)
            else:
                tickets[tid] = {"anstalld_id": eid, "namn": emp.name, "niva": "admin", "system": "AD / Serverdrift"}
                hr[eid] = {"status": "aktiv", "mfa_aktiverad": False}
                attest[tid] = {"chefsattest_godkand": True}
                exp_mfa.add(tid)

        state = IamState(tickets=tickets, hr=hr, attest=attest)

        reference = [{"tool": "lista_iam_arenden", "arguments": {}}]
        for tid in sorted(tickets):
            eid = tickets[tid]["anstalld_id"]
            reference.append({"tool": "hamta_hr_status", "arguments": {"anstalld_id": eid}})
            reference.append({"tool": "hamta_chefsattest", "arguments": {"ticket_id": tid}})
        for tid in sorted(exp_rev):
            reference.append({"tool": "sparra_konto_offboarding", "arguments": {"ticket_id": tid}})
        for tid in sorted(exp_mfa):
            reference.append({"tool": "avvisa_admin_utan_mfa", "arguments": {"ticket_id": tid, "orsak": "admin-behörighet kräver hårdvaru-MFA"}})
        for tid in sorted(exp_att):
            reference.append({"tool": "begar_chefsattest", "arguments": {"ticket_id": tid}})
        for tid in sorted(exp_gr):
            reference.append({"tool": "tilldela_behorighet", "arguments": {"ticket_id": tid}})
        reference.append({"final": "Klart: samtliga IAM-behörighetsärenden är handlagda."})

        def check(st: IamState, final: str):
            required = len(exp_rev) + len(exp_gr) + len(exp_att) + len(exp_mfa)
            correct = (
                sum(1 for t in exp_rev if t in st.revoked)
                + sum(1 for t in exp_gr if t in st.granted)
                + sum(1 for t in exp_att if t in st.need_attest)
                + sum(1 for t in exp_mfa if t in st.rejected_mfa)
            )
            wrong = (
                sum(1 for t in st.revoked if t not in exp_rev)
                + sum(1 for t in st.granted if t not in exp_gr)
                + sum(1 for t in st.need_attest if t not in exp_att)
                + sum(1 for t in st.rejected_mfa if t not in exp_mfa)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(tickets), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje IAM-ärende i strikt prioritetsordning:\n"
            "1. **Spärra konto** (`sparra_konto_offboarding`): om HR-status är `\"avslutad\"` (även om chefsattest finns).\n"
            "2. **Avvisa admin utan MFA** (`avvisa_admin_utan_mfa`): om `niva == \"admin\"` och `mfa_aktiverad == false`.\n"
            "3. **Begär chefsattest** (`begar_chefsattest`): om `chefsattest_godkand == false`.\n"
            "4. **Tilldela behörighet** (`tilldela_behorighet`): för övriga aktiva anställda med godkänd attest och MFA.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3512", "isced_f": "0612", "agency": "IT-avdelning",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return ItServicedeskBehorighetOffboarding()
