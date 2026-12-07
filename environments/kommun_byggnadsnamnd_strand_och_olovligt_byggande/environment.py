"""Kommunal byggnadsnämnd: tillsyn av olovligt byggande (11 kap. PBL), 10-årspreskription och rättelseföreläggande (SSYK 3112, ISCED-F 0732).

Authentic Swedish municipal building-board supervision workflow under 11 kap. Plan- och bygglagen (PBL):
- Lists unauthorized-construction reports (`lista_tillsynsanmalningar`)
- Fetches aerial-photo age & building-permit status (`hamta_flygbild_och_lov`: alder_ar > 10 -> preskriberat 11 kap. 20 § PBL!)
- Fetches detailed-plan compatibility (`hamta_detaljplan_prövning`: kan_beviljas_i_efterhand: bool)
- Actions: `avsluta_preskriberat`, `byggsanktionsavgift_och_lov`, `rattelseforelaggande_rivning`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Byggtillsyn {kommun} kommun ({lan}), bygglovshandläggare {clerk}, bunt #{batch_no}: handlägg {n} anmälningar om olovligt byggande (svartbygge) enligt 11 kap. PBL.",
    "PBL-tillsyn #{batch_no} (Byggnadsnämnden, {clerk}): kontrollera 10-årspreskription (11 kap. 20 § PBL), möjlighet till bygglov i efterhand och rättelseföreläggande.",
    "Tillsynslista Byggnadsnämnden ({clerk}, {kommun}): avskriv preskriberade åtgärder, ta ut byggsanktionsavgift + lov i efterhand eller förelägg om rivning.",
]


@dataclass
class PblState:
    cases: dict
    aerial: dict
    plan: dict
    prescribed: set = field(default_factory=set)
    retro_fee: set = field(default_factory=set)
    demolish: set = field(default_factory=set)


def lista_tillsynsanmalningar(state: PblState):
    return [
        {
            "pbl_id": pid,
            **c,
            "avslutad_preskriberad": pid in state.prescribed,
            "sanktion_och_lov_efterhand": pid in state.retro_fee,
            "rattelseforelaggande_rivning": pid in state.demolish,
        }
        for pid, c in state.cases.items()
    ]


def hamta_flygbild_och_lov(state: PblState, pbl_id: str):
    if pbl_id not in state.aerial:
        raise ToolError(f"okänt pbl_id: {pbl_id}")
    return {"pbl_id": pbl_id, **state.aerial[pbl_id]}


def hamta_detaljplan_provning(state: PblState, pbl_id: str):
    if pbl_id not in state.plan:
        raise ToolError(f"okänt pbl_id: {pbl_id}")
    return {"pbl_id": pbl_id, **state.plan[pbl_id]}


def avsluta_preskriberat(state: PblState, pbl_id: str):
    if pbl_id not in state.cases:
        raise ToolError(f"okänt pbl_id: {pbl_id}")
    state.prescribed.add(pbl_id)
    state.retro_fee.discard(pbl_id)
    state.demolish.discard(pbl_id)
    return {"status": "avslutad_preskriberad", "pbl_id": pbl_id}


def byggsanktionsavgift_och_lov(state: PblState, pbl_id: str):
    if pbl_id not in state.cases:
        raise ToolError(f"okänt pbl_id: {pbl_id}")
    state.retro_fee.add(pbl_id)
    state.prescribed.discard(pbl_id)
    state.demolish.discard(pbl_id)
    return {"status": "sanktion_och_lov_efterhand", "pbl_id": pbl_id}


def rattelseforelaggande_rivning(state: PblState, pbl_id: str, orsak: str):
    if pbl_id not in state.cases:
        raise ToolError(f"okänt pbl_id: {pbl_id}")
    state.demolish.add(pbl_id)
    state.prescribed.discard(pbl_id)
    state.retro_fee.discard(pbl_id)
    return {"status": "rattelseforelaggande_rivning", "pbl_id": pbl_id, "orsak": orsak}


TOOLS = [
    Tool("lista_tillsynsanmalningar", "Listar tillsynsärenden med pbl_id, fastighet och olovlig åtgärd.",
         {"type": "object", "properties": {}, "required": []}, lista_tillsynsanmalningar),
    Tool("hamta_flygbild_och_lov", "Hämtar antal år sedan byggnaden uppfördes (alder_ar) och om bygglov finns (har_bygglov: bool).",
         {"type": "object", "properties": {"pbl_id": {"type": "string"}}, "required": ["pbl_id"]}, hamta_flygbild_och_lov),
    Tool("hamta_detaljplan_provning", "Kontrollerar om åtgärden är planenlig och kan beviljas bygglov i efterhand (kan_beviljas_efterhand: bool).",
         {"type": "object", "properties": {"pbl_id": {"type": "string"}}, "required": ["pbl_id"]}, hamta_detaljplan_provning),
    Tool("avsluta_preskriberat", "Avslutar tillsynsärendet när bygglov redan finns eller åtgärden är preskriberad (> 10 år, 11 kap. 20 § PBL).",
         {"type": "object", "properties": {"pbl_id": {"type": "string"}}, "required": ["pbl_id"]}, avsluta_preskriberat, mutates=True),
    Tool("byggsanktionsavgift_och_lov", "Beslutar byggsanktionsavgift och förelägger om bygglovsansökan i efterhand när åtgärden är planenlig.",
         {"type": "object", "properties": {"pbl_id": {"type": "string"}}, "required": ["pbl_id"]}, byggsanktionsavgift_och_lov, mutates=True),
    Tool("rattelseforelaggande_rivning", "Utfärdar rättelseföreläggande om rivning när åtgärden ej är preskriberad och inte kan beviljas lov i efterhand.",
         {"type": "object", "properties": {"pbl_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["pbl_id", "orsak"]}, rattelseforelaggande_rivning, mutates=True),
]


class KommunByggnadsnamndStrandOchOlovligtByggande(ToolEnvironment):
    id = "kommun_byggnadsnamnd_strand_och_olovligt_byggande"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["prescribed_over_10y", "retro_permit_fee", "demolish_order", "already_permitted"]
        rng.shuffle(scenarios)

        cases, aerial, plan = {}, {}, {}
        exp_pr, exp_rt, exp_dm = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            pid = f"PBL-{base + idx}"
            if scen == "prescribed_over_10y":
                cases[pid] = {"fastighet": f"Eken 1:{idx}", "atgard": "Tillbyggt uterum 22 kvm"}
                aerial[pid] = {"alder_ar": rng.randint(11, 18), "har_bygglov": False}
                plan[pid] = {"kan_beviljas_efterhand": False}
                exp_pr.add(pid)
            elif scen == "retro_permit_fee":
                cases[pid] = {"fastighet": f"Björken 2:{idx}", "atgard": "Carport 35 kvm utan startbesked"}
                aerial[pid] = {"alder_ar": rng.randint(1, 5), "har_bygglov": False}
                plan[pid] = {"kan_beviljas_efterhand": True}
                exp_rt.add(pid)
            elif scen == "demolish_order":
                cases[pid] = {"fastighet": f"Tallbacken 3:{idx}", "atgard": "Fritidshus på prickmark i detaljplan"}
                aerial[pid] = {"alder_ar": rng.randint(1, 7), "har_bygglov": False}
                plan[pid] = {"kan_beviljas_efterhand": False}
                exp_dm.add(pid)
            else:
                cases[pid] = {"fastighet": f"Almen 4:{idx}", "atgard": "Garage 40 kvm"}
                aerial[pid] = {"alder_ar": 3, "har_bygglov": True}
                plan[pid] = {"kan_beviljas_efterhand": True}
                exp_pr.add(pid)

        state = PblState(cases=cases, aerial=aerial, plan=plan)

        reference = [{"tool": "lista_tillsynsanmalningar", "arguments": {}}]
        for pid in sorted(cases):
            reference.append({"tool": "hamta_flygbild_och_lov", "arguments": {"pbl_id": pid}})
            reference.append({"tool": "hamta_detaljplan_provning", "arguments": {"pbl_id": pid}})
        for pid in sorted(exp_pr):
            reference.append({"tool": "avsluta_preskriberat", "arguments": {"pbl_id": pid}})
        for pid in sorted(exp_rt):
            reference.append({"tool": "byggsanktionsavgift_och_lov", "arguments": {"pbl_id": pid}})
        for pid in sorted(exp_dm):
            reference.append({"tool": "rattelseforelaggande_rivning", "arguments": {"pbl_id": pid, "orsak": "planstridigt svartbygge (ej preskriberat)"}})
        reference.append({"final": "Klart: samtliga PBL-tillsynsärenden har handlagts."})

        def check(st: PblState, final: str):
            required = len(exp_pr) + len(exp_rt) + len(exp_dm)
            correct = (
                sum(1 for p in exp_pr if p in st.prescribed)
                + sum(1 for p in exp_rt if p in st.retro_fee)
                + sum(1 for p in exp_dm if p in st.demolish)
            )
            wrong = (
                sum(1 for p in st.prescribed if p not in exp_pr)
                + sum(1 for p in st.retro_fee if p not in exp_rt)
                + sum(1 for p in st.demolish if p not in exp_dm)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje tillsynsärende i strikt prioritetsordning:\n"
            "1. **Avsluta** (`avsluta_preskriberat`): om `har_bygglov == true` ELLER `alder_ar > 10` (10-årspreskription enligt 11 kap. 20 § PBL).\n"
            "2. **Byggsanktionsavgift + lov i efterhand** (`byggsanktionsavgift_och_lov`): om ej preskriberat och `kan_beviljas_efterhand == true`.\n"
            "3. **Rättelseföreläggande om rivning** (`rattelseforelaggande_rivning`): om ej preskriberat och `kan_beviljas_efterhand == false`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3112", "isced_f": "0732", "agency": "Byggnadsnämnden",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return KommunByggnadsnamndStrandOchOlovligtByggande()
