"""Riksrevisionen: årlig revision av statliga myndigheter, anslagsöverskridande och modifierad revisionsberättelse (SSYK 2411, ISCED-F 0411).

Authentic Swedish National Audit Office (Riksrevisionen) annual audit workflow:
- Lists audited Swedish government agencies (`lista_myndighetsrevisioner`)
- Fetches appropriation & accounting error check (`hamta_anslagsavstamning`: fel_pct > 1.0% materiality, overskridet_anslag_utan_medgivande)
- Fetches internal control & procurement audit (`hamta_intern_kontroll`: allvarlig_lou_brist)
- Actions: `ren_revisionsberattelse`, `modifierad_revisionsberattelse`, `revisionsrapport_intern_kontroll`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Årlig revision #{batch_no}, Riksrevisionen ({kommun}, {lan}), ansvarig revisor {clerk}: fastställ revisionsberättelse för {n} statliga myndigheter enligt lag (2002:1022).",
    "Revisionsbunt #{batch_no} (Riksrevisionen, {clerk}): granska anslagsredovisning, väsentliga fel (> 1,0 % av anslag) och intern kontroll.",
    "Granskningslista Riksrevisionen ({clerk}, {kommun}): lämna ren revisionsberättelse, modifierad revisionsberättelse (invändning) eller revisionsrapport.",
]


@dataclass
class RirState:
    agencies: dict
    budgets: dict
    controls: dict
    clean: set = field(default_factory=set)
    modified: set = field(default_factory=set)
    report: set = field(default_factory=set)


def lista_myndighetsrevisioner(state: RirState):
    return [
        {
            "rev_id": rid,
            **a,
            "ren_berattelse": rid in state.clean,
            "modifierad_berattelse": rid in state.modified,
            "revisionsrapport": rid in state.report,
        }
        for rid, a in state.agencies.items()
    ]


def hamta_anslagsavstamning(state: RirState, rev_id: str):
    if rev_id not in state.budgets:
        raise ToolError(f"okänt rev_id: {rev_id}")
    return {"rev_id": rev_id, **state.budgets[rev_id]}


def hamta_intern_kontroll(state: RirState, rev_id: str):
    if rev_id not in state.controls:
        raise ToolError(f"okänt rev_id: {rev_id}")
    return {"rev_id": rev_id, **state.controls[rev_id]}


def ren_revisionsberattelse(state: RirState, rev_id: str):
    if rev_id not in state.agencies:
        raise ToolError(f"okänt rev_id: {rev_id}")
    state.clean.add(rev_id)
    state.modified.discard(rev_id)
    state.report.discard(rev_id)
    return {"status": "ren_berattelse", "rev_id": rev_id}


def modifierad_revisionsberattelse(state: RirState, rev_id: str, orsak: str):
    if rev_id not in state.agencies:
        raise ToolError(f"okänt rev_id: {rev_id}")
    state.modified.add(rev_id)
    state.clean.discard(rev_id)
    state.report.discard(rev_id)
    return {"status": "modifierad_berattelse", "rev_id": rev_id, "orsak": orsak}


def revisionsrapport_intern_kontroll(state: RirState, rev_id: str, brist: str):
    if rev_id not in state.agencies:
        raise ToolError(f"okänt rev_id: {rev_id}")
    state.report.add(rev_id)
    state.clean.discard(rev_id)
    state.modified.discard(rev_id)
    return {"status": "revisionsrapport", "rev_id": rev_id, "brist": brist}


TOOLS = [
    Tool("lista_myndighetsrevisioner", "Listar myndigheter i årets revision med rev_id, myndighet och anslag (MSEK).",
         {"type": "object", "properties": {}, "required": []}, lista_myndighetsrevisioner),
    Tool("hamta_anslagsavstamning", "Hämtar felbelopp i årsredovisningen (fel_msek) och om anslag överskridits utan regeringens medgivande (overskridet_anslag: bool).",
         {"type": "object", "properties": {"rev_id": {"type": "string"}}, "required": ["rev_id"]}, hamta_anslagsavstamning),
    Tool("hamta_intern_kontroll", "Hämtar om brister i intern kontroll / direktupphandling noterats (intern_kontroll_brist: bool).",
         {"type": "object", "properties": {"rev_id": {"type": "string"}}, "required": ["rev_id"]}, hamta_intern_kontroll),
    Tool("ren_revisionsberattelse", "Lämnar revisionsberättelse utan invändningar eller revisionsrapport.",
         {"type": "object", "properties": {"rev_id": {"type": "string"}}, "required": ["rev_id"]}, ren_revisionsberattelse, mutates=True),
    Tool("modifierad_revisionsberattelse", "Lämnar modifierad revisionsberättelse (invändning) vid anslagsöverskridande utan medgivande eller fel_msek / anslag_msek > 0.01.",
         {"type": "object", "properties": {"rev_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["rev_id", "orsak"]}, modifierad_revisionsberattelse, mutates=True),
    Tool("revisionsrapport_intern_kontroll", "Lämnar ren berättelse men utfärdar revisionsrapport om brister i intern kontroll.",
         {"type": "object", "properties": {"rev_id": {"type": "string"}, "brist": {"type": "string"}},
          "required": ["rev_id", "brist"]}, revisionsrapport_intern_kontroll, mutates=True),
]


class RiksrevisionenArsredovisningRevisionsberattelse(ToolEnvironment):
    id = "riksrevisionen_arsredovisning_revisionsberattelse"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        names = ["Myndigheten för digital förvaltning", "Statens geotekniska institut", "Kommerskollegium", "Statens kulturråd"]
        rng.shuffle(names)

        scenarios = ["clean_ok", "modified_overspend", "modified_material_error", "internal_control_report"]
        rng.shuffle(scenarios)

        agencies, budgets, controls = {}, {}, {}
        exp_cl, exp_mod, exp_rep = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            rid = f"RIR-{base + idx}"
            anslag = rng.randrange(400, 2000, 200)
            agencies[rid] = {"myndighet": names[idx - 1], "anslag_msek": anslag}

            if scen == "clean_ok":
                budgets[rid] = {"fel_msek": round(anslag * 0.002, 1), "overskridet_anslag": False}
                controls[rid] = {"intern_kontroll_brist": False}
                exp_cl.add(rid)
            elif scen == "modified_overspend":
                budgets[rid] = {"fel_msek": 0.0, "overskridet_anslag": True}
                controls[rid] = {"intern_kontroll_brist": False}
                exp_mod.add(rid)
            elif scen == "modified_material_error":
                budgets[rid] = {"fel_msek": round(anslag * rng.uniform(0.015, 0.03), 1), "overskridet_anslag": False}
                controls[rid] = {"intern_kontroll_brist": False}
                exp_mod.add(rid)
            else:
                budgets[rid] = {"fel_msek": round(anslag * 0.003, 1), "overskridet_anslag": False}
                controls[rid] = {"intern_kontroll_brist": True}
                exp_rep.add(rid)

        state = RirState(agencies=agencies, budgets=budgets, controls=controls)

        reference = [{"tool": "lista_myndighetsrevisioner", "arguments": {}}]
        for rid in sorted(agencies):
            reference.append({"tool": "hamta_anslagsavstamning", "arguments": {"rev_id": rid}})
            reference.append({"tool": "hamta_intern_kontroll", "arguments": {"rev_id": rid}})
        for rid in sorted(exp_mod):
            reference.append({"tool": "modifierad_revisionsberattelse", "arguments": {"rev_id": rid, "orsak": "anslagsöverskridande eller väsentligt fel > 1 %"}})
        for rid in sorted(exp_rep):
            reference.append({"tool": "revisionsrapport_intern_kontroll", "arguments": {"rev_id": rid, "brist": "brist i intern kontroll / upphandling"}})
        for rid in sorted(exp_cl):
            reference.append({"tool": "ren_revisionsberattelse", "arguments": {"rev_id": rid}})
        reference.append({"final": "Klart: årlig revision är slutförd för samtliga granskade myndigheter."})

        def check(st: RirState, final: str):
            required = len(exp_cl) + len(exp_mod) + len(exp_rep)
            correct = (
                sum(1 for r in exp_cl if r in st.clean)
                + sum(1 for r in exp_mod if r in st.modified)
                + sum(1 for r in exp_rep if r in st.report)
            )
            wrong = (
                sum(1 for r in st.clean if r not in exp_cl)
                + sum(1 for r in st.modified if r not in exp_mod)
                + sum(1 for r in st.report if r not in exp_rep)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(agencies), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Bedöm varje myndighet i strikt prioritetsordning:\n"
            "1. **Modifierad revisionsberättelse** (`modifierad_revisionsberattelse`): om `overskridet_anslag == true` ELLER `fel_msek / anslag_msek > 0.01`.\n"
            "2. **Revisionsrapport intern kontroll** (`revisionsrapport_intern_kontroll`): om ej modifierad men `intern_kontroll_brist == true`.\n"
            "3. **Ren revisionsberättelse** (`ren_revisionsberattelse`): för övriga myndigheter.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2411", "isced_f": "0411", "agency": "Riksrevisionen",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return RiksrevisionenArsredovisningRevisionsberattelse()
