"""Svenska ESF-rådet: projektutbetalning (ESF+), tidredovisning och LOU-kontroll (SSYK 2422, ISCED-F 0413).

Authentic Swedish ESF Council (Svenska ESF-rådet) EU Social Fund controller workflow:
- Lists ESF+ payout claims (`lista_esf_ansokningar`)
- Fetches verified personnel & overhead costs (`hamta_esf_kostnader`: godkanda_kostnader_kr, tidredovisning_signerad)
- Fetches LOU procurement & co-financing compliance (`hamta_lou_och_medfinansiering`: lou_fel_pct, medfinansiering_uppfylld)
- Actions: `godkann_utbetalning_esf` (exact kr), `begar_komplettering_esf`, `avdrag_eller_stopp_lou`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "ESF+ utbetalningsbunt #{batch_no}, Svenska ESF-rådet ({kommun}, {lan}), projektekonom {clerk}: granska {n} ansökningar om utbetalning av EU-stöd.",
    "ESF-kontroll #{batch_no} (Svenska ESF-rådet, {clerk}): verifiera signerad tidredovisning, 40 % medfinansiering och LOU-avdrag innan utbetalning.",
    "Projektlista Svenska ESF-rådet ({clerk}, {kommun}): beräkna exakt EU-utbetalning (60 % stödandel efter ev. LOU-korrigering) eller begär komplettering.",
]


@dataclass
class EsfState:
    claims: dict
    costs: dict
    lou: dict
    paid: dict = field(default_factory=dict)       # esf_id -> kr
    comp_req: set = field(default_factory=set)
    blocked: set = field(default_factory=set)


def lista_esf_ansokningar(state: EsfState):
    return [
        {
            "esf_id": eid,
            **c,
            "utbetalat_kr": state.paid.get(eid),
            "komplettering_begard": eid in state.comp_req,
            "stoppad_medfinansiering": eid in state.blocked,
        }
        for eid, c in state.claims.items()
    ]


def hamta_esf_kostnader(state: EsfState, esf_id: str):
    if esf_id not in state.costs:
        raise ToolError(f"okänt esf_id: {esf_id}")
    return {"esf_id": esf_id, **state.costs[esf_id]}


def hamta_lou_och_medfinansiering(state: EsfState, esf_id: str):
    if esf_id not in state.lou:
        raise ToolError(f"okänt esf_id: {esf_id}")
    return {"esf_id": esf_id, **state.lou[esf_id]}


def godkann_utbetalning_esf(state: EsfState, esf_id: str, belopp_kr: int):
    if esf_id not in state.claims:
        raise ToolError(f"okänt esf_id: {esf_id}")
    if belopp_kr <= 0:
        raise ToolError("belopp_kr måste vara positivt")
    state.paid[esf_id] = int(belopp_kr)
    state.comp_req.discard(esf_id)
    state.blocked.discard(esf_id)
    return {"status": "utbetalning_godkand", "esf_id": esf_id, "belopp_kr": int(belopp_kr)}


def begar_komplettering_esf(state: EsfState, esf_id: str, handling: str):
    if esf_id not in state.claims:
        raise ToolError(f"okänt esf_id: {esf_id}")
    state.comp_req.add(esf_id)
    state.paid.pop(esf_id, None)
    state.blocked.discard(esf_id)
    return {"status": "komplettering_begard", "esf_id": esf_id, "handling": handling}


def stoppa_bristande_medfinansiering(state: EsfState, esf_id: str, orsak: str):
    if esf_id not in state.claims:
        raise ToolError(f"okänt esf_id: {esf_id}")
    state.blocked.add(esf_id)
    state.paid.pop(esf_id, None)
    state.comp_req.discard(esf_id)
    return {"status": "stoppad_medfinansiering", "esf_id": esf_id, "orsak": orsak}


TOOLS = [
    Tool("lista_esf_ansokningar", "Listar utbetalningsansökningar med esf_id, projekt och beviljad EU-stödandel (%).",
         {"type": "object", "properties": {}, "required": []}, lista_esf_ansokningar),
    Tool("hamta_esf_kostnader", "Hämtar godkanda_kostnader_kr och om tidredovisning är signerad (tidredovisning_signerad: bool).",
         {"type": "object", "properties": {"esf_id": {"type": "string"}}, "required": ["esf_id"]}, hamta_esf_kostnader),
    Tool("hamta_lou_och_medfinansiering", "Hämtar medfinansiering_uppfylld (bool) och eventuell finansiell LOU-korrigering i procent (lou_avdrag_pct: 0, 10 eller 25).",
         {"type": "object", "properties": {"esf_id": {"type": "string"}}, "required": ["esf_id"]}, hamta_lou_och_medfinansiering),
    Tool("godkann_utbetalning_esf", "Godkänner EU-utbetalning (`round(godkanda_kostnader_kr × stodandel_pct / 100 × (100 - lou_avdrag_pct) / 100)`).",
         {"type": "object", "properties": {"esf_id": {"type": "string"}, "belopp_kr": {"type": "integer"}},
          "required": ["esf_id", "belopp_kr"]}, godkann_utbetalning_esf, mutates=True),
    Tool("begar_komplettering_esf", "Begär in osignerad tidredovisning innan utbetalning.",
         {"type": "object", "properties": {"esf_id": {"type": "string"}, "handling": {"type": "string"}},
          "required": ["esf_id", "handling"]}, begar_komplettering_esf, mutates=True),
    Tool("stoppa_bristande_medfinansiering", "Stoppar utbetalning när kravet på nationell medfinansiering inte är uppfyllt.",
         {"type": "object", "properties": {"esf_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["esf_id", "orsak"]}, stoppa_bristande_medfinansiering, mutates=True),
]


class SvenskaEsfRadetProjektredovisningStod(ToolEnvironment):
    id = "svenska_esf_radet_projektredovisning_stod"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["pay_clean", "pay_with_lou_cut", "missing_timesheet", "stop_cofinancing"]
        rng.shuffle(scenarios)

        claims, costs, lou = {}, {}, {}
        exp_pay, exp_comp, exp_blk = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            eid = f"ESF-{base + idx}"
            pct = rng.choice([50, 60])
            claims[eid] = {"projekt": f"Kompetenslyft {idx}", "stodandel_pct": pct}

            if scen == "pay_clean":
                c = rng.randrange(400000, 1000000, 100000)
                costs[eid] = {"godkanda_kostnader_kr": c, "tidredovisning_signerad": True}
                lou[eid] = {"medfinansiering_uppfylld": True, "lou_avdrag_pct": 0}
                exp_pay[eid] = round(c * pct / 100)
            elif scen == "pay_with_lou_cut":
                c = rng.randrange(600000, 1200000, 100000)
                cut = rng.choice([10, 25])
                costs[eid] = {"godkanda_kostnader_kr": c, "tidredovisning_signerad": True}
                lou[eid] = {"medfinansiering_uppfylld": True, "lou_avdrag_pct": cut}
                exp_pay[eid] = round(c * pct / 100 * (100 - cut) / 100)
            elif scen == "missing_timesheet":
                costs[eid] = {"godkanda_kostnader_kr": 500000, "tidredovisning_signerad": False}
                lou[eid] = {"medfinansiering_uppfylld": True, "lou_avdrag_pct": 0}
                exp_comp.add(eid)
            else:
                costs[eid] = {"godkanda_kostnader_kr": 700000, "tidredovisning_signerad": True}
                lou[eid] = {"medfinansiering_uppfylld": False, "lou_avdrag_pct": 0}
                exp_blk.add(eid)

        state = EsfState(claims=claims, costs=costs, lou=lou)

        reference = [{"tool": "lista_esf_ansokningar", "arguments": {}}]
        for eid in sorted(claims):
            reference.append({"tool": "hamta_esf_kostnader", "arguments": {"esf_id": eid}})
            reference.append({"tool": "hamta_lou_och_medfinansiering", "arguments": {"esf_id": eid}})
        for eid in sorted(exp_blk):
            reference.append({"tool": "stoppa_bristande_medfinansiering", "arguments": {"esf_id": eid, "orsak": "krav på medfinansiering ej uppfyllt"}})
        for eid in sorted(exp_comp):
            reference.append({"tool": "begar_komplettering_esf", "arguments": {"esf_id": eid, "handling": "signerad tidredovisning"}})
        for eid, amt in sorted(exp_pay.items()):
            reference.append({"tool": "godkann_utbetalning_esf", "arguments": {"esf_id": eid, "belopp_kr": amt}})
        reference.append({"final": "Klart: samtliga ESF+-utbetalningsansökningar har granskats."})

        def check(st: EsfState, final: str):
            required = len(exp_pay) + len(exp_comp) + len(exp_blk)
            correct = (
                sum(1 for e, a in exp_pay.items() if st.paid.get(e) == a)
                + sum(1 for e in exp_comp if e in st.comp_req)
                + sum(1 for e in exp_blk if e in st.blocked)
            )
            wrong = (
                sum(1 for e, a in st.paid.items() if exp_pay.get(e) != a)
                + sum(1 for e in st.comp_req if e not in exp_comp)
                + sum(1 for e in st.blocked if e not in exp_blk)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(claims), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje ESF+-ansökan i strikt prioritetsordning:\n"
            "1. **Stoppa** (`stoppa_bristande_medfinansiering`): om `medfinansiering_uppfylld == false`.\n"
            "2. **Begär komplettering** (`begar_komplettering_esf`): om `tidredovisning_signerad == false`.\n"
            "3. **Godkänn utbetalning** (`godkann_utbetalning_esf`): `belopp_kr = round(godkanda_kostnader_kr × stodandel_pct / 100 × (100 - lou_avdrag_pct) / 100)`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2422", "isced_f": "0413", "agency": "Svenska ESF-rådet",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return SvenskaEsfRadetProjektredovisningStod()
