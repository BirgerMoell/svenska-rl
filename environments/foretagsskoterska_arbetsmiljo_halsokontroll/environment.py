"""Företagshälsovård: lagstadgade medicinska kontroller och tjänstbarhetsintyg (SSYK 2234, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `2234-06` (Företagssköterskor: "Genomföra
medicinska kontroller i arbetslivet enligt AFS, bedöma provsvar och utfärda
tjänstbarhetsintyg eller remittera") + `naiss-se/swedish-personas-v3`.

Deep 7-tool occupational-health workflow requiring cross-referencing 4 tables:
- Scheduled checkups (`lista_kontroller`)
- Workplace exposure profiles (`hamta_exponering`)
- Clinical test results: blood lead, spirometry, audiometry (`hamta_provsvar`)
- AFS threshold limits (`hamta_afs_gransvarden`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Företagshälsovården i {kommun} ({lan}), företagssköterska {nurse} (mottagning #{batch_no}): bedöm {n} lagstadgade medicinska kontroller enligt AFS.",
    "Tjänstbarhetsbedömning #{batch_no} ({nurse}, {kommun}): korsgranska exponering (bly, buller, isocyanater, mastarbete) mot blodprov, audiometri, spirometri och AFS-gränsvärden.",
    "Arbetsmiljökontroll {kommun} ({nurse}): utfärda tjänstbarhetsintyg, villkorat intyg eller arbetsförbud + läkarremiss enligt Arbetsmiljöverkets föreskrifter.",
]


@dataclass
class OccHealthState:
    checkups: dict
    exposures: dict
    results: dict
    limits: dict
    certified: set = field(default_factory=set)
    conditional: set = field(default_factory=set)
    prohibited_ref: set = field(default_factory=set)


def lista_kontroller(state: OccHealthState):
    return [
        {
            "kontroll_id": kid,
            **c,
            "tjanstbarhetsintyg": kid in state.certified,
            "villkorat_intyg": kid in state.conditional,
            "arbetsforbud_remiss": kid in state.prohibited_ref,
        }
        for kid, c in state.checkups.items()
    ]


def hamta_exponering(state: OccHealthState, kontroll_id: str):
    if kontroll_id not in state.exposures:
        raise ToolError(f"okänd kontroll_id: {kontroll_id}")
    return {"kontroll_id": kontroll_id, **state.exposures[kontroll_id]}


def hamta_provsvar(state: OccHealthState, kontroll_id: str):
    if kontroll_id not in state.results:
        raise ToolError(f"okänd kontroll_id: {kontroll_id}")
    return {"kontroll_id": kontroll_id, **state.results[kontroll_id]}


def hamta_afs_gransvarden(state: OccHealthState):
    return dict(state.limits)


def utfarda_tjanstbarhetsintyg(state: OccHealthState, kontroll_id: str):
    if kontroll_id not in state.checkups:
        raise ToolError(f"okänd kontroll_id: {kontroll_id}")
    state.certified.add(kontroll_id)
    state.conditional.discard(kontroll_id)
    state.prohibited_ref.discard(kontroll_id)
    return {"status": "tjanstbar", "kontroll_id": kontroll_id}


def utfarda_villkorat_intyg(state: OccHealthState, kontroll_id: str, villkor: str):
    if kontroll_id not in state.checkups:
        raise ToolError(f"okänd kontroll_id: {kontroll_id}")
    state.conditional.add(kontroll_id)
    state.certified.discard(kontroll_id)
    state.prohibited_ref.discard(kontroll_id)
    return {"status": "villkorat", "kontroll_id": kontroll_id, "villkor": villkor}


def neka_tjanstbarhet_och_remittera(state: OccHealthState, kontroll_id: str, orsak: str):
    if kontroll_id not in state.checkups:
        raise ToolError(f"okänd kontroll_id: {kontroll_id}")
    state.prohibited_ref.add(kontroll_id)
    state.certified.discard(kontroll_id)
    state.conditional.discard(kontroll_id)
    return {"status": "nekad_och_remitterad", "kontroll_id": kontroll_id, "orsak": orsak}


TOOLS = [
    Tool("lista_kontroller", "Listar anställda som genomgått medicinsk kontroll enligt AFS.",
         {"type": "object", "properties": {}, "required": []}, lista_kontroller),
    Tool("hamta_exponering", "Hämtar exponeringstyp ('bly'/'buller'/'isocyanater'/'mastarbete').",
         {"type": "object", "properties": {"kontroll_id": {"type": "string"}}, "required": ["kontroll_id"]}, hamta_exponering),
    Tool("hamta_provsvar", "Hämtar medicinska provsvar (blodbly µmol/L, hörselförsämring dB, arbetsutlöst astma, blodtryck systoliskt).",
         {"type": "object", "properties": {"kontroll_id": {"type": "string"}}, "required": ["kontroll_id"]}, hamta_provsvar),
    Tool("hamta_afs_gransvarden", "Hämtar AFS-gränsvärden för blodbly, hörselförsämring (villkor resp. remiss) och systoliskt blodtryck vid mastarbete.",
         {"type": "object", "properties": {}, "required": []}, hamta_afs_gransvarden),
    Tool("utfarda_tjanstbarhetsintyg", "Utfärdar tjänstbarhetsintyg utan villkor när samtliga AFS-krav är uppfyllda.",
         {"type": "object", "properties": {"kontroll_id": {"type": "string"}}, "required": ["kontroll_id"]},
         utfarda_tjanstbarhetsintyg, mutates=True),
    Tool("utfarda_villkorat_intyg", "Utfärdar villkorat intyg med 6-månadersuppföljning vid måttlig hörselförsämring eller gränsvärdes-blodtryck.",
         {"type": "object", "properties": {"kontroll_id": {"type": "string"}, "villkor": {"type": "string"}},
          "required": ["kontroll_id", "villkor"]}, utfarda_villkorat_intyg, mutates=True),
    Tool("neka_tjanstbarhet_och_remittera", "Nekar tjänstbarhetsintyg (exponeringsförbud) och remitterar till arbetsmiljöläkare vid överskridet AFS-gränsvärde.",
         {"type": "object", "properties": {"kontroll_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["kontroll_id", "orsak"]}, neka_tjanstbarhet_och_remittera, mutates=True),
]


class ForetagsskoterskaArbetsmiljoHalsokontroll(ToolEnvironment):
    id = "foretagsskoterska_arbetsmiljo_halsokontroll"

    def generate(self, rng):
        nurse = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        limits = {
            "max_blodbly_umol_l": 1.5,
            "buller_villkor_db": 15,
            "buller_neka_db": 30,
            "mast_villkor_sys_bt": 150,
            "mast_neka_sys_bt": 170,
        }

        scenarios = ["lead_fail", "iso_asthma_fail", "noise_cond", "mast_ok", "lead_ok_noise_distractor"]
        rng.shuffle(scenarios)

        checkups, exposures, results = {}, {}, {}
        exp_cert, exp_cond, exp_proh = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            kid = f"FHV-{base + idx}"
            emp = sample_persona(rng, split=self._split)
            checkups[kid] = {"anstalld": emp.name}

            if scen == "lead_fail":
                exposures[kid] = {"exponering": "bly"}
                results[kid] = {"blodbly_umol_l": round(rng.uniform(1.7, 2.6), 2), "horselforsamring_db": 5, "astma_symtom": False, "sys_bt": 125}
                exp_proh.add(kid)
            elif scen == "iso_asthma_fail":
                exposures[kid] = {"exponering": "isocyanater"}
                results[kid] = {"blodbly_umol_l": 0.2, "horselforsamring_db": 0, "astma_symtom": True, "sys_bt": 122}
                exp_proh.add(kid)
            elif scen == "noise_cond":
                exposures[kid] = {"exponering": "buller"}
                results[kid] = {"blodbly_umol_l": 0.1, "horselforsamring_db": rng.randint(16, 26), "astma_symtom": False, "sys_bt": 130}
                exp_cond.add(kid)
            elif scen == "mast_ok":
                exposures[kid] = {"exponering": "mastarbete"}
                results[kid] = {"blodbly_umol_l": 0.1, "horselforsamring_db": 5, "astma_symtom": False, "sys_bt": rng.randint(115, 142)}
                exp_cert.add(kid)
            else:
                # Lead worker with safe lead (<=1.5) and slightly elevated BP (irrelevant for lead!)
                exposures[kid] = {"exponering": "bly"}
                results[kid] = {"blodbly_umol_l": round(rng.uniform(0.4, 1.2), 2), "horselforsamring_db": 5, "astma_symtom": False, "sys_bt": 156}
                exp_cert.add(kid)

        state = OccHealthState(checkups=checkups, exposures=exposures, results=results, limits=limits)

        reference = [
            {"tool": "lista_kontroller", "arguments": {}},
            {"tool": "hamta_afs_gransvarden", "arguments": {}},
        ]
        for kid in sorted(checkups):
            reference.append({"tool": "hamta_exponering", "arguments": {"kontroll_id": kid}})
            reference.append({"tool": "hamta_provsvar", "arguments": {"kontroll_id": kid}})
        for kid in sorted(exp_cert):
            reference.append({"tool": "utfarda_tjanstbarhetsintyg", "arguments": {"kontroll_id": kid}})
        for kid in sorted(exp_cond):
            reference.append({"tool": "utfarda_villkorat_intyg", "arguments": {"kontroll_id": kid, "villkor": "dubbelt hörselskydd och uppföljning 6 mån"}})
        for kid in sorted(exp_proh):
            reference.append({"tool": "neka_tjanstbarhet_och_remittera", "arguments": {"kontroll_id": kid, "orsak": "överskridet AFS-gränsvärde"}})
        reference.append({"final": "Klart: samtliga AFS-kontroller har bedömts och intyg/remisser har utfärdats."})

        def check(st: OccHealthState, final: str):
            required = len(exp_cert) + len(exp_cond) + len(exp_proh)
            correct = (
                sum(1 for kid in exp_cert if kid in st.certified)
                + sum(1 for kid in exp_cond if kid in st.conditional)
                + sum(1 for kid in exp_proh if kid in st.prohibited_ref)
            )
            wrong = (
                sum(1 for kid in st.certified if kid not in exp_cert)
                + sum(1 for kid in st.conditional if kid not in exp_cond)
                + sum(1 for kid in st.prohibited_ref if kid not in exp_proh)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(nurse=nurse.name, kommun=nurse.kommun, lan=nurse.lan, n=len(checkups), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Bedöm varje anställd utifrån den **aktuella exponeringstypen** och AFS-gränsvärdena:\n"
            "- `bly`: neka (`neka_tjanstbarhet_och_remittera`) om `blodbly_umol_l > max_blodbly_umol_l`, annars `utfarda_tjanstbarhetsintyg`.\n"
            "- `isocyanater`: neka om `astma_symtom == true`, annars `utfarda_tjanstbarhetsintyg`.\n"
            "- `buller`: neka om `horselforsamring_db >= buller_neka_db`, `utfarda_villkorat_intyg` om `buller_villkor_db <= horselforsamring_db < buller_neka_db`, annars `utfarda_tjanstbarhetsintyg`.\n"
            "- `mastarbete`: neka om `sys_bt >= mast_neka_sys_bt`, `utfarda_villkorat_intyg` om `mast_villkor_sys_bt <= sys_bt < mast_neka_sys_bt`, annars `utfarda_tjanstbarhetsintyg`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2234", "isced_f": "0913", "task_catalogue_id": "2234-06",
                  "persona_uuids": [nurse.uuid], "level": "hard"},
        )


def create():
    return ForetagsskoterskaArbetsmiljoHalsokontroll()
