"""Kommunalt bostadsbolag (Allmännyttan): hyresskuld, störningsärende (12 kap. JB) och akut vattenläcka (SSYK 3334, ISCED-F 0413).

Authentic Swedish municipal housing company (allmännyttan) property management workflow:
- Lists tenant casework items (`lista_forvaltningsarenden`)
- Checks rent ledger (`hamta_hyresreskontra`: overdue days > 7 -> förverkanderisk 12 kap. 42 § JB)
- Checks disturbance journal & technical urgency (`hamta_storning_och_drift`)
- Actions: `bestall_akut_jour`, `skicka_rattelseanmaning_och_soc`, `skicka_betalningspaminnelse`, `planera_ordinarie_underhall`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Förvaltningskö {kommun}Bostäder ({lan}), fastighetsförvaltare {clerk}, bunt #{batch_no}: handlägg {n} hyresgästärenden enligt 12 kap. jordabalken (Hyreslagen).",
    "Hyres- och störningsgenomgång #{batch_no} (Allmännyttan, {clerk}): prioritera akuta vattenskador, rättelseanmaning + socialnämndsunderrättelse och obetalda hyror.",
    "Ärendelista Fastighetsförvaltning ({clerk}, {kommun}): beställ akut jour, skicka rättelseanmaning/soc-underrättelse, betalningspåminnelse eller lägg i ordinarie underhåll.",
]


@dataclass
class FastighetState:
    cases: dict
    ledger: dict
    ops: dict
    emergency: set = field(default_factory=set)
    warn_soc: set = field(default_factory=set)
    rent_remind: set = field(default_factory=set)
    routine_maint: set = field(default_factory=set)


def lista_forvaltningsarenden(state: FastighetState):
    return [
        {
            "arende_id": aid,
            **c,
            "akut_jour_bestalld": aid in state.emergency,
            "rattelseanmaning_soc": aid in state.warn_soc,
            "betalningspaminnelse": aid in state.rent_remind,
            "ordinarie_underhall": aid in state.routine_maint,
        }
        for aid, c in state.cases.items()
    ]


def hamta_hyresreskontra(state: FastighetState, hyresgast_id: str):
    if hyresgast_id not in state.ledger:
        raise ToolError(f"okänt hyresgast_id: {hyresgast_id}")
    return {"hyresgast_id": hyresgast_id, **state.ledger[hyresgast_id]}


def hamta_storning_och_drift(state: FastighetState, arende_id: str):
    if arende_id not in state.ops:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.ops[arende_id]}


def bestall_akut_jour(state: FastighetState, arende_id: str, orsak: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.emergency.add(arende_id)
    state.warn_soc.discard(arende_id)
    state.rent_remind.discard(arende_id)
    state.routine_maint.discard(arende_id)
    return {"status": "akut_jour_bestalld", "arende_id": arende_id, "orsak": orsak}


def skicka_rattelseanmaning_och_soc(state: FastighetState, arende_id: str, orsak: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.warn_soc.add(arende_id)
    state.emergency.discard(arende_id)
    state.rent_remind.discard(arende_id)
    state.routine_maint.discard(arende_id)
    return {"status": "rattelseanmaning_soc", "arende_id": arende_id, "orsak": orsak}


def skicka_betalningspaminnelse(state: FastighetState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.rent_remind.add(arende_id)
    state.emergency.discard(arende_id)
    state.warn_soc.discard(arende_id)
    state.routine_maint.discard(arende_id)
    return {"status": "betalningspaminnelse", "arende_id": arende_id}


def planera_ordinarie_underhall(state: FastighetState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.routine_maint.add(arende_id)
    state.emergency.discard(arende_id)
    state.warn_soc.discard(arende_id)
    state.rent_remind.discard(arende_id)
    return {"status": "ordinarie_underhall", "arende_id": arende_id}


TOOLS = [
    Tool("lista_forvaltningsarenden", "Listar inkomna förvaltningsärenden med arende_id, hyresgast_id och ärendetyp.",
         {"type": "object", "properties": {}, "required": []}, lista_forvaltningsarenden),
    Tool("hamta_hyresreskontra", "Hämtar obetald hyra (kr) och antal förfallodagar efter förfallodag (forsenad_dagar).",
         {"type": "object", "properties": {"hyresgast_id": {"type": "string"}}, "required": ["hyresgast_id"]}, hamta_hyresreskontra),
    Tool("hamta_storning_och_drift", "Hämtar akut_skaderisk (bool, t.ex. aktiv vattenläcka) och antal verifierade störningsrapporter från störningsjouren.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_storning_och_drift),
    Tool("bestall_akut_jour", "Beställer akut fastighetsjour omedelbart vid aktiv skaderisk (vattenläcka/strömavbrott).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, bestall_akut_jour, mutates=True),
    Tool("skicka_rattelseanmaning_och_soc", "Skickar skriftlig rättelseanmaning och underrättar socialnämnden enligt 12 kap. 25 § JB vid >= 2 verifierade störningar.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, skicka_rattelseanmaning_och_soc, mutates=True),
    Tool("skicka_betalningspaminnelse", "Skickar betalningspåminnelse/inkassovarning när hyran är försenad > 7 dagar (12 kap. 42 § JB).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, skicka_betalningspaminnelse, mutates=True),
    Tool("planera_ordinarie_underhall", "Lägger icke-akuta felanmälningar i ordinarie underhållskö.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, planera_ordinarie_underhall, mutates=True),
]


class FastighetsforvaltningHyresaviStorningArende(ToolEnvironment):
    id = "fastighetsforvaltning_hyresavi_storning_arende"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["water_leak_urgent", "disturbance_soc", "rent_overdue", "routine_fix"]
        rng.shuffle(scenarios)

        cases, ledger, ops = {}, {}, {}
        exp_em, exp_soc, exp_rent, exp_mnt = set(), set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            aid = f"BO-{base + idx}"
            hid = f"HG-{base + idx}"
            tenant = sample_persona(rng, split=self._split)
            uuids.append(tenant.uuid)

            if scen == "water_leak_urgent":
                cases[aid] = {"hyresgast_id": hid, "hyresgast": tenant.name, "typ": "felanmalan"}
                ledger[hid] = {"obetald_hyra_kr": 0, "forsenad_dagar": 0}
                ops[aid] = {"akut_skaderisk": True, "verifierade_storningar": 0, "detalj": "Aktiv vattenläcka under diskbänk"}
                exp_em.add(aid)
            elif scen == "disturbance_soc":
                cases[aid] = {"hyresgast_id": hid, "hyresgast": tenant.name, "typ": "storning"}
                ledger[hid] = {"obetald_hyra_kr": 0, "forsenad_dagar": 0}
                ops[aid] = {"akut_skaderisk": False, "verifierade_storningar": rng.randint(2, 4), "detalj": "Upprepade nattliga störningar"}
                exp_soc.add(aid)
            elif scen == "rent_overdue":
                cases[aid] = {"hyresgast_id": hid, "hyresgast": tenant.name, "typ": "hyresavi"}
                ledger[hid] = {"obetald_hyra_kr": rng.randrange(6500, 11500, 500), "forsenad_dagar": rng.randint(9, 21)}
                ops[aid] = {"akut_skaderisk": False, "verifierade_storningar": 0, "detalj": "Obetald månadshyra"}
                exp_rent.add(aid)
            else:
                cases[aid] = {"hyresgast_id": hid, "hyresgast": tenant.name, "typ": "felanmalan"}
                ledger[hid] = {"obetald_hyra_kr": 0, "forsenad_dagar": 0}
                ops[aid] = {"akut_skaderisk": False, "verifierade_storningar": 0, "detalj": "Trög balkongdörr"}
                exp_mnt.add(aid)

        state = FastighetState(cases=cases, ledger=ledger, ops=ops)

        reference = [{"tool": "lista_forvaltningsarenden", "arguments": {}}]
        for aid in sorted(cases):
            hid = cases[aid]["hyresgast_id"]
            reference.append({"tool": "hamta_hyresreskontra", "arguments": {"hyresgast_id": hid}})
            reference.append({"tool": "hamta_storning_och_drift", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_em):
            reference.append({"tool": "bestall_akut_jour", "arguments": {"arende_id": aid, "orsak": "akut skaderisk / vattenläcka"}})
        for aid in sorted(exp_soc):
            reference.append({"tool": "skicka_rattelseanmaning_och_soc", "arguments": {"arende_id": aid, "orsak": "upprepade verifierade störningar (12 kap. 25 § JB)"}})
        for aid in sorted(exp_rent):
            reference.append({"tool": "skicka_betalningspaminnelse", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_mnt):
            reference.append({"tool": "planera_ordinarie_underhall", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: samtliga förvaltningsärenden har handlagts enligt Hyreslagen."})

        def check(st: FastighetState, final: str):
            required = len(exp_em) + len(exp_soc) + len(exp_rent) + len(exp_mnt)
            correct = (
                sum(1 for a in exp_em if a in st.emergency)
                + sum(1 for a in exp_soc if a in st.warn_soc)
                + sum(1 for a in exp_rent if a in st.rent_remind)
                + sum(1 for a in exp_mnt if a in st.routine_maint)
            )
            wrong = (
                sum(1 for a in st.emergency if a not in exp_em)
                + sum(1 for a in st.warn_soc if a not in exp_soc)
                + sum(1 for a in st.rent_remind if a not in exp_rent)
                + sum(1 for a in st.routine_maint if a not in exp_mnt)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje ärende i strikt prioritetsordning:\n"
            "1. **Akut jour** (`bestall_akut_jour`): om `akut_skaderisk == true`.\n"
            "2. **Rättelseanmaning + soc** (`skicka_rattelseanmaning_och_soc`): om `verifierade_storningar >= 2`.\n"
            "3. **Betalningspåminnelse** (`skicka_betalningspaminnelse`): om `forsenad_dagar > 7` och `obetald_hyra_kr > 0`.\n"
            "4. **Ordinarie underhåll** (`planera_ordinarie_underhall`): för övriga icke-akuta felanmälningar.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3334", "isced_f": "0413", "agency": "Allmännyttan",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return FastighetsforvaltningHyresaviStorningArende()
