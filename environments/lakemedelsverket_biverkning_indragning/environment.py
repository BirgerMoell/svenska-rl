"""Läkemedelsverket: indragning av läkemedelssatser och farmakovigilans (SSYK 2262, ISCED-F 0916).

Authentic Swedish government agency workflow (Läkemedelsverket):
Cross-references quality-defect & pharmacovigilance reports (`lista_rapporter`)
against:
- Batch lab analysis (`hamta_labbanalys`: sterility failure, active-substance % vs 95–105% spec)
- EMA European safety signal feed (`hamta_ema_signal`: confirmed new adverse reaction)
Decides Class 1 immediate patient-level recall (`klass1_patientindragning`),
Class 2 pharmacy-level recall (`klass2_apoteksindragning`), SmPC/leaflet update
(`uppdatera_bipacksedel`), or routine monitoring closure (`avsluta_rutinovervakning`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Läkemedelssäkerhet Läkemedelsverket i Uppsala (utredare {spec}, bunt #{batch_no}): bedöm {n} inkomna indragnings- och biverkningsrapporter.",
    "Farmakovigilans och batchkontroll #{batch_no} (Läkemedelsverket, {spec}): korsgranska labbanalyser (sterilitet och styrka 95–105 %) mot EMA:s säkerhetssignaler.",
    "Tillsynslista Läkemedelsverket ({spec}): besluta om Klass 1-indragning, Klass 2-apoteksindragning, uppdaterad bipacksedel eller rutinövervakning.",
]


@dataclass
class LvState:
    reports: dict
    labs: dict
    ema: dict
    class1: set = field(default_factory=set)
    class2: set = field(default_factory=set)
    leaflet: set = field(default_factory=set)
    routine: set = field(default_factory=set)


def lista_rapporter(state: LvState):
    return [
        {
            "arende_id": aid,
            **r,
            "klass1": aid in state.class1,
            "klass2": aid in state.class2,
            "bipacksedel": aid in state.leaflet,
            "rutin": aid in state.routine,
        }
        for aid, r in state.reports.items()
    ]


def hamta_labbanalys(state: LvState, batch_nr: str):
    if batch_nr not in state.labs:
        raise ToolError(f"okänt batch_nr: {batch_nr}")
    return {"batch_nr": batch_nr, **state.labs[batch_nr]}


def hamta_ema_signal(state: LvState, substans: str):
    if substans not in state.ema:
        raise ToolError(f"okänd substans: {substans}")
    return {"substans": substans, **state.ema[substans]}


def klass1_patientindragning(state: LvState, arende_id: str, orsak: str):
    if arende_id not in state.reports:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.class1.add(arende_id)
    state.class2.discard(arende_id)
    state.leaflet.discard(arende_id)
    state.routine.discard(arende_id)
    return {"status": "klass1_indragning", "arende_id": arende_id, "orsak": orsak}


def klass2_apoteksindragning(state: LvState, arende_id: str, orsak: str):
    if arende_id not in state.reports:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.class2.add(arende_id)
    state.class1.discard(arende_id)
    state.leaflet.discard(arende_id)
    state.routine.discard(arende_id)
    return {"status": "klass2_indragning", "arende_id": arende_id, "orsak": orsak}


def uppdatera_bipacksedel(state: LvState, arende_id: str):
    if arende_id not in state.reports:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.leaflet.add(arende_id)
    state.class1.discard(arende_id)
    state.class2.discard(arende_id)
    state.routine.discard(arende_id)
    return {"status": "bipacksedel_uppdaterad", "arende_id": arende_id}


def avsluta_rutinovervakning(state: LvState, arende_id: str):
    if arende_id not in state.reports:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.routine.add(arende_id)
    state.class1.discard(arende_id)
    state.class2.discard(arende_id)
    state.leaflet.discard(arende_id)
    return {"status": "rutinovervakning", "arende_id": arende_id}


TOOLS = [
    Tool("lista_rapporter", "Listar inkomna rapporter om kvalitetsbrist eller biverkning med substans och batch_nr.",
         {"type": "object", "properties": {}, "required": []}, lista_rapporter),
    Tool("hamta_labbanalys", "Hämtar labbresultat för batchen: sterilitetsfel (true/false), felmärkt styrka (true/false) och uppmätt halt aktiv substans (% av deklarerad).",
         {"type": "object", "properties": {"batch_nr": {"type": "string"}}, "required": ["batch_nr"]}, hamta_labbanalys),
    Tool("hamta_ema_signal", "Hämtar EMA PRAC-status: om en ny bekräftad biverkningssignal kräver uppdaterad produktresumé/bipacksedel.",
         {"type": "object", "properties": {"substans": {"type": "string"}}, "required": ["substans"]}, hamta_ema_signal),
    Tool("klass1_patientindragning", "Beslutar om Klass 1-indragning (omedelbart till patientnivå) vid sterilitetsfel eller felmärkt styrka.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, klass1_patientindragning, mutates=True),
    Tool("klass2_apoteksindragning", "Beslutar om Klass 2-indragning (apoteks- och sjukhusnivå) när halt ligger utanför 95–105 % utan sterilitets-/felmärkningsfel.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, klass2_apoteksindragning, mutates=True),
    Tool("uppdatera_bipacksedel", "Förelägger om uppdatering av produktresumé och bipacksedel vid bekräftad EMA-signal utan batchfel.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         uppdatera_bipacksedel, mutates=True),
    Tool("avsluta_rutinovervakning", "Avslutar ärendet till fortsatt rutinövervakning när batchen är inom specifikation och ingen ny EMA-signal finns.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         avsluta_rutinovervakning, mutates=True),
]


class LakemedelsverketBiverkningIndragning(ToolEnvironment):
    id = "lakemedelsverket_biverkning_indragning"

    def generate(self, rng):
        spec = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["class1_sterile", "class2_potency", "ema_leaflet", "routine_ok"]
        rng.shuffle(scenarios)
        substances = ["cefotaxim", "levotyroxin", "valsartan", "ondansetron"]

        reports, labs, ema = {}, {}, {}
        exp_c1, exp_c2, exp_leaf, exp_rout = set(), set(), set(), set()

        for idx, (scen, subst) in enumerate(zip(scenarios, substances), 1):
            aid = f"LV-{base + idx}"
            bnr = f"BAT-{base + idx}"
            reports[aid] = {"substans": subst, "batch_nr": bnr}

            if scen == "class1_sterile":
                labs[bnr] = {"sterilitetsfel": True, "felmarkt_styrka": False, "halt_pct": 99.2}
                ema[subst] = {"ny_bekraftad_signal": False}
                exp_c1.add(aid)
            elif scen == "class2_potency":
                labs[bnr] = {"sterilitetsfel": False, "felmarkt_styrka": False, "halt_pct": round(rng.uniform(86.0, 92.5), 1)}
                ema[subst] = {"ny_bekraftad_signal": False}
                exp_c2.add(aid)
            elif scen == "ema_leaflet":
                labs[bnr] = {"sterilitetsfel": False, "felmarkt_styrka": False, "halt_pct": 100.4}
                ema[subst] = {"ny_bekraftad_signal": True}
                exp_leaf.add(aid)
            else:
                labs[bnr] = {"sterilitetsfel": False, "felmarkt_styrka": False, "halt_pct": round(rng.uniform(97.0, 102.5), 1)}
                ema[subst] = {"ny_bekraftad_signal": False}
                exp_rout.add(aid)

        state = LvState(reports=reports, labs=labs, ema=ema)

        reference = [{"tool": "lista_rapporter", "arguments": {}}]
        for aid in sorted(reports):
            reference.append({"tool": "hamta_labbanalys", "arguments": {"batch_nr": reports[aid]["batch_nr"]}})
            reference.append({"tool": "hamta_ema_signal", "arguments": {"substans": reports[aid]["substans"]}})
        for aid in sorted(exp_c1):
            reference.append({"tool": "klass1_patientindragning", "arguments": {"arende_id": aid, "orsak": "sterilitetsfel"}})
        for aid in sorted(exp_c2):
            reference.append({"tool": "klass2_apoteksindragning", "arguments": {"arende_id": aid, "orsak": "halt utanför 95–105 %"}})
        for aid in sorted(exp_leaf):
            reference.append({"tool": "uppdatera_bipacksedel", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_rout):
            reference.append({"tool": "avsluta_rutinovervakning", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: samtliga rapporter hos Läkemedelsverket har bedömts och åtgärdats."})

        def check(st: LvState, final: str):
            required = len(exp_c1) + len(exp_c2) + len(exp_leaf) + len(exp_rout)
            correct = (
                sum(1 for aid in exp_c1 if aid in st.class1)
                + sum(1 for aid in exp_c2 if aid in st.class2)
                + sum(1 for aid in exp_leaf if aid in st.leaflet)
                + sum(1 for aid in exp_rout if aid in st.routine)
            )
            wrong = (
                sum(1 for aid in st.class1 if aid not in exp_c1)
                + sum(1 for aid in st.class2 if aid not in exp_c2)
                + sum(1 for aid in st.leaflet if aid not in exp_leaf)
                + sum(1 for aid in st.routine if aid not in exp_rout)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(spec=spec.name, n=len(reports), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Fatta beslut för varje ärende i följande prioritetsordning:\n"
            "1. **Klass 1-indragning** (`klass1_patientindragning`): om `sterilitetsfel == true` ELLER `felmarkt_styrka == true`.\n"
            "2. **Klass 2-indragning** (`klass2_apoteksindragning`): om inget Klass 1-fel, men `halt_pct < 95.0` ELLER `halt_pct > 105.0`.\n"
            "3. **Uppdatera bipacksedel** (`uppdatera_bipacksedel`): om batchen klarar specifikationerna men `ny_bekraftad_signal == true` hos EMA.\n"
            "4. **Rutinövervakning** (`avsluta_rutinovervakning`): i övriga fall.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=20,
            meta={"ssyk_code": "2262", "isced_f": "0916", "agency": "Läkemedelsverket",
                  "persona_uuids": [spec.uuid], "level": "hard"},
        )


def create():
    return LakemedelsverketBiverkningIndragning()
