"""Projektkontor (PMO): ändringsbegäran (ÄTA/CR), budgetreserv, attestordning och styrgruppseskalering (SSYK 2421, ISCED-F 0413).

Authentic Swedish corporate/public PMO workflow:
- Lists incoming Change Requests (`lista_andringsbegaran`)
- Fetches project budget & contingency reserve (`hamta_projektbudget`: remaining reserve, PM attestation limit)
- Fetches critical-path & info-security impact (`hamta_konsekvensanalys`)
- Actions: `godkann_cr_pm`, `eskalera_styrgrupp`, `avvisa_cr`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "PMO-beredning #{batch_no} ({kommun}, {lan}), projektledare {clerk}: pröva {n} ändringsbegäranden (CR/ÄTA) enligt projektets attestordning och budgetreserv.",
    "Styrgruppsunderlag #{batch_no} (Projektkontoret, {clerk}): bedöm budgettäckning, tidplanspåverkan på kritisk linje och informationssäkerhetskrav.",
    "Ändringslogg PMO ({clerk}, {kommun}): godkänn CR inom projektledarens attestgräns, eskalera till styrgrupp eller avvisa oskäliga/otäckta ändringar.",
]


@dataclass
class PmoState:
    crs: dict
    budgets: dict
    impacts: dict
    approved_pm: set = field(default_factory=set)
    escalated: set = field(default_factory=set)
    rejected: set = field(default_factory=set)


def lista_andringsbegaran(state: PmoState):
    return [
        {
            "cr_id": cid,
            **c,
            "godkand_pm": cid in state.approved_pm,
            "eskalerad_styrgrupp": cid in state.escalated,
            "avvisad": cid in state.rejected,
        }
        for cid, c in state.crs.items()
    ]


def hamta_projektbudget(state: PmoState, projekt_id: str):
    if projekt_id not in state.budgets:
        raise ToolError(f"okänt projekt_id: {projekt_id}")
    return {"projekt_id": projekt_id, **state.budgets[projekt_id]}


def hamta_konsekvensanalys(state: PmoState, cr_id: str):
    if cr_id not in state.impacts:
        raise ToolError(f"okänt cr_id: {cr_id}")
    return {"cr_id": cr_id, **state.impacts[cr_id]}


def godkann_cr_pm(state: PmoState, cr_id: str):
    if cr_id not in state.crs:
        raise ToolError(f"okänt cr_id: {cr_id}")
    state.approved_pm.add(cr_id)
    state.escalated.discard(cr_id)
    state.rejected.discard(cr_id)
    return {"status": "godkand_pm", "cr_id": cr_id}


def eskalera_styrgrupp(state: PmoState, cr_id: str, orsak: str):
    if cr_id not in state.crs:
        raise ToolError(f"okänt cr_id: {cr_id}")
    state.escalated.add(cr_id)
    state.approved_pm.discard(cr_id)
    state.rejected.discard(cr_id)
    return {"status": "eskalerad_styrgrupp", "cr_id": cr_id, "orsak": orsak}


def avvisa_cr(state: PmoState, cr_id: str, orsak: str):
    if cr_id not in state.crs:
        raise ToolError(f"okänt cr_id: {cr_id}")
    state.rejected.add(cr_id)
    state.approved_pm.discard(cr_id)
    state.escalated.discard(cr_id)
    return {"status": "avvisad", "cr_id": cr_id, "orsak": orsak}


TOOLS = [
    Tool("lista_andringsbegaran", "Listar ändringsbegäranden med cr_id, projekt_id och begärd kostnad (kr).",
         {"type": "object", "properties": {}, "required": []}, lista_andringsbegaran),
    Tool("hamta_projektbudget", "Hämtar återstående budgetreserv (kr) och projektledarens attestgräns (kr).",
         {"type": "object", "properties": {"projekt_id": {"type": "string"}}, "required": ["projekt_id"]}, hamta_projektbudget),
    Tool("hamta_konsekvensanalys", "Hämtar påverkan på kritisk linje (dagar) och om informationssäkerhetsgranskning är godkänd (infosec_godkand: bool).",
         {"type": "object", "properties": {"cr_id": {"type": "string"}}, "required": ["cr_id"]}, hamta_konsekvensanalys),
    Tool("godkann_cr_pm", "Godkänner ändringsbegäran direkt inom projektledarens mandat (ryms i reserv, <= attestgräns, <= 5 dagar på kritisk linje och infosec OK).",
         {"type": "object", "properties": {"cr_id": {"type": "string"}}, "required": ["cr_id"]}, godkann_cr_pm, mutates=True),
    Tool("eskalera_styrgrupp", "Eskalerar till styrgrupp när infosec är OK men kostnad > attestgräns, kostnad > reserv eller påverkan på kritisk linje > 5 dagar.",
         {"type": "object", "properties": {"cr_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["cr_id", "orsak"]}, eskalera_styrgrupp, mutates=True),
    Tool("avvisa_cr", "Avvisar ändringsbegäran omedelbart om informationssäkerhetsgranskningen inte är godkänd (infosec_godkand == false).",
         {"type": "object", "properties": {"cr_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["cr_id", "orsak"]}, avvisa_cr, mutates=True),
]


class ProjektkontorForandringsbegaranBudget(ToolEnvironment):
    id = "projektkontor_forandringsbegaran_budget"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["pm_approve", "escalate_budget_or_attest", "escalate_schedule", "reject_infosec"]
        rng.shuffle(scenarios)

        crs, budgets, impacts = {}, {}, {}
        exp_pm, exp_esc, exp_rej = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            cid = f"CR-{base + idx}"
            pid = f"PRJ-{base + idx}"

            if scen == "pm_approve":
                cost = rng.randrange(40000, 140000, 20000)
                crs[cid] = {"projekt_id": pid, "kostnad_kr": cost, "beskrivning": "API-anpassning ekonomisystem"}
                budgets[pid] = {"aterstaende_reserv_kr": 400000, "pm_attestgrans_kr": 150000}
                impacts[cid] = {"kritisk_linje_dagar": rng.randint(0, 4), "infosec_godkand": True}
                exp_pm.add(cid)
            elif scen == "escalate_budget_or_attest":
                cost = rng.randrange(200000, 350000, 50000)
                crs[cid] = {"projekt_id": pid, "kostnad_kr": cost, "beskrivning": "Utökad datamigrering"}
                budgets[pid] = {"aterstaende_reserv_kr": 500000, "pm_attestgrans_kr": 150000}
                impacts[cid] = {"kritisk_linje_dagar": 2, "infosec_godkand": True}
                exp_esc.add(cid)
            elif scen == "escalate_schedule":
                cost = rng.randrange(50000, 120000, 10000)
                crs[cid] = {"projekt_id": pid, "kostnad_kr": cost, "beskrivning": "Ny integrationsmodul"}
                budgets[pid] = {"aterstaende_reserv_kr": 400000, "pm_attestgrans_kr": 150000}
                impacts[cid] = {"kritisk_linje_dagar": rng.randint(7, 14), "infosec_godkand": True}
                exp_esc.add(cid)
            else:
                cost = rng.randrange(40000, 100000, 20000)
                crs[cid] = {"projekt_id": pid, "kostnad_kr": cost, "beskrivning": "Extern molnexport utan kryptering"}
                budgets[pid] = {"aterstaende_reserv_kr": 400000, "pm_attestgrans_kr": 150000}
                impacts[cid] = {"kritisk_linje_dagar": 1, "infosec_godkand": False}
                exp_rej.add(cid)

        state = PmoState(crs=crs, budgets=budgets, impacts=impacts)

        reference = [{"tool": "lista_andringsbegaran", "arguments": {}}]
        for cid in sorted(crs):
            pid = crs[cid]["projekt_id"]
            reference.append({"tool": "hamta_projektbudget", "arguments": {"projekt_id": pid}})
            reference.append({"tool": "hamta_konsekvensanalys", "arguments": {"cr_id": cid}})
        for cid in sorted(exp_rej):
            reference.append({"tool": "avvisa_cr", "arguments": {"cr_id": cid, "orsak": "ej godkänd informationssäkerhetsgranskning"}})
        for cid in sorted(exp_esc):
            reference.append({"tool": "eskalera_styrgrupp", "arguments": {"cr_id": cid, "orsak": "överstiger PM-attestgräns, reserv eller 5 dagar kritisk linje"}})
        for cid in sorted(exp_pm):
            reference.append({"tool": "godkann_cr_pm", "arguments": {"cr_id": cid}})
        reference.append({"final": "Klart: samtliga ändringsbegäranden har beretts enligt PMO-styrning."})

        def check(st: PmoState, final: str):
            required = len(exp_pm) + len(exp_esc) + len(exp_rej)
            correct = (
                sum(1 for c in exp_pm if c in st.approved_pm)
                + sum(1 for c in exp_esc if c in st.escalated)
                + sum(1 for c in exp_rej if c in st.rejected)
            )
            wrong = (
                sum(1 for c in st.approved_pm if c not in exp_pm)
                + sum(1 for c in st.escalated if c not in exp_esc)
                + sum(1 for c in st.rejected if c not in exp_rej)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(crs), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje ändringsbegäran (CR) i prioritetsordning:\n"
            "1. **Avvisa direkt** (`avvisa_cr`): om `infosec_godkand == false`.\n"
            "2. **Eskalera till styrgrupp** (`eskalera_styrgrupp`): om `kostnad_kr > pm_attestgrans_kr`, `kostnad_kr > aterstaende_reserv_kr` eller `kritisk_linje_dagar > 5`.\n"
            "3. **Godkänn inom PM-mandat** (`godkann_cr_pm`): för övriga CR.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2421", "isced_f": "0413", "agency": "Projektkontor",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return ProjektkontorForandringsbegaranBudget()
