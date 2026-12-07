"""Tillväxtverket: regionalt företagsstöd (ERUF), de minimis-tak och stödutbetalning (SSYK 2422, ISCED-F 0413).

Authentic Swedish Agency for Economic and Regional Growth (Tillväxtverket) grant workflow:
- Lists grant payout claims (`lista_utbetalningsansokningar`)
- Fetches invoice verification (`hamta_kostnadsgranskning`: eligible costs exkl. moms, paid receipts)
- Fetches 3-year de minimis aid register (`hamta_de_minimis`: max 3 300 000 kr)
- Actions: `besluta_utbetalning`, `begar_komplettering`, `avsla_de_minimis`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "ERUF-utbetalningsbunt #{batch_no}, Tillväxtverket ({kommun}, {lan}), handläggare {clerk}: granska {n} ansökningar om utbetalning av företagsstöd.",
    "Stödgranskning #{batch_no} (Tillväxtverket, {clerk}): verifiera stödberättigande kostnader, betalda fakturor och EU:s de minimis-tak (3 300 000 kr).",
    "Handläggningslista Tillväxtverket ({clerk}, {kommun}): beräkna exakt utbetalning efter stödandel, begär betalningsbevis eller avslå vid överskridet de minimis-tak.",
]

DE_MINIMIS_CAP_KR = 3300000


@dataclass
class TvState:
    claims: dict
    costs: dict
    deminimis: dict
    paid: dict = field(default_factory=dict)       # ans_id -> kr
    comp_req: set = field(default_factory=set)
    denied_cap: set = field(default_factory=set)


def lista_utbetalningsansokningar(state: TvState):
    return [
        {
            "ans_id": aid,
            **c,
            "utbetalat_kr": state.paid.get(aid),
            "komplettering_begard": aid in state.comp_req,
            "avslag_de_minimis": aid in state.denied_cap,
        }
        for aid, c in state.claims.items()
    ]


def hamta_kostnadsgranskning(state: TvState, ans_id: str):
    if ans_id not in state.costs:
        raise ToolError(f"okänt ans_id: {ans_id}")
    return {"ans_id": ans_id, **state.costs[ans_id]}


def hamta_de_minimis(state: TvState, org_id: str):
    if org_id not in state.deminimis:
        raise ToolError(f"okänt org_id: {org_id}")
    return {"org_id": org_id, **state.deminimis[org_id]}


def besluta_utbetalning(state: TvState, ans_id: str, belopp_kr: int):
    if ans_id not in state.claims:
        raise ToolError(f"okänt ans_id: {ans_id}")
    if belopp_kr <= 0:
        raise ToolError("belopp_kr måste vara positivt")
    state.paid[ans_id] = int(belopp_kr)
    state.comp_req.discard(ans_id)
    state.denied_cap.discard(ans_id)
    return {"status": "utbetalning_beslutad", "ans_id": ans_id, "belopp_kr": int(belopp_kr)}


def begar_komplettering(state: TvState, ans_id: str, handling: str):
    if ans_id not in state.claims:
        raise ToolError(f"okänt ans_id: {ans_id}")
    state.comp_req.add(ans_id)
    state.paid.pop(ans_id, None)
    state.denied_cap.discard(ans_id)
    return {"status": "komplettering_begard", "ans_id": ans_id, "handling": handling}


def avsla_de_minimis(state: TvState, ans_id: str, orsak: str):
    if ans_id not in state.claims:
        raise ToolError(f"okänt ans_id: {ans_id}")
    state.denied_cap.add(ans_id)
    state.paid.pop(ans_id, None)
    state.comp_req.discard(ans_id)
    return {"status": "avslag_de_minimis", "ans_id": ans_id, "orsak": orsak}


TOOLS = [
    Tool("lista_utbetalningsansokningar", "Listar ansökningar om utbetalning med ans_id, org_id, beviljad stödandel (%) och begärt kostnadsunderlag.",
         {"type": "object", "properties": {}, "required": []}, lista_utbetalningsansokningar),
    Tool("hamta_kostnadsgranskning", "Hämtar godkända stödberättigande kostnader (kr, exkl. ej godkända poster) och om betalningsbevis finns.",
         {"type": "object", "properties": {"ans_id": {"type": "string"}}, "required": ["ans_id"]}, hamta_kostnadsgranskning),
    Tool("hamta_de_minimis", "Hämtar företagets tidigare beviljade de minimis-stöd under senaste 3 åren (kr; max tak 3 300 000 kr).",
         {"type": "object", "properties": {"org_id": {"type": "string"}}, "required": ["org_id"]}, hamta_de_minimis),
    Tool("besluta_utbetalning", "Beslutar exakt utbetalning (kr = round(godkanda_kostnader_kr * stodandel_pct / 100)).",
         {"type": "object", "properties": {"ans_id": {"type": "string"}, "belopp_kr": {"type": "integer"}},
          "required": ["ans_id", "belopp_kr"]}, besluta_utbetalning, mutates=True),
    Tool("begar_komplettering", "Begär in saknade betalningsbevis (kontoutdrag) innan utbetalning kan göras.",
         {"type": "object", "properties": {"ans_id": {"type": "string"}, "handling": {"type": "string"}},
          "required": ["ans_id", "handling"]}, begar_komplettering, mutates=True),
    Tool("avsla_de_minimis", "Avslår utbetalning när tidigare_de_minimis_kr + beraknat_stod_kr > 3 300 000 kr.",
         {"type": "object", "properties": {"ans_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["ans_id", "orsak"]}, avsla_de_minimis, mutates=True),
]


class TillvaxtverketForetagsstodUtbetalning(ToolEnvironment):
    id = "tillvaxtverket_foretagsstod_utbetalning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["pay_full", "pay_reduced_eligible", "missing_receipt", "exceeds_deminimis"]
        rng.shuffle(scenarios)

        claims, costs, deminimis = {}, {}, {}
        exp_pay, exp_comp, exp_deny = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"TV-{base + idx}"
            oid = f"FTG-{base + idx}"
            pct = rng.choice([40, 50])

            if scen == "pay_full":
                elig = rng.randrange(400000, 900000, 100000)
                claims[aid] = {"org_id": oid, "stodandel_pct": pct, "yrkade_kostnader_kr": elig}
                costs[aid] = {"godkanda_kostnader_kr": elig, "betalningsbevis_ok": True}
                deminimis[oid] = {"tidigare_de_minimis_kr": rng.randrange(200000, 1200000, 200000)}
                exp_pay[aid] = round(elig * pct / 100)
            elif scen == "pay_reduced_eligible":
                claimed = rng.randrange(600000, 1200000, 100000)
                elig = claimed - rng.choice([100000, 150000, 200000])
                claims[aid] = {"org_id": oid, "stodandel_pct": pct, "yrkade_kostnader_kr": claimed}
                costs[aid] = {"godkanda_kostnader_kr": elig, "betalningsbevis_ok": True}
                deminimis[oid] = {"tidigare_de_minimis_kr": 500000}
                exp_pay[aid] = round(elig * pct / 100)
            elif scen == "missing_receipt":
                elig = rng.randrange(400000, 800000, 100000)
                claims[aid] = {"org_id": oid, "stodandel_pct": pct, "yrkade_kostnader_kr": elig}
                costs[aid] = {"godkanda_kostnader_kr": elig, "betalningsbevis_ok": False}
                deminimis[oid] = {"tidigare_de_minimis_kr": 400000}
                exp_comp.add(aid)
            else:
                elig = rng.randrange(800000, 1400000, 100000)
                claims[aid] = {"org_id": oid, "stodandel_pct": 50, "yrkade_kostnader_kr": elig}
                costs[aid] = {"godkanda_kostnader_kr": elig, "betalningsbevis_ok": True}
                deminimis[oid] = {"tidigare_de_minimis_kr": 3100000}
                exp_deny.add(aid)

        state = TvState(claims=claims, costs=costs, deminimis=deminimis)

        reference = [{"tool": "lista_utbetalningsansokningar", "arguments": {}}]
        for aid in sorted(claims):
            oid = claims[aid]["org_id"]
            reference.append({"tool": "hamta_kostnadsgranskning", "arguments": {"ans_id": aid}})
            reference.append({"tool": "hamta_de_minimis", "arguments": {"org_id": oid}})
        for aid in sorted(exp_comp):
            reference.append({"tool": "begar_komplettering", "arguments": {"ans_id": aid, "handling": "kontoutdrag/betalningsbevis"}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_de_minimis", "arguments": {"ans_id": aid, "orsak": "överskrider de minimis-tak 3 300 000 kr"}})
        for aid, amt in sorted(exp_pay.items()):
            reference.append({"tool": "besluta_utbetalning", "arguments": {"ans_id": aid, "belopp_kr": amt}})
        reference.append({"final": "Klart: samtliga företagsstödsutbetalningar hos Tillväxtverket har handlagts."})

        def check(st: TvState, final: str):
            required = len(exp_pay) + len(exp_comp) + len(exp_deny)
            correct = (
                sum(1 for a, m in exp_pay.items() if st.paid.get(a) == m)
                + sum(1 for a in exp_comp if a in st.comp_req)
                + sum(1 for a in exp_deny if a in st.denied_cap)
            )
            wrong = (
                sum(1 for a, m in st.paid.items() if exp_pay.get(a) != m)
                + sum(1 for a in st.comp_req if a not in exp_comp)
                + sum(1 for a in st.denied_cap if a not in exp_deny)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(claims), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje ansökan i prioritetsordning:\n"
            "1. **Begär komplettering** (`begar_komplettering`): om `betalningsbevis_ok == false`.\n"
            "2. **Beräkna stöd**: `stod_kr = round(godkanda_kostnader_kr × stodandel_pct / 100)` (utgå alltid från `godkanda_kostnader_kr`, ej yrkade).\n"
            "3. **Kontrollera de minimis-tak**: om `tidigare_de_minimis_kr + stod_kr > 3300000` -> `avsla_de_minimis`, annars -> `besluta_utbetalning(stod_kr)`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2422", "isced_f": "0413", "agency": "Tillväxtverket",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return TillvaxtverketForetagsstodUtbetalning()
