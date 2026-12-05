"""Receptförnyelse med D-interaktioner, njurfunktion (eGFR) och kalium (SSYK 2219, ISCED-F 0912).

Grounded in `task_catalogue` blueprint `2219-04` (Övriga läkare: "Förskriver
läkemedel och utfärdar recept för patienter via digitala system med hänsyn till
interaktioner och njurfunktion") + `naiss-se/swedish-personas-v3`.

Deep 8-tool clinical workflow requiring cross-referencing 4 sources:
- Renewal queue (`lista_receptforfragningar`)
- Active medication list (`hamta_lakemedelslista`)
- Kidney/potassium lab results (`hamta_labb`)
- FASS interaction & renal dosing rules (`hamta_fass_regel`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Receptkorg vårdcentralen i {kommun} ({lan}), ansvarig läkare {doc} (kö #{q_no}): handlägg {n} receptförfrågningar från 1177 med kontroll av interaktioner och njurfunktion.",
    "Läkemedelsgenomgång #{q_no} ({doc}, {kommun}): granska patienternas aktiva läkemedelslistor, eGFR och kalium innan recept förnyas.",
    "Dagens förskrivningslista ({doc}, vårdcentralen i {kommun}): följ FASS-reglerna för D-interaktioner, dosreduktion vid nedsatt eGFR och kaliumgränser.",
]


@dataclass
class RxState:
    requests: dict
    meds: dict
    labs: dict
    fass: dict
    renewed: dict = field(default_factory=dict)         # arende_id -> dos_mg
    denied_book: set = field(default_factory=set)       # {arende_id}
    lab_ordered: set = field(default_factory=set)       # {arende_id}


def lista_receptforfragningar(state: RxState):
    return [
        {
            "arende_id": aid,
            **r,
            "fornyad_dos_mg": state.renewed.get(aid),
            "nekad_lakarbesok": aid in state.denied_book,
            "provtagning_bestalld": aid in state.lab_ordered,
        }
        for aid, r in state.requests.items()
    ]


def hamta_lakemedelslista(state: RxState, patient_id: str):
    if patient_id not in state.meds:
        raise ToolError(f"okänd patient_id: {patient_id}")
    return {"patient_id": patient_id, "aktiva_lakemedel": state.meds[patient_id]}


def hamta_labb(state: RxState, patient_id: str):
    if patient_id not in state.labs:
        raise ToolError(f"okänd patient_id: {patient_id}")
    return {"patient_id": patient_id, **state.labs[patient_id]}


def hamta_fass_regel(state: RxState, lakemedel: str):
    if lakemedel not in state.fass:
        raise ToolError(f"okänt lakemedel: {lakemedel}")
    return {"lakemedel": lakemedel, **state.fass[lakemedel]}


def fornya_recept(state: RxState, arende_id: str, dos_mg: int):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if dos_mg <= 0:
        raise ToolError("dos_mg måste vara positivt")
    state.renewed[arende_id] = int(dos_mg)
    state.denied_book.discard(arende_id)
    state.lab_ordered.discard(arende_id)
    return {"status": "fornyat", "arende_id": arende_id, "dos_mg": int(dos_mg)}


def neka_och_boka_lakarbesok(state: RxState, arende_id: str, orsak: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied_book.add(arende_id)
    state.renewed.pop(arende_id, None)
    state.lab_ordered.discard(arende_id)
    return {"status": "nekat_lakarbesok_bokat", "arende_id": arende_id, "orsak": orsak}


def bestall_kontrollprov(state: RxState, arende_id: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.lab_ordered.add(arende_id)
    state.renewed.pop(arende_id, None)
    state.denied_book.discard(arende_id)
    return {"status": "kontrollprov_bestallt", "arende_id": arende_id}


TOOLS = [
    Tool("lista_receptforfragningar", "Listar inkomna receptförfrågningar med patient_id, läkemedel och begärd dos i mg.",
         {"type": "object", "properties": {}, "required": []}, lista_receptforfragningar),
    Tool("hamta_lakemedelslista", "Hämtar patientens nuvarande aktiva läkemedel.",
         {"type": "object", "properties": {"patient_id": {"type": "string"}}, "required": ["patient_id"]}, hamta_lakemedelslista),
    Tool("hamta_labb", "Hämtar senaste njur- och elektrolytprover (eGFR ml/min, kalium mmol/L, provålder i dagar).",
         {"type": "object", "properties": {"patient_id": {"type": "string"}}, "required": ["patient_id"]}, hamta_labb),
    Tool("hamta_fass_regel", "Hämtar FASS-regler: D-interaktioner, minsta eGFR för förskrivning, eGFR-gräns för halverad dos, max kalium och max provålder.",
         {"type": "object", "properties": {"lakemedel": {"type": "string"}}, "required": ["lakemedel"]}, hamta_fass_regel),
    Tool("fornya_recept", "Förnyar receptet med fastställd dos i mg (antingen begärd dos eller halverad dos vid måttligt nedsatt njurfunktion).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "dos_mg": {"type": "integer"}},
          "required": ["arende_id", "dos_mg"]}, fornya_recept, mutates=True),
    Tool("neka_och_boka_lakarbesok", "Nekar receptförnyelse och bokar läkarbesök vid D-interaktion, för lågt eGFR eller för högt kalium.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, neka_och_boka_lakarbesok, mutates=True),
    Tool("bestall_kontrollprov", "Avvaktar förnyelse och beställer nya blodprover när senaste provet är äldre än max tillåten provålder.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         bestall_kontrollprov, mutates=True),
]


class LakareReceptInteraktionNjure(ToolEnvironment):
    id = "lakare_recept_interaktion_njure"

    def generate(self, rng):
        doc = sample_persona(rng, split=self._split, employed_only=True)
        q_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        fass = {
            "metformin": {"d_interaktioner": [], "min_egfr": 30, "halvera_dos_under_egfr": 45, "max_kalium": None, "max_prov_dagar": 180},
            "spironolakton": {"d_interaktioner": ["kaliumklorid"], "min_egfr": 30, "halvera_dos_under_egfr": None, "max_kalium": 5.2, "max_prov_dagar": 90},
            "warfarin": {"d_interaktioner": ["ibuprofen", "naproxen"], "min_egfr": 15, "halvera_dos_under_egfr": None, "max_kalium": None, "max_prov_dagar": 180},
        }

        scenarios = ["renew_full", "renew_half_egfr", "deny_d_inter", "deny_high_k", "order_old_lab"]
        rng.shuffle(scenarios)

        requests, meds, labs = {}, {}, {}
        exp_ren, exp_deny, exp_lab = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"REC-{base + idx}"
            pid = f"PAT-{base + idx}"
            pat = sample_persona(rng, split=self._split)
            if scen == "renew_full":
                dose = rng.choice([500, 1000])
                requests[aid] = {"patient_id": pid, "patient": pat.name, "lakemedel": "metformin", "begard_dos_mg": dose}
                meds[pid] = ["atorvastatin"]
                labs[pid] = {"egfr_ml_min": rng.randint(55, 88), "kalium_mmol_l": 4.2, "prov_alder_dagar": rng.randint(15, 120)}
                exp_ren[aid] = dose
            elif scen == "renew_half_egfr":
                dose = rng.choice([1000, 2000])
                requests[aid] = {"patient_id": pid, "patient": pat.name, "lakemedel": "metformin", "begard_dos_mg": dose}
                meds[pid] = ["amlodipin"]
                labs[pid] = {"egfr_ml_min": rng.randint(33, 43), "kalium_mmol_l": 4.4, "prov_alder_dagar": rng.randint(10, 80)}
                exp_ren[aid] = dose // 2
            elif scen == "deny_d_inter":
                requests[aid] = {"patient_id": pid, "patient": pat.name, "lakemedel": "warfarin", "begard_dos_mg": 5}
                meds[pid] = [rng.choice(["ibuprofen", "naproxen"]), "omeprazol"]
                labs[pid] = {"egfr_ml_min": 72, "kalium_mmol_l": 4.1, "prov_alder_dagar": 25}
                exp_deny.add(aid)
            elif scen == "deny_high_k":
                requests[aid] = {"patient_id": pid, "patient": pat.name, "lakemedel": "spironolakton", "begard_dos_mg": 25}
                meds[pid] = ["enalapril"]
                labs[pid] = {"egfr_ml_min": 58, "kalium_mmol_l": rng.choice([5.4, 5.6, 5.8]), "prov_alder_dagar": 20}
                exp_deny.add(aid)
            else:
                requests[aid] = {"patient_id": pid, "patient": pat.name, "lakemedel": "spironolakton", "begard_dos_mg": 25}
                meds[pid] = ["bisoprolol"]
                labs[pid] = {"egfr_ml_min": 66, "kalium_mmol_l": 4.3, "prov_alder_dagar": rng.randint(115, 240)}
                exp_lab.add(aid)

        state = RxState(requests=requests, meds=meds, labs=labs, fass=fass)

        reference = [{"tool": "lista_receptforfragningar", "arguments": {}}]
        for drug in sorted(fass):
            reference.append({"tool": "hamta_fass_regel", "arguments": {"lakemedel": drug}})
        for aid in sorted(requests):
            pid = requests[aid]["patient_id"]
            reference.append({"tool": "hamta_lakemedelslista", "arguments": {"patient_id": pid}})
            reference.append({"tool": "hamta_labb", "arguments": {"patient_id": pid}})
        for aid, dos in sorted(exp_ren.items()):
            reference.append({"tool": "fornya_recept", "arguments": {"arende_id": aid, "dos_mg": dos}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "neka_och_boka_lakarbesok", "arguments": {"arende_id": aid, "orsak": "D-interaktion eller för högt kalium"}})
        for aid in sorted(exp_lab):
            reference.append({"tool": "bestall_kontrollprov", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: alla receptförfrågningar har säkerhetsgranskats mot FASS, läkemedelslista och labb."})

        def check(st: RxState, final: str):
            required = len(exp_ren) + len(exp_deny) + len(exp_lab)
            correct = (
                sum(1 for aid, d in exp_ren.items() if st.renewed.get(aid) == d)
                + sum(1 for aid in exp_deny if aid in st.denied_book)
                + sum(1 for aid in exp_lab if aid in st.lab_ordered)
            )
            wrong = (
                sum(1 for aid, d in st.renewed.items() if exp_ren.get(aid) != d)
                + sum(1 for aid in st.denied_book if aid not in exp_deny)
                + sum(1 for aid in st.lab_ordered if aid not in exp_lab)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(doc=doc.name, kommun=doc.kommun, lan=doc.lan, n=len(requests), q_no=q_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje receptförfrågan i följande prioritetsordning:\n"
            "1. **Neka och boka läkarbesök** (`neka_och_boka_lakarbesok`): om något läkemedel i `aktiva_lakemedel` finns i `d_interaktioner`, ELLER `egfr_ml_min < min_egfr`, ELLER (`max_kalium` ej null och `kalium_mmol_l > max_kalium`).\n"
            "2. **Beställ kontrollprov** (`bestall_kontrollprov`, förnya ej): om ärendet passerar steg 1 men `prov_alder_dagar > max_prov_dagar`.\n"
            "3. **Förnya recept** (`fornya_recept`): om `halvera_dos_under_egfr` ej är null och `egfr_ml_min < halvera_dos_under_egfr`, förnya med **halverad dos** (`begard_dos_mg // 2`), annars med `begard_dos_mg`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "2219", "isced_f": "0912", "task_catalogue_id": "2219-04",
                  "persona_uuids": [doc.uuid], "level": "hard"},
        )


def create():
    return LakareReceptInteraktionNjure()
