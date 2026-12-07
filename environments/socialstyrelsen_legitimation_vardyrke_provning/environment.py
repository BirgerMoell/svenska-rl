"""Socialstyrelsen: prövning av yrkeslegitimation (PSL), språkkrav C1 och HSAN-spärr (SSYK 3359, ISCED-F 0910).

Authentic National Board of Health and Welfare (Socialstyrelsen) healthcare licensing workflow:
- Lists healthcare license applications (`lista_legitimationsarenden`)
- Checks degree & language C1 / kunskapsprov (`hamta_utbildning_och_sprak`)
- Checks HSAN/IVO unfitness & criminal record (`hamta_lamplighetskontroll`: 4 kap. 1 § PSL)
- Actions: `utfarda_legitimation`, `begar_komplettering_sprak_prov`, `avsla_olamplig`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Legitimationskö Socialstyrelsen ({kommun}, {lan}), handläggare {clerk}, bunt #{batch_no}: pröva {n} ansökningar om hälso- och sjukvårdslegitimation enligt 4 kap. PSL.",
    "HOSP-granskning #{batch_no} (Socialstyrelsen, {clerk}): verifiera examen, svenska C1, kunskapsprov för tredjeland och lämplighetskontroll.",
    "Handläggningslista Socialstyrelsen ({clerk}, {kommun}): utfärda legitimation, begär komplettering av språk/kunskapsprov eller avslå vid olämplighet.",
]


@dataclass
class SosState:
    apps: dict
    edu: dict
    fitness: dict
    issued: set = field(default_factory=set)
    comp_req: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_legitimationsarenden(state: SosState):
    return [
        {
            "arende_id": aid,
            **a,
            "utfardad": aid in state.issued,
            "komplettering_begard": aid in state.comp_req,
            "avslag": aid in state.denied,
        }
        for aid, a in state.apps.items()
    ]


def hamta_utbildning_och_sprak(state: SosState, arende_id: str):
    if arende_id not in state.edu:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.edu[arende_id]}


def hamta_lamplighetskontroll(state: SosState, person_id: str):
    if person_id not in state.fitness:
        raise ToolError(f"okänd person_id: {person_id}")
    return {"person_id": person_id, **state.fitness[person_id]}


def utfarda_legitimation(state: SosState, arende_id: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.issued.add(arende_id)
    state.comp_req.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "utfardad", "arende_id": arende_id}


def begar_komplettering_sprak_prov(state: SosState, arende_id: str, saknas: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.comp_req.add(arende_id)
    state.issued.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "komplettering_begard", "arende_id": arende_id, "saknas": saknas}


def avsla_olamplig(state: SosState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.issued.discard(arende_id)
    state.comp_req.discard(arende_id)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_legitimationsarenden", "Listar legitimationsansökningar med arende_id, person_id, yrke och utbildningsland ('Sverige', 'EU', 'Tredjeland').",
         {"type": "object", "properties": {}, "required": []}, lista_legitimationsarenden),
    Tool("hamta_utbildning_och_sprak", "Hämtar examen_verifierad (bool), svenska_c1_ok (bool) och kunskapsprov_godkant (bool, krävs för Tredjeland).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_utbildning_och_sprak),
    Tool("hamta_lamplighetskontroll", "Kontrollerar olämplighet enligt 4 kap. 1 § PSL (grovt_brott_eller_hsan_sparr: bool).",
         {"type": "object", "properties": {"person_id": {"type": "string"}}, "required": ["person_id"]}, hamta_lamplighetskontroll),
    Tool("utfarda_legitimation", "Utfärdar svensk yrkeslegitimation i HOSP-registret.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, utfarda_legitimation, mutates=True),
    Tool("begar_komplettering_sprak_prov", "Begär komplettering när svenska C1 eller kunskapsprov (för tredjeland) saknas.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "saknas": {"type": "string"}},
          "required": ["arende_id", "saknas"]}, begar_komplettering_sprak_prov, mutates=True),
    Tool("avsla_olamplig", "Avslår ansökan vid grovt brott/HSAN-spärr eller ej verifierad examen.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_olamplig, mutates=True),
]


class SocialstyrelsenLegitimationVardyrkeProvning(ToolEnvironment):
    id = "socialstyrelsen_legitimation_vardyrke_provning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        roles = ["Läkare", "Sjuksköterska", "Psykolog", "Tandläkare", "Fysioterapeut"]

        scenarios = ["approve_se_or_eu", "comp_missing_c1", "comp_third_country_exam", "deny_unfit"]
        rng.shuffle(scenarios)

        apps, edu, fitness = {}, {}, {}
        exp_iss, exp_comp, exp_den = set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            aid = f"SOS-{base + idx}"
            pid = f"LEG-{base + idx}"
            person = sample_persona(rng, split=self._split)
            uuids.append(person.uuid)
            role = rng.choice(roles)

            if scen == "approve_se_or_eu":
                origin = rng.choice(["Sverige", "EU"])
                apps[aid] = {"person_id": pid, "sokande": person.name, "yrke": role, "utbildningsland": origin}
                edu[aid] = {"examen_verifierad": True, "svenska_c1_ok": True, "kunskapsprov_godkant": False}
                fitness[pid] = {"grovt_brott_eller_hsan_sparr": False}
                exp_iss.add(aid)
            elif scen == "comp_missing_c1":
                apps[aid] = {"person_id": pid, "sokande": person.name, "yrke": role, "utbildningsland": "EU"}
                edu[aid] = {"examen_verifierad": True, "svenska_c1_ok": False, "kunskapsprov_godkant": False}
                fitness[pid] = {"grovt_brott_eller_hsan_sparr": False}
                exp_comp.add(aid)
            elif scen == "comp_third_country_exam":
                apps[aid] = {"person_id": pid, "sokande": person.name, "yrke": role, "utbildningsland": "Tredjeland"}
                edu[aid] = {"examen_verifierad": True, "svenska_c1_ok": True, "kunskapsprov_godkant": False}
                fitness[pid] = {"grovt_brott_eller_hsan_sparr": False}
                exp_comp.add(aid)
            else:
                apps[aid] = {"person_id": pid, "sokande": person.name, "yrke": role, "utbildningsland": "Sverige"}
                edu[aid] = {"examen_verifierad": True, "svenska_c1_ok": True, "kunskapsprov_godkant": True}
                fitness[pid] = {"grovt_brott_eller_hsan_sparr": True}
                exp_den.add(aid)

        state = SosState(apps=apps, edu=edu, fitness=fitness)

        reference = [{"tool": "lista_legitimationsarenden", "arguments": {}}]
        for aid in sorted(apps):
            pid = apps[aid]["person_id"]
            reference.append({"tool": "hamta_utbildning_och_sprak", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_lamplighetskontroll", "arguments": {"person_id": pid}})
        for aid in sorted(exp_den):
            reference.append({"tool": "avsla_olamplig", "arguments": {"arende_id": aid, "orsak": "olämplighet enligt 4 kap. 1 § PSL"}})
        for aid in sorted(exp_comp):
            reference.append({"tool": "begar_komplettering_sprak_prov", "arguments": {"arende_id": aid, "saknas": "svenska C1 eller godkänt kunskapsprov"}})
        for aid in sorted(exp_iss):
            reference.append({"tool": "utfarda_legitimation", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: samtliga legitimationsansökningar hos Socialstyrelsen är handlagda."})

        def check(st: SosState, final: str):
            required = len(exp_iss) + len(exp_comp) + len(exp_den)
            correct = (
                sum(1 for a in exp_iss if a in st.issued)
                + sum(1 for a in exp_comp if a in st.comp_req)
                + sum(1 for a in exp_den if a in st.denied)
            )
            wrong = (
                sum(1 for a in st.issued if a not in exp_iss)
                + sum(1 for a in st.comp_req if a not in exp_comp)
                + sum(1 for a in st.denied if a not in exp_den)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje legitimationsansökan i strikt ordning:\n"
            "1. **Avslag** (`avsla_olamplig`): om `grovt_brott_eller_hsan_sparr == true` ELLER `examen_verifierad == false`.\n"
            "2. **Begär komplettering** (`begar_komplettering_sprak_prov`): om `svenska_c1_ok == false` ELLER (`utbildningsland == \"Tredjeland\"` och `kunskapsprov_godkant == false`).\n"
            "3. **Utfärda legitimation** (`utfarda_legitimation`): för övriga sökande.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3359", "isced_f": "0910", "agency": "Socialstyrelsen",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return SocialstyrelsenLegitimationVardyrkeProvning()
