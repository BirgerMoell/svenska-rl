"""Fackförbund: medlemsärenden, 2-veckorsfrist för ogiltigförklaring (40 § LAS) och MBL-förhandling (SSYK 2619, ISCED-F 0421).

Authentic Swedish trade-union ombudsman workflow (LAS / MBL):
- Lists member dispute cases (`lista_medlemsarenden`)
- Checks union membership eligibility (`hamta_medlemskap`: karenstid >= 3 mån for legal representation!)
- Checks statutory deadline & dispute type (`hamta_tvist_detaljer`: typ 'uppsagning' / 'mbl_brott', dagar_sedan_uppsagning <= 14 -> 40 § LAS!)
- Actions: `pakalla_akut_las_ogiltighet`, `pakalla_mbl_tvisteforhandling`, `ge_radgivning_ej_rattshjalp`, `avskriv_preskriberad_las`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Ombudsmannakö Fackförbundet ({kommun}, {lan}), ombudsman {clerk}, bunt #{batch_no}: handlägg {n} medlemsärenden enligt LAS och MBL.",
    "Tvistebedömning #{batch_no} (Fackförbundet, {clerk}): kontrollera 3-månaders medlemskarens, 14-dagarsfristen för ogiltigförklaring (40 § LAS) och MBL-brott.",
    "Ärendelista Ombudsman ({clerk}, {kommun}): påkalla akut LAS-ogiltigförklaring, MBL-tvisteförhandling eller lämna rådgivning/avskrivning.",
]


@dataclass
class FackState:
    cases: dict
    members: dict
    details: dict
    las_urgent: set = field(default_factory=set)
    mbl_neg: set = field(default_factory=set)
    advice_only: set = field(default_factory=set)
    prescribed: set = field(default_factory=set)


def lista_medlemsarenden(state: FackState):
    return [
        {
            "fack_id": fid,
            **c,
            "akut_las_ogiltighet": fid in state.las_urgent,
            "mbl_tvisteforhandling": fid in state.mbl_neg,
            "endast_radgivning": fid in state.advice_only,
            "preskriberad_las": fid in state.prescribed,
        }
        for fid, c in state.cases.items()
    ]


def hamta_medlemskap(state: FackState, medlem_id: str):
    if medlem_id not in state.members:
        raise ToolError(f"okänt medlem_id: {medlem_id}")
    return {"medlem_id": medlem_id, **state.members[medlem_id]}


def hamta_tvist_detaljer(state: FackState, fack_id: str):
    if fack_id not in state.details:
        raise ToolError(f"okänt fack_id: {fack_id}")
    return {"fack_id": fack_id, **state.details[fack_id]}


def pakalla_akut_las_ogiltighet(state: FackState, fack_id: str):
    if fack_id not in state.cases:
        raise ToolError(f"okänt fack_id: {fack_id}")
    state.las_urgent.add(fack_id)
    state.mbl_neg.discard(fack_id)
    state.advice_only.discard(fack_id)
    state.prescribed.discard(fack_id)
    return {"status": "akut_las_ogiltighet", "fack_id": fack_id}


def pakalla_mbl_tvisteforhandling(state: FackState, fack_id: str):
    if fack_id not in state.cases:
        raise ToolError(f"okänt fack_id: {fack_id}")
    state.mbl_neg.add(fack_id)
    state.las_urgent.discard(fack_id)
    state.advice_only.discard(fack_id)
    state.prescribed.discard(fack_id)
    return {"status": "mbl_tvisteforhandling", "fack_id": fack_id}


def ge_radgivning_ej_rattshjalp(state: FackState, fack_id: str):
    if fack_id not in state.cases:
        raise ToolError(f"okänt fack_id: {fack_id}")
    state.advice_only.add(fack_id)
    state.las_urgent.discard(fack_id)
    state.mbl_neg.discard(fack_id)
    state.prescribed.discard(fack_id)
    return {"status": "endast_radgivning", "fack_id": fack_id}


def avskriv_preskriberad_las(state: FackState, fack_id: str):
    if fack_id not in state.cases:
        raise ToolError(f"okänt fack_id: {fack_id}")
    state.prescribed.add(fack_id)
    state.las_urgent.discard(fack_id)
    state.mbl_neg.discard(fack_id)
    state.advice_only.discard(fack_id)
    return {"status": "preskriberad_las", "fack_id": fack_id}


TOOLS = [
    Tool("lista_medlemsarenden", "Listar medlemsärenden med fack_id, medlem_id, medlem och tvisttyp ('uppsagning' eller 'mbl_brott').",
         {"type": "object", "properties": {}, "required": []}, lista_medlemsarenden),
    Tool("hamta_medlemskap", "Hämtar antal månader aktivt medlemskap (medlems_manader; minst 3 mån krävs för förhandlingshjälp).",
         {"type": "object", "properties": {"medlem_id": {"type": "string"}}, "required": ["medlem_id"]}, hamta_medlemskap),
    Tool("hamta_tvist_detaljer", "Hämtar antal dagar sedan uppsägningsbesked (dagar_sedan_besked; 40 § LAS frist = 14 dagar).",
         {"type": "object", "properties": {"fack_id": {"type": "string"}}, "required": ["fack_id"]}, hamta_tvist_detaljer),
    Tool("pakalla_akut_las_ogiltighet", "Underrättar arbetsgivaren om ogiltigförklaring enligt 40 § LAS inom 14 dagar.",
         {"type": "object", "properties": {"fack_id": {"type": "string"}}, "required": ["fack_id"]}, pakalla_akut_las_ogiltighet, mutates=True),
    Tool("pakalla_mbl_tvisteforhandling", "Påkallar lokal MBL-tvisteförhandling vid brott mot MBL/kollektivavtal.",
         {"type": "object", "properties": {"fack_id": {"type": "string"}}, "required": ["fack_id"]}, pakalla_mbl_tvisteforhandling, mutates=True),
    Tool("ge_radgivning_ej_rattshjalp", "Ger generell rådgivning men nekar förhandlings-/rättshjälp p.g.a. karens (< 3 mån medlemskap).",
         {"type": "object", "properties": {"fack_id": {"type": "string"}}, "required": ["fack_id"]}, ge_radgivning_ej_rattshjalp, mutates=True),
    Tool("avskriv_preskriberad_las", "Avskriver yrkande om ogiltigförklaring när 14-dagarsfristen i 40 § LAS har löpt ut.",
         {"type": "object", "properties": {"fack_id": {"type": "string"}}, "required": ["fack_id"]}, avskriv_preskriberad_las, mutates=True),
]


class FackforbundForhandlingMblTvist(ToolEnvironment):
    id = "fackforbund_forhandling_mbl_tvist"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["urgent_las", "mbl_dispute", "karens_advice", "expired_14d_las"]
        rng.shuffle(scenarios)

        cases, members, details = {}, {}, {}
        exp_las, exp_mbl, exp_adv, exp_pre = set(), set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            fid = f"FCK-{base + idx}"
            mid = f"MED-{base + idx}"
            mem = sample_persona(rng, split=self._split)
            uuids.append(mem.uuid)

            if scen == "urgent_las":
                cases[fid] = {"medlem_id": mid, "medlem": mem.name, "tvisttyp": "uppsagning"}
                members[mid] = {"medlems_manader": rng.randint(6, 48)}
                details[fid] = {"dagar_sedan_besked": rng.randint(2, 11)}
                exp_las.add(fid)
            elif scen == "mbl_dispute":
                cases[fid] = {"medlem_id": mid, "medlem": mem.name, "tvisttyp": "mbl_brott"}
                members[mid] = {"medlems_manader": rng.randint(4, 36)}
                details[fid] = {"dagar_sedan_besked": rng.randint(5, 25)}
                exp_mbl.add(fid)
            elif scen == "karens_advice":
                cases[fid] = {"medlem_id": mid, "medlem": mem.name, "tvisttyp": "uppsagning"}
                members[mid] = {"medlems_manader": rng.choice([0, 1, 2])}
                details[fid] = {"dagar_sedan_besked": 5}
                exp_adv.add(fid)
            else:
                cases[fid] = {"medlem_id": mid, "medlem": mem.name, "tvisttyp": "uppsagning"}
                members[mid] = {"medlems_manader": rng.randint(10, 60)}
                details[fid] = {"dagar_sedan_besked": rng.randint(16, 30)}
                exp_pre.add(fid)

        state = FackState(cases=cases, members=members, details=details)

        reference = [{"tool": "lista_medlemsarenden", "arguments": {}}]
        for fid in sorted(cases):
            mid = cases[fid]["medlem_id"]
            reference.append({"tool": "hamta_medlemskap", "arguments": {"medlem_id": mid}})
            reference.append({"tool": "hamta_tvist_detaljer", "arguments": {"fack_id": fid}})
        for fid in sorted(exp_adv):
            reference.append({"tool": "ge_radgivning_ej_rattshjalp", "arguments": {"fack_id": fid}})
        for fid in sorted(exp_pre):
            reference.append({"tool": "avskriv_preskriberad_las", "arguments": {"fack_id": fid}})
        for fid in sorted(exp_las):
            reference.append({"tool": "pakalla_akut_las_ogiltighet", "arguments": {"fack_id": fid}})
        for fid in sorted(exp_mbl):
            reference.append({"tool": "pakalla_mbl_tvisteforhandling", "arguments": {"fack_id": fid}})
        reference.append({"final": "Klart: samtliga medlemsärenden har handlagts enligt LAS och MBL."})

        def check(st: FackState, final: str):
            required = len(exp_las) + len(exp_mbl) + len(exp_adv) + len(exp_pre)
            correct = (
                sum(1 for f in exp_las if f in st.las_urgent)
                + sum(1 for f in exp_mbl if f in st.mbl_neg)
                + sum(1 for f in exp_adv if f in st.advice_only)
                + sum(1 for f in exp_pre if f in st.prescribed)
            )
            wrong = (
                sum(1 for f in st.las_urgent if f not in exp_las)
                + sum(1 for f in st.mbl_neg if f not in exp_mbl)
                + sum(1 for f in st.advice_only if f not in exp_adv)
                + sum(1 for f in st.prescribed if f not in exp_pre)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje medlemsärende i strikt prioritetsordning:\n"
            "1. **Karens (< 3 mån)** (`ge_radgivning_ej_rattshjalp`): om `medlems_manader < 3`.\n"
            "2. **Uppsägning (`tvisttyp == \"uppsagning\"`)**:\n"
            "   - Om `dagar_sedan_besked > 14` -> `avskriv_preskriberad_las`.\n"
            "   - Om `dagar_sedan_besked <= 14` -> `pakalla_akut_las_ogiltighet`.\n"
            "3. **MBL-brott (`tvisttyp == \"mbl_brott\"`)** -> `pakalla_mbl_tvisteforhandling`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2619", "isced_f": "0421", "agency": "Fackförbund",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return FackforbundForhandlingMblTvist()
