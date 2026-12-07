"""Kommunal socialtjänst: ekonomiskt bistånd (4 kap. 1 § SoL), riksnorm och egna tillgångar (SSYK 2635, ISCED-F 0923).

Authentic Swedish municipal social-services workflow (Socialtjänstlagen 4 kap. 1 §):
- Lists monthly social-assistance applications (`lista_bistandsansokningar`)
- Fetches bank-account balances & income (`hamta_ekonomi_och_kontoutdrag`: kontoutdrag_bifogat, banksaldo_kr, nettoinkomst_kr)
- Fetches Arbetsförmedlingen job-seeking status & approved rent (`hamta_planering_och_hyra`: star_till_forfogande, godkand_hyra_kr, riksnorm_kr)
- Actions: `bevilja_bistand` (exact kr = riksnorm + godkand_hyra - nettoinkomst - banksaldo), `begar_kontoutdrag`, `avsla_bistand`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Ekonomiskt bistånd {kommun} kommun ({lan}), socialsekreterare {clerk}, bunt #{batch_no}: beräkna och besluta försörjningsstöd för {n} hushåll enligt 4 kap. 1 § SoL.",
    "SoL-beredning #{batch_no} (Socialtjänsten, {clerk}): kontrollera kontoutdrag, att sökanden står till arbetsmarknadens förfogande och räkna ut normöverskott/underskott.",
    "Handläggarlista Ekonomiskt bistånd ({clerk}, {kommun}): bevilja exakt månadsbelopp, begär saknade kontoutdrag eller avslå vid egna tillgångar / ej aktivt arbetssökande.",
]


@dataclass
class SolState:
    apps: dict
    econ: dict
    plan: dict
    granted: dict = field(default_factory=dict)    # sol_id -> kr
    need_stmt: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_bistandsansokningar(state: SolState):
    return [
        {
            "sol_id": sid,
            **a,
            "beviljat_kr": state.granted.get(sid),
            "kontoutdrag_begart": sid in state.need_stmt,
            "avslag": sid in state.denied,
        }
        for sid, a in state.apps.items()
    ]


def hamta_ekonomi_och_kontoutdrag(state: SolState, sol_id: str):
    if sol_id not in state.econ:
        raise ToolError(f"okänt sol_id: {sol_id}")
    return {"sol_id": sol_id, **state.econ[sol_id]}


def hamta_planering_och_hyra(state: SolState, sol_id: str):
    if sol_id not in state.plan:
        raise ToolError(f"okänt sol_id: {sol_id}")
    return {"sol_id": sol_id, **state.plan[sol_id]}


def bevilja_bistand(state: SolState, sol_id: str, belopp_kr: int):
    if sol_id not in state.apps:
        raise ToolError(f"okänt sol_id: {sol_id}")
    if belopp_kr <= 0:
        raise ToolError("belopp_kr måste vara positivt")
    state.granted[sol_id] = int(belopp_kr)
    state.need_stmt.discard(sol_id)
    state.denied.discard(sol_id)
    return {"status": "beviljat", "sol_id": sol_id, "belopp_kr": int(belopp_kr)}


def begar_kontoutdrag(state: SolState, sol_id: str):
    if sol_id not in state.apps:
        raise ToolError(f"okänt sol_id: {sol_id}")
    state.need_stmt.add(sol_id)
    state.granted.pop(sol_id, None)
    state.denied.discard(sol_id)
    return {"status": "kontoutdrag_begart", "sol_id": sol_id}


def avsla_bistand(state: SolState, sol_id: str, orsak: str):
    if sol_id not in state.apps:
        raise ToolError(f"okänt sol_id: {sol_id}")
    state.denied.add(sol_id)
    state.granted.pop(sol_id, None)
    state.need_stmt.discard(sol_id)
    return {"status": "avslag", "sol_id": sol_id, "orsak": orsak}


TOOLS = [
    Tool("lista_bistandsansokningar", "Listar månadsansökningar om försörjningsstöd med sol_id och sökande.",
         {"type": "object", "properties": {}, "required": []}, lista_bistandsansokningar),
    Tool("hamta_ekonomi_och_kontoutdrag", "Hämtar kontoutdrag_bifogat (bool), banksaldo_kr och nettoinkomst_kr.",
         {"type": "object", "properties": {"sol_id": {"type": "string"}}, "required": ["sol_id"]}, hamta_ekonomi_och_kontoutdrag),
    Tool("hamta_planering_och_hyra", "Hämtar star_till_forfogande (bool — inskriven AF eller sjukskriven), riksnorm_kr och godkand_hyra_kr.",
         {"type": "object", "properties": {"sol_id": {"type": "string"}}, "required": ["sol_id"]}, hamta_planering_och_hyra),
    Tool("bevilja_bistand", "Beviljar försörjningsstöd med exakt beräknat underskott (`riksnorm_kr + godkand_hyra_kr - nettoinkomst_kr - banksaldo_kr`).",
         {"type": "object", "properties": {"sol_id": {"type": "string"}, "belopp_kr": {"type": "integer"}},
          "required": ["sol_id", "belopp_kr"]}, bevilja_bistand, mutates=True),
    Tool("begar_kontoutdrag", "Begär in saknade 3-månaders kontoutdrag innan bistånd kan prövas.",
         {"type": "object", "properties": {"sol_id": {"type": "string"}}, "required": ["sol_id"]}, begar_kontoutdrag, mutates=True),
    Tool("avsla_bistand", "Avslår ansökan när sökanden inte står till arbetsmarknadens förfogande eller har normöverskott (`belopp_kr <= 0`).",
         {"type": "object", "properties": {"sol_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["sol_id", "orsak"]}, avsla_bistand, mutates=True),
]


class KommunSocialtjanstEkonomisktBistandRiktsnorm(ToolEnvironment):
    id = "kommun_socialtjanst_ekonomiskt_bistand_riktsnorm"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["grant_deficit", "missing_bank_stmt", "deny_own_savings", "deny_not_jobseeking"]
        rng.shuffle(scenarios)

        apps, econ, plan = {}, {}, {}
        exp_gr, exp_st, exp_dn = {}, set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            sid = f"SOL-{base + idx}"
            appl = sample_persona(rng, split=self._split)
            uuids.append(appl.uuid)
            apps[sid] = {"sokande": appl.name}

            if scen == "grant_deficit":
                norm = 5180
                rent = rng.randrange(5500, 7500, 500)
                inc = rng.randrange(0, 3000, 500)
                bank = rng.randrange(0, 1000, 200)
                need = norm + rent - inc - bank
                econ[sid] = {"kontoutdrag_bifogat": True, "banksaldo_kr": bank, "nettoinkomst_kr": inc}
                plan[sid] = {"star_till_forfogande": True, "riksnorm_kr": norm, "godkand_hyra_kr": rent}
                exp_gr[sid] = need
            elif scen == "missing_bank_stmt":
                econ[sid] = {"kontoutdrag_bifogat": False, "banksaldo_kr": None, "nettoinkomst_kr": 0}
                plan[sid] = {"star_till_forfogande": True, "riksnorm_kr": 5180, "godkand_hyra_kr": 6000}
                exp_st.add(sid)
            elif scen == "deny_own_savings":
                econ[sid] = {"kontoutdrag_bifogat": True, "banksaldo_kr": rng.randrange(15000, 30000, 5000), "nettoinkomst_kr": 2000}
                plan[sid] = {"star_till_forfogande": True, "riksnorm_kr": 5180, "godkand_hyra_kr": 6500}
                exp_dn.add(sid)
            else:
                econ[sid] = {"kontoutdrag_bifogat": True, "banksaldo_kr": 200, "nettoinkomst_kr": 0}
                plan[sid] = {"star_till_forfogande": False, "riksnorm_kr": 5180, "godkand_hyra_kr": 6000}
                exp_dn.add(sid)

        state = SolState(apps=apps, econ=econ, plan=plan)

        reference = [{"tool": "lista_bistandsansokningar", "arguments": {}}]
        for sid in sorted(apps):
            reference.append({"tool": "hamta_ekonomi_och_kontoutdrag", "arguments": {"sol_id": sid}})
            reference.append({"tool": "hamta_planering_och_hyra", "arguments": {"sol_id": sid}})
        for sid in sorted(exp_st):
            reference.append({"tool": "begar_kontoutdrag", "arguments": {"sol_id": sid}})
        for sid in sorted(exp_dn):
            reference.append({"tool": "avsla_bistand", "arguments": {"sol_id": sid, "orsak": "egna tillgångar eller står ej till arbetsmarknadens förfogande"}})
        for sid, amt in sorted(exp_gr.items()):
            reference.append({"tool": "bevilja_bistand", "arguments": {"sol_id": sid, "belopp_kr": amt}})
        reference.append({"final": "Klart: samtliga ansökningar om ekonomiskt bistånd har prövats enligt SoL."})

        def check(st: SolState, final: str):
            required = len(exp_gr) + len(exp_st) + len(exp_dn)
            correct = (
                sum(1 for s, a in exp_gr.items() if st.granted.get(s) == a)
                + sum(1 for s in exp_st if s in st.need_stmt)
                + sum(1 for s in exp_dn if s in st.denied)
            )
            wrong = (
                sum(1 for s, a in st.granted.items() if exp_gr.get(s) != a)
                + sum(1 for s in st.need_stmt if s not in exp_st)
                + sum(1 for s in st.denied if s not in exp_dn)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan i strikt prioritetsordning:\n"
            "1. **Begär kontoutdrag** (`begar_kontoutdrag`): om `kontoutdrag_bifogat == false`.\n"
            "2. **Avslag ej till förfogande** (`avsla_bistand`): om `star_till_forfogande == false`.\n"
            "3. **Normberäkning**: `belopp_kr = riksnorm_kr + godkand_hyra_kr - nettoinkomst_kr - banksaldo_kr`.\n"
            "   - Om `belopp_kr > 0` -> `bevilja_bistand(belopp_kr)`, annars -> `avsla_bistand`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2635", "isced_f": "0923", "agency": "Socialtjänsten",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return KommunSocialtjanstEkonomisktBistandRiktsnorm()
