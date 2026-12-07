"""Försäkringsbolag: skadereglering hemförsäkring, åldersavdrag, självrisk och polisanmälan (SSYK 3321, ISCED-F 0412).

Authentic Swedish insurance claims-adjuster workflow (Försäkringsavtalslagen — FAL):
- Lists home-insurance claims (`lista_skadeanmalningar`)
- Checks policy status & deductible (`hamta_forsakringsbrev`: aktiv_forsakring, sjalvrisk_kr = 1500, allrisk_ingår)
- Checks claim documentation & depreciation (`hamta_skadeunderlag`: polisanmalan_finns for stöld, aldersavdrag_pct)
- Actions: `betala_ut_ersattning`, `begar_polisanmalan`, `avsla_skada`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Skadekön #{batch_no} ({kommun}, {lan}), skadereglerare {clerk}: reglera {n} hemförsäkringsskador med åldersavdrag, självrisk och polisanmälanskrav.",
    "Hemförsäkring skadereglering #{batch_no} ({clerk}): kontrollera betald försäkring, allrisktillägg, polisanmälan vid stöld och beräkna nettoersättning (kr).",
    "Skadelista #{batch_no} ({clerk}, {kommun}): betala ut exakt ersättning efter åldersavdrag och självrisk, begär polisanmälan eller avslå ej täckt skada.",
]


@dataclass
class ForsakringState:
    claims: dict
    policies: dict
    docs: dict
    paid: dict = field(default_factory=dict)       # skada_id -> kr
    need_police: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_skadeanmalningar(state: ForsakringState):
    return [
        {
            "skada_id": sid,
            **c,
            "utbetald_kr": state.paid.get(sid),
            "polisanmalan_begard": sid in state.need_police,
            "avslag": sid in state.denied,
        }
        for sid, c in state.claims.items()
    ]


def hamta_forsakringsbrev(state: ForsakringState, kund_id: str):
    if kund_id not in state.policies:
        raise ToolError(f"okänt kund_id: {kund_id}")
    return {"kund_id": kund_id, **state.policies[kund_id]}


def hamta_skadeunderlag(state: ForsakringState, skada_id: str):
    if skada_id not in state.docs:
        raise ToolError(f"okänt skada_id: {skada_id}")
    return {"skada_id": skada_id, **state.docs[skada_id]}


def betala_ut_ersattning(state: ForsakringState, skada_id: str, belopp_kr: int):
    if skada_id not in state.claims:
        raise ToolError(f"okänt skada_id: {skada_id}")
    if belopp_kr <= 0:
        raise ToolError("belopp_kr måste vara positivt")
    state.paid[skada_id] = int(belopp_kr)
    state.need_police.discard(skada_id)
    state.denied.discard(skada_id)
    return {"status": "utbetald", "skada_id": skada_id, "belopp_kr": int(belopp_kr)}


def begar_polisanmalan(state: ForsakringState, skada_id: str):
    if skada_id not in state.claims:
        raise ToolError(f"okänt skada_id: {skada_id}")
    state.need_police.add(skada_id)
    state.paid.pop(skada_id, None)
    state.denied.discard(skada_id)
    return {"status": "polisanmalan_begard", "skada_id": skada_id}


def avsla_skada(state: ForsakringState, skada_id: str, orsak: str):
    if skada_id not in state.claims:
        raise ToolError(f"okänt skada_id: {skada_id}")
    state.denied.add(skada_id)
    state.paid.pop(skada_id, None)
    state.need_police.discard(skada_id)
    return {"status": "avslag", "skada_id": skada_id, "orsak": orsak}


TOOLS = [
    Tool("lista_skadeanmalningar", "Listar skadeanmälningar med skada_id, kund_id, skadetyp ('stold', 'allrisk', 'vatten') och nypris (nypris_kr).",
         {"type": "object", "properties": {}, "required": []}, lista_skadeanmalningar),
    Tool("hamta_forsakringsbrev", "Hämtar aktiv_forsakring (bool), allrisk_ingar (bool) och sjalvrisk_kr (int).",
         {"type": "object", "properties": {"kund_id": {"type": "string"}}, "required": ["kund_id"]}, hamta_forsakringsbrev),
    Tool("hamta_skadeunderlag", "Hämtar åldersavdrag i procent (aldersavdrag_pct) och om polisanmälan är bifogad (polisanmalan_bifogad: bool).",
         {"type": "object", "properties": {"skada_id": {"type": "string"}}, "required": ["skada_id"]}, hamta_skadeunderlag),
    Tool("betala_ut_ersattning", "Betalar ut nettoersättning (`round(nypris_kr * (100 - aldersavdrag_pct) / 100) - sjalvrisk_kr`).",
         {"type": "object", "properties": {"skada_id": {"type": "string"}, "belopp_kr": {"type": "integer"}},
          "required": ["skada_id", "belopp_kr"]}, betala_ut_ersattning, mutates=True),
    Tool("begar_polisanmalan", "Begär in polisanmälan innan stöldskada kan ersättas.",
         {"type": "object", "properties": {"skada_id": {"type": "string"}}, "required": ["skada_id"]}, begar_polisanmalan, mutates=True),
    Tool("avsla_skada", "Avslår skada vid inaktiv försäkring, saknat allrisktillägg eller när ersättning efter avdrag <= 0 kr.",
         {"type": "object", "properties": {"skada_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["skada_id", "orsak"]}, avsla_skada, mutates=True),
]


class ForsakringsbolagSkaderegleringHemforsakring(ToolEnvironment):
    id = "forsakringsbolag_skadereglering_hemforsakring"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["pay_theft_depreciated", "pay_allrisk", "missing_police_report", "deny_no_allrisk_or_inactive"]
        rng.shuffle(scenarios)

        claims, policies, docs = {}, {}, {}
        exp_pay, exp_pol, exp_den = {}, set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            sid = f"SKD-{base + idx}"
            kid = f"KND-{base + idx}"
            cust = sample_persona(rng, split=self._split)
            uuids.append(cust.uuid)
            ded = 1500

            if scen == "pay_theft_depreciated":
                ny = rng.randrange(8000, 20000, 2000)
                dep = rng.choice([20, 30, 40])
                net = round(ny * (100 - dep) / 100) - ded
                claims[sid] = {"kund_id": kid, "kund": cust.name, "skadetyp": "stold", "nypris_kr": ny}
                policies[kid] = {"aktiv_forsakring": True, "allrisk_ingar": False, "sjalvrisk_kr": ded}
                docs[sid] = {"aldersavdrag_pct": dep, "polisanmalan_bifogad": True}
                exp_pay[sid] = net
            elif scen == "pay_allrisk":
                ny = rng.randrange(6000, 14000, 2000)
                dep = rng.choice([10, 20])
                net = round(ny * (100 - dep) / 100) - ded
                claims[sid] = {"kund_id": kid, "kund": cust.name, "skadetyp": "allrisk", "nypris_kr": ny}
                policies[kid] = {"aktiv_forsakring": True, "allrisk_ingar": True, "sjalvrisk_kr": ded}
                docs[sid] = {"aldersavdrag_pct": dep, "polisanmalan_bifogad": False}
                exp_pay[sid] = net
            elif scen == "missing_police_report":
                claims[sid] = {"kund_id": kid, "kund": cust.name, "skadetyp": "stold", "nypris_kr": 12000}
                policies[kid] = {"aktiv_forsakring": True, "allrisk_ingar": True, "sjalvrisk_kr": ded}
                docs[sid] = {"aldersavdrag_pct": 20, "polisanmalan_bifogad": False}
                exp_pol.add(sid)
            else:
                claims[sid] = {"kund_id": kid, "kund": cust.name, "skadetyp": "allrisk", "nypris_kr": 9000}
                policies[kid] = {"aktiv_forsakring": True, "allrisk_ingar": False, "sjalvrisk_kr": ded}
                docs[sid] = {"aldersavdrag_pct": 10, "polisanmalan_bifogad": False}
                exp_den.add(sid)

        state = ForsakringState(claims=claims, policies=policies, docs=docs)

        reference = [{"tool": "lista_skadeanmalningar", "arguments": {}}]
        for sid in sorted(claims):
            kid = claims[sid]["kund_id"]
            reference.append({"tool": "hamta_forsakringsbrev", "arguments": {"kund_id": kid}})
            reference.append({"tool": "hamta_skadeunderlag", "arguments": {"skada_id": sid}})
        for sid in sorted(exp_den):
            reference.append({"tool": "avsla_skada", "arguments": {"skada_id": sid, "orsak": "ej täckt av försäkring (saknar allrisk eller inaktiv)"}})
        for sid in sorted(exp_pol):
            reference.append({"tool": "begar_polisanmalan", "arguments": {"skada_id": sid}})
        for sid, amt in sorted(exp_pay.items()):
            reference.append({"tool": "betala_ut_ersattning", "arguments": {"skada_id": sid, "belopp_kr": amt}})
        reference.append({"final": "Klart: samtliga hemförsäkringsskador har reglerats."})

        def check(st: ForsakringState, final: str):
            required = len(exp_pay) + len(exp_pol) + len(exp_den)
            correct = (
                sum(1 for s, a in exp_pay.items() if st.paid.get(s) == a)
                + sum(1 for s in exp_pol if s in st.need_police)
                + sum(1 for s in exp_den if s in st.denied)
            )
            wrong = (
                sum(1 for s, a in st.paid.items() if exp_pay.get(s) != a)
                + sum(1 for s in st.need_police if s not in exp_pol)
                + sum(1 for s in st.denied if s not in exp_den)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(claims), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Reglera varje skada i strikt prioritetsordning:\n"
            "1. **Avslag direkt** (`avsla_skada`): om `aktiv_forsakring == false` ELLER (`skadetyp == \"allrisk\"` och `allrisk_ingar == false`).\n"
            "2. **Begär polisanmälan** (`begar_polisanmalan`): om `skadetyp == \"stold\"` och `polisanmalan_bifogad == false`.\n"
            "3. **Beräkna nettoersättning**: `belopp_kr = round(nypris_kr × (100 - aldersavdrag_pct) / 100) - sjalvrisk_kr`.\n"
            "   - Om `belopp_kr > 0` -> `betala_ut_ersattning(belopp_kr)`, annars -> `avsla_skada`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3321", "isced_f": "0412", "agency": "Försäkringsbolag",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return ForsakringsbolagSkaderegleringHemforsakring()
