"""Utläggsattest enligt svensk rese- och utläggspolicy (SSYK 1120, ISCED-F 0413).

Grounded in `task_catalogue` blueprint `1120-09` (Verkställande direktörer m.fl., 232 SCB
personas: "Utför löpande administrativt arbete såsom godkännande av utgifter")
+ `naiss-se/swedish-personas-v3`.

Multi-turn ToolEnvironment: the CEO/manager inspects employee expense claims and approves
(`godkann_utlagg`) or rejects (`avsla_utlagg`) each claim strictly per company policy:
- receipt required (`kvitto_bifogat == True`),
- no alcohol (`innehaller_alkohol == False`),
- hotel cap <= 2 200 kr/night, meal cap <= 500 kr, taxi/train <= 1 800 kr.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona, sample_personas

CAPS = {"hotell": 220000, "maltid": 50000, "resa": 180000}


@dataclass
class ExpenseState:
    claims: dict
    approved: set = field(default_factory=set)
    rejected: set = field(default_factory=set)


def lista_utlagg(state: ExpenseState):
    return [
        {
            "utlagg_id": cid,
            "anstalld": c["anstalld"],
            "kategori": c["kategori"],
            "belopp": fmt.money(c["belopp_ore"]),
            "kvitto_bifogat": c["kvitto"],
            "innehaller_alkohol": c["alkohol"],
            "status": "godkant" if cid in state.approved else "avslaget" if cid in state.rejected else "vantar",
        }
        for cid, c in state.claims.items()
    ]


def godkann_utlagg(state: ExpenseState, utlagg_id: str):
    if utlagg_id not in state.claims:
        raise ToolError(f"utlägg {utlagg_id} finns inte")
    state.rejected.discard(utlagg_id)
    state.approved.add(utlagg_id)
    return {"status": "godkant", "utlagg_id": utlagg_id}


def avsla_utlagg(state: ExpenseState, utlagg_id: str, orsak: str):
    if utlagg_id not in state.claims:
        raise ToolError(f"utlägg {utlagg_id} finns inte")
    state.approved.discard(utlagg_id)
    state.rejected.add(utlagg_id)
    return {"status": "avslaget", "utlagg_id": utlagg_id}


TOOLS = [
    Tool("lista_utlagg", "Listar anställdas utläggsrapporter som väntar på attest.",
         {"type": "object", "properties": {}, "required": []}, lista_utlagg),
    Tool("godkann_utlagg", "Attesterar och godkänner ett policyenligt utlägg.",
         {"type": "object", "properties": {"utlagg_id": {"type": "string"}}, "required": ["utlagg_id"]},
         godkann_utlagg, mutates=True),
    Tool("avsla_utlagg", "Avslår ett utlägg som bryter mot utläggspolicyn.",
         {"type": "object", "properties": {"utlagg_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["utlagg_id", "orsak"]}, avsla_utlagg, mutates=True),
]


class VdUtlaggAttest(ToolEnvironment):
    id = "vd_utlagg_attest"

    def generate(self, rng):
        ceo = sample_persona(rng, split=self._split, employed_only=True)
        n_claims = rng.randint(4, 5)
        staff = sample_personas(rng, n_claims, split=self._split, exclude_uuids={ceo.uuid})

        scens = ["ok", "ok", "no_receipt", "over_cap", "alcohol"][:n_claims]
        rng.shuffle(scens)

        claims, exp_ok, exp_rej = {}, set(), set()
        base = rng.randint(200, 700)
        for idx, (emp, sc) in enumerate(zip(staff, scens), 1):
            cid = f"UTL-{base + idx}"
            cat = rng.choice(list(CAPS))
            cap = CAPS[cat]
            kvitto, alk = True, False
            if sc == "ok":
                amt = cap - rng.randint(50, 250) * 100
                exp_ok.add(cid)
            elif sc == "no_receipt":
                amt = cap - 10000
                kvitto = False
                exp_rej.add(cid)
            elif sc == "over_cap":
                amt = cap + rng.randint(150, 800) * 100
                exp_rej.add(cid)
            else:
                amt = cap - 10000
                alk = True
                exp_rej.add(cid)
            claims[cid] = {"anstalld": emp.name, "kategori": cat, "belopp_ore": amt, "kvitto": kvitto, "alkohol": alk}

        state = ExpenseState(claims=claims)
        reference = [{"tool": "lista_utlagg", "arguments": {}}]
        for cid in sorted(exp_ok):
            reference.append({"tool": "godkann_utlagg", "arguments": {"utlagg_id": cid}})
        for cid in sorted(exp_rej):
            reference.append({"tool": "avsla_utlagg", "arguments": {"utlagg_id": cid, "orsak": "Policybrott"}})
        reference.append({"final": "Klart: alla utlägg är granskade och attesterade enligt policyn."})

        def check(st: ExpenseState, final: str):
            required = len(claims)
            correct = sum(1 for cid in exp_ok if cid in st.approved) + sum(1 for cid in exp_rej if cid in st.rejected)
            wrong = sum(1 for cid in st.approved if cid not in exp_ok) + sum(1 for cid in st.rejected if cid not in exp_rej)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som VD/chef ({ceo.name}) i {ceo.kommun} ({ceo.lan}) och attesterar anställdas utlägg.\n"
            "Godkänn (`godkann_utlagg`) ett utlägg OM OCH ENDAST OM samtliga krav uppfylls:\n"
            "1. `kvitto_bifogat == true`,\n"
            "2. `innehaller_alkohol == false`, OCH\n"
            "3. beloppet överstiger inte kategorins maxgräns (`hotell <= 2 200,00 kr`, `maltid <= 500,00 kr`, `resa <= 1 800,00 kr`).\n"
            "För alla utlägg som bryter mot något krav: anropa `avsla_utlagg`. Avsluta med ett kort meddelande utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=6 + 2 * n_claims,
            meta={"ssyk_code": "1120", "isced_f": "0413", "task_catalogue_id": "1120-09",
                  "persona_uuids": [ceo.uuid, *(p.uuid for p in staff)]},
        )


def create():
    return VdUtlaggAttest()
