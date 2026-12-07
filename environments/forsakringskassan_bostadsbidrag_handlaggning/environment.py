"""Försäkringskassan: bostadsbidrag, AGI-inkomstkontroll och 25 § FL-kommunicering (SSYK 3353, ISCED-F 0421).

Authentic Swedish government agency workflow (Försäkringskassan):
Cross-references housing-allowance applications against:
- Skatteverket AGI employer income declarations (`hamta_agi_inkomst`)
- Folkbokföring household & children registry (`hamta_folkbokforing`)
- Lease verification (`hamta_hyresunderlag`)
Applies statutory income threshold, 25 § FL communication before adverse decisions
based on register discrepancies, completion requests, and allowance calculation.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Ärendekö Försäkringskassan ({kommun}, {lan}) — försäkringshandläggare {clerk}, kö #{batch_no}: pröva {n} ansökningar om bostadsbidrag mot AGI-inkomst, folkbokföring och hyreskontrakt.",
    "Handläggaruppdrag bostadsbidrag #{batch_no} (Försäkringskassan, {clerk}): stäm av sökandes uppgifter mot Skatteverkets AGI och folkbokföringen samt kommunicera avvikelser enligt 25 § FL.",
    "Dagens beslutslista Försäkringskassan ({clerk}, {kommun}): beräkna månadsbelopp, begär saknade hyresavtal och hantera inkomstavvikelser enligt SFB.",
]


@dataclass
class FkHousingState:
    apps: dict
    agi: dict
    folkbok: dict
    leases: dict
    granted: dict = field(default_factory=dict)          # arende_id -> manadsbelopp_kr
    comm_fl25: set = field(default_factory=set)          # {arende_id}
    comp_req: set = field(default_factory=set)           # {arende_id}
    denied: set = field(default_factory=set)             # {arende_id}


def lista_ansokningar(state: FkHousingState):
    return [
        {
            "arende_id": aid,
            **a,
            "beviljat_kr": state.granted.get(aid),
            "kommunicerad_fl25": aid in state.comm_fl25,
            "komplettering_begard": aid in state.comp_req,
            "avslag": aid in state.denied,
        }
        for aid, a in state.apps.items()
    ]


def hamta_agi_inkomst(state: FkHousingState, person_id: str):
    if person_id not in state.agi:
        raise ToolError(f"okänd person_id: {person_id}")
    return {"person_id": person_id, **state.agi[person_id]}


def hamta_folkbokforing(state: FkHousingState, person_id: str):
    if person_id not in state.folkbok:
        raise ToolError(f"okänd person_id: {person_id}")
    return {"person_id": person_id, **state.folkbok[person_id]}


def hamta_hyresunderlag(state: FkHousingState, arende_id: str):
    if arende_id not in state.leases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.leases[arende_id]}


def bevilja_bostadsbidrag(state: FkHousingState, arende_id: str, manadsbelopp_kr: int):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if manadsbelopp_kr <= 0:
        raise ToolError("manadsbelopp_kr måste vara positivt")
    state.granted[arende_id] = int(manadsbelopp_kr)
    state.comm_fl25.discard(arende_id)
    state.comp_req.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "beviljat", "arende_id": arende_id, "manadsbelopp_kr": int(manadsbelopp_kr)}


def kommunicera_fl25(state: FkHousingState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.comm_fl25.add(arende_id)
    state.granted.pop(arende_id, None)
    state.comp_req.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "kommunicerad_fl25", "arende_id": arende_id, "orsak": orsak}


def begar_komplettering(state: FkHousingState, arende_id: str, handling: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.comp_req.add(arende_id)
    state.granted.pop(arende_id, None)
    state.comm_fl25.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "komplettering_begard", "arende_id": arende_id, "handling": handling}


def avsla_bostadsbidrag(state: FkHousingState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.granted.pop(arende_id, None)
    state.comm_fl25.discard(arende_id)
    state.comp_req.discard(arende_id)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_ansokningar", "Listar inkomna ansökningar om bostadsbidrag med person_id, uppgiven årsinkomst, uppgiven ensamstående-status och barnantal.",
         {"type": "object", "properties": {}, "required": []}, lista_ansokningar),
    Tool("hamta_agi_inkomst", "Hämtar Skatteverkets arbetsgivardeklaration (AGI) uppräknad till årsinkomst (kr).",
         {"type": "object", "properties": {"person_id": {"type": "string"}}, "required": ["person_id"]}, hamta_agi_inkomst),
    Tool("hamta_folkbokforing", "Hämtar folkbokföringsuppgifter: antal hemmaboende barn och om en annan vuxen (sambo) är folkbokförd på adressen.",
         {"type": "object", "properties": {"person_id": {"type": "string"}}, "required": ["person_id"]}, hamta_folkbokforing),
    Tool("hamta_hyresunderlag", "Kontrollerar om signerat hyreskontrakt är bifogat samt verifierad månadshyra (kr).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_hyresunderlag),
    Tool("bevilja_bostadsbidrag", "Beviljar bostadsbidrag med exakt beräknat månadsbelopp (kr).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "manadsbelopp_kr": {"type": "integer"}},
          "required": ["arende_id", "manadsbelopp_kr"]}, bevilja_bostadsbidrag, mutates=True),
    Tool("kommunicera_fl25", "Skickar underrättelse för kommunicering enligt 25 § FL när registeruppgift (AGI eller sambo) avviker negativt från ansökan.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, kommunicera_fl25, mutates=True),
    Tool("begar_komplettering", "Begär in saknat hyreskontrakt innan beslut kan fattas.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "handling": {"type": "string"}},
          "required": ["arende_id", "handling"]}, begar_komplettering, mutates=True),
    Tool("avsla_bostadsbidrag", "Avslår ansökan när sökandes egen uppgivna årsinkomst överstiger inkomsttaket (320 000 kr) eller vid 0 barn (och ej ung under 29).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_bostadsbidrag, mutates=True),
]


class ForsakringskassanBostadsbidragHandlaggning(ToolEnvironment):
    id = "forsakringskassan_bostadsbidrag_handlaggning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["grant_ok", "comm_agi_diff", "comm_sambo", "need_lease", "deny_income"]
        rng.shuffle(scenarios)

        apps, agi, folkbok, leases = {}, {}, {}, {}
        exp_grant, exp_fl25, exp_comp, exp_deny = {}, set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"FK-{base + idx}"
            pid = f"PER-{base + idx}"
            app_p = sample_persona(rng, split=self._split)

            if scen == "grant_ok":
                inc = rng.randrange(150000, 230000, 10000)
                kids = rng.choice([1, 2])
                rent = rng.randrange(6500, 9500, 500)
                # Simple transparent statutory-style formula: base_child (1500*kids) + 30% of rent above 4000, minus 10% of (inc - 150000)/12
                raw = 1500 * kids + round(0.30 * max(0, rent - 4000)) - round(0.10 * max(0, inc - 150000) / 12)
                monthly = max(300, raw)
                apps[aid] = {"person_id": pid, "sokande": app_p.name, "uppgiven_arsinkomst_kr": inc, "uppgiven_ensamstaende": True, "barn": kids}
                agi[pid] = {"agi_arsinkomst_kr": inc + rng.randint(-3000, 5000)}  # within 15 000 kr tolerance
                folkbok[pid] = {"folkbokforda_barn": kids, "sambo_pa_adress": False}
                leases[aid] = {"hyreskontrakt_bifogat": True, "manadshyra_kr": rent}
                exp_grant[aid] = monthly
            elif scen == "comm_agi_diff":
                inc = 180000
                apps[aid] = {"person_id": pid, "sokande": app_p.name, "uppgiven_arsinkomst_kr": inc, "uppgiven_ensamstaende": True, "barn": 1}
                agi[pid] = {"agi_arsinkomst_kr": inc + rng.randrange(45000, 95000, 5000)}  # > 15 000 kr discrepancy!
                folkbok[pid] = {"folkbokforda_barn": 1, "sambo_pa_adress": False}
                leases[aid] = {"hyreskontrakt_bifogat": True, "manadshyra_kr": 7500}
                exp_fl25.add(aid)
            elif scen == "comm_sambo":
                inc = 190000
                apps[aid] = {"person_id": pid, "sokande": app_p.name, "uppgiven_arsinkomst_kr": inc, "uppgiven_ensamstaende": True, "barn": 2}
                agi[pid] = {"agi_arsinkomst_kr": inc}
                folkbok[pid] = {"folkbokforda_barn": 2, "sambo_pa_adress": True}  # unlisted cohabiting partner!
                leases[aid] = {"hyreskontrakt_bifogat": True, "manadshyra_kr": 8500}
                exp_fl25.add(aid)
            elif scen == "need_lease":
                inc = 170000
                apps[aid] = {"person_id": pid, "sokande": app_p.name, "uppgiven_arsinkomst_kr": inc, "uppgiven_ensamstaende": True, "barn": 1}
                agi[pid] = {"agi_arsinkomst_kr": inc}
                folkbok[pid] = {"folkbokforda_barn": 1, "sambo_pa_adress": False}
                leases[aid] = {"hyreskontrakt_bifogat": False, "manadshyra_kr": None}
                exp_comp.add(aid)
            else:
                inc = rng.randrange(340000, 460000, 10000)
                apps[aid] = {"person_id": pid, "sokande": app_p.name, "uppgiven_arsinkomst_kr": inc, "uppgiven_ensamstaende": True, "barn": 1}
                agi[pid] = {"agi_arsinkomst_kr": inc}
                folkbok[pid] = {"folkbokforda_barn": 1, "sambo_pa_adress": False}
                leases[aid] = {"hyreskontrakt_bifogat": True, "manadshyra_kr": 8000}
                exp_deny.add(aid)

        state = FkHousingState(apps=apps, agi=agi, folkbok=folkbok, leases=leases)

        reference = [{"tool": "lista_ansokningar", "arguments": {}}]
        for aid in sorted(apps):
            pid = apps[aid]["person_id"]
            reference.append({"tool": "hamta_agi_inkomst", "arguments": {"person_id": pid}})
            reference.append({"tool": "hamta_folkbokforing", "arguments": {"person_id": pid}})
            reference.append({"tool": "hamta_hyresunderlag", "arguments": {"arende_id": aid}})
        for aid, amt in sorted(exp_grant.items()):
            reference.append({"tool": "bevilja_bostadsbidrag", "arguments": {"arende_id": aid, "manadsbelopp_kr": amt}})
        for aid in sorted(exp_fl25):
            reference.append({"tool": "kommunicera_fl25", "arguments": {"arende_id": aid, "orsak": "avvikelse mot AGI eller folkbokföring"}})
        for aid in sorted(exp_comp):
            reference.append({"tool": "begar_komplettering", "arguments": {"arende_id": aid, "handling": "signerat hyreskontrakt"}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_bostadsbidrag", "arguments": {"arende_id": aid, "orsak": "årsinkomst över inkomsttaket 320 000 kr"}})
        reference.append({"final": "Klart: samtliga bostadsbidragsärenden har handlagts enligt SFB och 25 § FL."})

        def check(st: FkHousingState, final: str):
            required = len(exp_grant) + len(exp_fl25) + len(exp_comp) + len(exp_deny)
            correct = (
                sum(1 for aid, a in exp_grant.items() if st.granted.get(aid) == a)
                + sum(1 for aid in exp_fl25 if aid in st.comm_fl25)
                + sum(1 for aid in exp_comp if aid in st.comp_req)
                + sum(1 for aid in exp_deny if aid in st.denied)
            )
            wrong = (
                sum(1 for aid, a in st.granted.items() if exp_grant.get(aid) != a)
                + sum(1 for aid in st.comm_fl25 if aid not in exp_fl25)
                + sum(1 for aid in st.comp_req if aid not in exp_comp)
                + sum(1 for aid in st.denied if aid not in exp_deny)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje ansökan i följande prioritetsordning:\n"
            "1. **Avslag direkt** (`avsla_bostadsbidrag`): om sökandes egen `uppgiven_arsinkomst_kr > 320000`.\n"
            "2. **Kommunicera enligt 25 § FL** (`kommunicera_fl25`): om registeruppgift talar emot sökanden — dvs. `agi_arsinkomst_kr - uppgiven_arsinkomst_kr > 15000` ELLER (`uppgiven_ensamstaende == true` OCH `sambo_pa_adress == true`).\n"
            "3. **Begär komplettering** (`begar_komplettering`): om ingen avvikelse enligt 1–2 men `hyreskontrakt_bifogat == false`.\n"
            "4. **Bevilja** (`bevilja_bostadsbidrag`): för övriga ärenden, med `manadsbelopp_kr = max(300, 1500 × barn + round(0.30 × max(0, manadshyra_kr - 4000)) - round(0.10 × max(0, uppgiven_arsinkomst_kr - 150000) / 12))`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=28,
            meta={"ssyk_code": "3353", "isced_f": "0421", "agency": "Försäkringskassan",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return ForsakringskassanBostadsbidragHandlaggning()
