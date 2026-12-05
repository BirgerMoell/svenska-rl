"""Klinisk nutrition: sjukhuskost, energibehov, näringsdryck och dysfagi (SSYK 2282, ISCED-F 0916).

Grounded in `task_catalogue` blueprint `2282-04` (Dietister: "Beräknar
näringsvärden och utformar specialkost för patienter med specifika medicinska
behov") + `naiss-se/swedish-personas-v3`.

Deep 7-tool clinical nutrition workflow requiring cross-referencing 4 tables:
- Inpatient referrals (`lista_remisser`)
- Patient weight, malnutrition risk, kidney/dysphagia status (`hamta_patientdata`)
- Hospital kitchen menu catalog (`lista_kosttyper`)
- Energy calculation rules (`hamta_energiregler`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Nutritionsrond #{round_no} på sjukhuset i {kommun} ({lan}), legitimerad dietist {diet}: ordinera rätt sjukhuskost, kalorimål, näringsdryck och logopedkonsult för {n} inneliggande patienter.",
    "Kostremisser avdelning {dept} ({diet}, {kommun}): beräkna energibehov (kcal) efter nutritionsrisk och kontrollera sväljningssvårigheter samt njursvikt.",
    "Klinisk kostplanering #{round_no} ({diet}, {kommun}): matcha sjukhuskökets specialkoster mot patientdata innan lunchbeställningen stänger.",
]


@dataclass
class DietState:
    referrals: dict
    patients: dict
    menus: dict
    rules: dict
    ordered_diet: dict = field(default_factory=dict)      # remiss_id -> (kost_id, energi_kcal)
    supplements: dict = field(default_factory=dict)       # remiss_id -> flaskor_per_dag
    slp_consult: set = field(default_factory=set)         # {remiss_id}


def lista_remisser(state: DietState):
    return [
        {
            "remiss_id": rid,
            **r,
            "ordinerad_kost": state.ordered_diet.get(rid),
            "naringsdryck_per_dag": state.supplements.get(rid),
            "logoped_konsulterad": rid in state.slp_consult,
        }
        for rid, r in state.referrals.items()
    ]


def hamta_patientdata(state: DietState, patient_id: str):
    if patient_id not in state.patients:
        raise ToolError(f"okänd patient_id: {patient_id}")
    return {"patient_id": patient_id, **state.patients[patient_id]}


def lista_kosttyper(state: DietState):
    return [{"kost_id": kid, **k} for kid, k in state.menus.items()]


def hamta_energiregler(state: DietState):
    return dict(state.rules)


def ordinera_sjukhuskost(state: DietState, remiss_id: str, kost_id: str, energi_kcal: int):
    if remiss_id not in state.referrals:
        raise ToolError(f"okänd remiss_id: {remiss_id}")
    if kost_id not in state.menus:
        raise ToolError(f"okänd kost_id: {kost_id}")
    state.ordered_diet[remiss_id] = (kost_id, int(energi_kcal))
    return {"status": "ordinerad", "remiss_id": remiss_id, "kost_id": kost_id, "energi_kcal": int(energi_kcal)}


def ordinera_naringsdryck(state: DietState, remiss_id: str, antal_per_dag: int):
    if remiss_id not in state.referrals:
        raise ToolError(f"okänd remiss_id: {remiss_id}")
    state.supplements[remiss_id] = int(antal_per_dag)
    return {"status": "naringsdryck_ordinerad", "remiss_id": remiss_id, "antal_per_dag": int(antal_per_dag)}


def konsultera_logoped(state: DietState, remiss_id: str):
    if remiss_id not in state.referrals:
        raise ToolError(f"okänd remiss_id: {remiss_id}")
    state.slp_consult.add(remiss_id)
    return {"status": "logoped_konsulterad", "remiss_id": remiss_id}


TOOLS = [
    Tool("lista_remisser", "Listar inkomna dietistremisser med patient_id och avdelning.",
         {"type": "object", "properties": {}, "required": []}, lista_remisser),
    Tool("hamta_patientdata", "Hämtar vikt (kg), undernäringsrisk ('normal'/'hog'), njursvikt (true/false), dysfagi/sväljsvårigheter och om sväljbedömning gjorts.",
         {"type": "object", "properties": {"patient_id": {"type": "string"}}, "required": ["patient_id"]}, hamta_patientdata),
    Tool("lista_kosttyper", "Listar sjukhuskökets kosttyper (timbalkost/konsistensanpassad, proteinreducerad njurkost, energi- och proteinrik E-kost, A-kost).",
         {"type": "object", "properties": {}, "required": []}, lista_kosttyper),
    Tool("hamta_energiregler", "Hämtar kcal per kg kroppsvikt för normal resp. hög undernäringsrisk samt antal näringsdrycker vid hög risk.",
         {"type": "object", "properties": {}, "required": []}, hamta_energiregler),
    Tool("ordinera_sjukhuskost", "Ordinerar vald kost_id med exakt beräknat dygnsenergibehov (`round(vikt_kg * kcal_per_kg)`).",
         {"type": "object", "properties": {"remiss_id": {"type": "string"}, "kost_id": {"type": "string"}, "energi_kcal": {"type": "integer"}},
          "required": ["remiss_id", "kost_id", "energi_kcal"]}, ordinera_sjukhuskost, mutates=True),
    Tool("ordinera_naringsdryck", "Ordinerar komplett näringsdryck per dag vid hög undernäringsrisk.",
         {"type": "object", "properties": {"remiss_id": {"type": "string"}, "antal_per_dag": {"type": "integer"}},
          "required": ["remiss_id", "antal_per_dag"]}, ordinera_naringsdryck, mutates=True),
    Tool("konsultera_logoped", "Skickar remiss till logoped vid dysfagi där sväljbedömning saknas.",
         {"type": "object", "properties": {"remiss_id": {"type": "string"}}, "required": ["remiss_id"]},
         konsultera_logoped, mutates=True),
]


class DietistKostordinationAllergi(ToolEnvironment):
    id = "dietist_kostordination_allergi"

    def generate(self, rng):
        diet = sample_persona(rng, split=self._split, employed_only=True)
        round_no = rng.randint(100, 999)
        dept = rng.choice(["Medicin 4", "Geriatrik 2", "Kirurgi 6", "Strokeenheten"])
        base = rng.randint(200, 880)

        menus = {
            "KOST-TIMBAL": {"namn": "Timbalkost (konsistensanpassad)", "for_dysfagi": True, "for_njursvikt": False, "energiberikad": True},
            "KOST-NJURE": {"namn": "Protein- och fosfatreducerad njurkost", "for_dysfagi": False, "for_njursvikt": True, "energiberikad": False},
            "KOST-E": {"namn": "E-kost (energi- och proteinrik)", "for_dysfagi": False, "for_njursvikt": False, "energiberikad": True},
            "KOST-A": {"namn": "A-kost (allmän sjukhuskost)", "for_dysfagi": False, "for_njursvikt": False, "energiberikad": False},
        }
        rules = {"kcal_per_kg_normal": 25, "kcal_per_kg_hog_risk": 35, "naringsdryck_vid_hog_risk": 2}

        scenarios = ["dysphagia_no_slp", "kidney_normal", "malnutrition_high", "standard_ok"]
        rng.shuffle(scenarios)

        referrals, patients = {}, {}
        exp_diet, exp_supp, exp_slp = {}, {}, set()

        for idx, scen in enumerate(scenarios, 1):
            rid = f"NUT-{base + idx}"
            pid = f"PAT-{base + idx}"
            pat = sample_persona(rng, split=self._split)
            w = rng.randint(52, 86)
            referrals[rid] = {"patient_id": pid, "patient": pat.name, "avdelning": dept}

            if scen == "dysphagia_no_slp":
                patients[pid] = {"vikt_kg": w, "undernaringsrisk": "hog", "njursvikt": False, "dysfagi": True, "svaljbedomning_gjord": False}
                exp_diet[rid] = ("KOST-TIMBAL", round(w * 35))
                exp_supp[rid] = 2
                exp_slp.add(rid)
            elif scen == "kidney_normal":
                patients[pid] = {"vikt_kg": w, "undernaringsrisk": "normal", "njursvikt": True, "dysfagi": False, "svaljbedomning_gjord": False}
                exp_diet[rid] = ("KOST-NJURE", round(w * 25))
            elif scen == "malnutrition_high":
                patients[pid] = {"vikt_kg": w, "undernaringsrisk": "hog", "njursvikt": False, "dysfagi": False, "svaljbedomning_gjord": False}
                exp_diet[rid] = ("KOST-E", round(w * 35))
                exp_supp[rid] = 2
            else:
                patients[pid] = {"vikt_kg": w, "undernaringsrisk": "normal", "njursvikt": False, "dysfagi": False, "svaljbedomning_gjord": False}
                exp_diet[rid] = ("KOST-A", round(w * 25))

        state = DietState(referrals=referrals, patients=patients, menus=menus, rules=rules)

        reference = [
            {"tool": "lista_remisser", "arguments": {}},
            {"tool": "lista_kosttyper", "arguments": {}},
            {"tool": "hamta_energiregler", "arguments": {}},
        ]
        for rid in sorted(referrals):
            reference.append({"tool": "hamta_patientdata", "arguments": {"patient_id": referrals[rid]["patient_id"]}})
        for rid, (kid, kcal) in sorted(exp_diet.items()):
            reference.append({"tool": "ordinera_sjukhuskost", "arguments": {"remiss_id": rid, "kost_id": kid, "energi_kcal": kcal}})
        for rid, n_bot in sorted(exp_supp.items()):
            reference.append({"tool": "ordinera_naringsdryck", "arguments": {"remiss_id": rid, "antal_per_dag": n_bot}})
        for rid in sorted(exp_slp):
            reference.append({"tool": "konsultera_logoped", "arguments": {"remiss_id": rid}})
        reference.append({"final": "Klart: alla patienter har fått ordinerad sjukhuskost, energimål, näringsdryck och eventuell logopedkonsult."})

        def check(st: DietState, final: str):
            required = len(exp_diet) + len(exp_supp) + len(exp_slp)
            correct = (
                sum(1 for rid, v in exp_diet.items() if st.ordered_diet.get(rid) == v)
                + sum(1 for rid, n in exp_supp.items() if st.supplements.get(rid) == n)
                + sum(1 for rid in exp_slp if rid in st.slp_consult)
            )
            wrong = (
                sum(1 for rid, v in st.ordered_diet.items() if exp_diet.get(rid) != v)
                + sum(1 for rid, n in st.supplements.items() if exp_supp.get(rid) != n)
                + sum(1 for rid in st.slp_consult if rid not in exp_slp)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(diet=diet.name, kommun=diet.kommun, lan=diet.lan, n=len(referrals), round_no=round_no, dept=dept)
        instruction = (
            f"{opening}\n\n"
            "Gör kostordination för varje remiss:\n"
            "1. Välj `kost_id` i prioritet: `KOST-TIMBAL` vid `dysfagi == true`, annars `KOST-NJURE` vid `njursvikt == true`, annars `KOST-E` vid `undernaringsrisk == \"hog\"`, annars `KOST-A`.\n"
            "2. Beräkna `energi_kcal = round(vikt_kg × kcal_per_kg)` enligt energireglerna (`hog` vs `normal`) och anropa `ordinera_sjukhuskost`.\n"
            "3. Om `undernaringsrisk == \"hog\"`, anropa ÄVEN `ordinera_naringsdryck` med antalet per dag från energireglerna.\n"
            "4. Om `dysfagi == true` OCH `svaljbedomning_gjord == false`, anropa ÄVEN `konsultera_logoped`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=22,
            meta={"ssyk_code": "2282", "isced_f": "0916", "task_catalogue_id": "2282-04",
                  "persona_uuids": [diet.uuid], "level": "hard"},
        )


def create():
    return DietistKostordinationAllergi()
