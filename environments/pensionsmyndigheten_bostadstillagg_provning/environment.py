"""Pensionsmyndigheten: bostadstillägg för pensionärer, förmögenhetstillägg och 25 § FL (SSYK 3353, ISCED-F 0421).

Authentic Swedish government agency workflow (Pensionsmyndigheten):
Cross-references pensioner housing-supplement (`bostadstillägg`) applications against:
- Pension income register (`hamta_pensionsinkomst`)
- Bank capital / assets register (`hamta_formogenhet`: 15% addition above 100 000 kr!)
- Housing cost verification (`hamta_boendekostnad`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Ärendekö Pensionsmyndigheten ({kommun}, {lan}), handläggare {clerk}, bunt #{batch_no}: pröva {n} ansökningar om bostadstillägg för pensionärer enligt 101–102 kap. SFB.",
    "Bostadstilläggsgranskning #{batch_no} (Pensionsmyndigheten, {clerk}): beräkna förmögenhetstillägg (15 % över 100 000 kr), kontrollera boendekostnad och kommunicera avvikelser enligt 25 § FL.",
    "Handläggarlista Pensionsmyndigheten ({clerk}, {kommun}): fastställ månatligt bostadstillägg, begär komplettering eller avslå vid för hög bidragsgrundande inkomst.",
]


@dataclass
class PmState:
    apps: dict
    pensions: dict
    assets: dict
    housing: dict
    granted: dict = field(default_factory=dict)          # arende_id -> manadsbelopp_kr
    comm_fl25: set = field(default_factory=set)
    comp_req: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_ansokningar(state: PmState):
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


def hamta_pensionsinkomst(state: PmState, person_id: str):
    if person_id not in state.pensions:
        raise ToolError(f"okänd person_id: {person_id}")
    return {"person_id": person_id, **state.pensions[person_id]}


def hamta_formogenhet(state: PmState, person_id: str):
    if person_id not in state.assets:
        raise ToolError(f"okänd person_id: {person_id}")
    return {"person_id": person_id, **state.assets[person_id]}


def hamta_boendekostnad(state: PmState, arende_id: str):
    if arende_id not in state.housing:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.housing[arende_id]}


def bevilja_bostadstillagg(state: PmState, arende_id: str, manadsbelopp_kr: int):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if manadsbelopp_kr <= 0:
        raise ToolError("manadsbelopp_kr måste vara positivt")
    state.granted[arende_id] = int(manadsbelopp_kr)
    state.comm_fl25.discard(arende_id)
    state.comp_req.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "beviljat", "arende_id": arende_id, "manadsbelopp_kr": int(manadsbelopp_kr)}


def kommunicera_fl25(state: PmState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.comm_fl25.add(arende_id)
    state.granted.pop(arende_id, None)
    state.comp_req.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "kommunicerad_fl25", "arende_id": arende_id, "orsak": orsak}


def begar_komplettering(state: PmState, arende_id: str, handling: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.comp_req.add(arende_id)
    state.granted.pop(arende_id, None)
    state.comm_fl25.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "komplettering_begard", "arende_id": arende_id, "handling": handling}


def avsla_bostadstillagg(state: PmState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.granted.pop(arende_id, None)
    state.comm_fl25.discard(arende_id)
    state.comp_req.discard(arende_id)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_ansokningar", "Listar ansökningar om bostadstillägg med person_id och uppgiven förmögenhet (kr).",
         {"type": "object", "properties": {}, "required": []}, lista_ansokningar),
    Tool("hamta_pensionsinkomst", "Hämtar årlig allmän pension + tjänstepension (kr/år).",
         {"type": "object", "properties": {"person_id": {"type": "string"}}, "required": ["person_id"]}, hamta_pensionsinkomst),
    Tool("hamta_formogenhet", "Hämtar bankkonton och fonder från kontrolluppgift (`register_formogenhet_kr`).",
         {"type": "object", "properties": {"person_id": {"type": "string"}}, "required": ["person_id"]}, hamta_formogenhet),
    Tool("hamta_boendekostnad", "Hämtar verifierad månadshyra/avgift (kr, max tak 7 500 kr) och om hyresavi är bifogad.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_boendekostnad),
    Tool("bevilja_bostadstillagg", "Beviljar bostadstillägg med exakt beräknat månadsbelopp (kr).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "manadsbelopp_kr": {"type": "integer"}},
          "required": ["arende_id", "manadsbelopp_kr"]}, bevilja_bostadstillagg, mutates=True),
    Tool("kommunicera_fl25", "Kommunicerar enligt 25 § FL när registerförmögenheten överstiger uppgiven förmögenhet med > 20 000 kr.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, kommunicera_fl25, mutates=True),
    Tool("begar_komplettering", "Begär in saknad hyresavi innan beslut kan fattas.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "handling": {"type": "string"}},
          "required": ["arende_id", "handling"]}, begar_komplettering, mutates=True),
    Tool("avsla_bostadstillagg", "Avslår ansökan när beräknat månadsbelopp blir <= 0 kr.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_bostadstillagg, mutates=True),
]


class PensionsmyndighetenBostadstillaggProvning(ToolEnvironment):
    id = "pensionsmyndigheten_bostadstillagg_provning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["grant_with_asset_add", "comm_hidden_assets", "missing_rent_avi", "deny_high_pension"]
        rng.shuffle(scenarios)

        apps, pensions, assets, housing = {}, {}, {}, {}
        exp_grant, exp_fl25, exp_comp, exp_deny = {}, set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"PM-{base + idx}"
            pid = f"PEN-{base + idx}"
            pen = sample_persona(rng, split=self._split)

            if scen == "grant_with_asset_add":
                pension_yr = rng.randrange(135000, 165000, 5000)
                cap = rng.randrange(120000, 200000, 20000)  # > 100k -> 15% addition!
                rent = rng.randrange(5500, 7500, 500)
                bgi = pension_yr + round(0.15 * max(0, cap - 100000))
                monthly = round(0.96 * min(rent, 7500)) - round(0.62 * max(0, bgi - 125000) / 12)
                apps[aid] = {"person_id": pid, "sokande": pen.name, "uppgiven_formogenhet_kr": cap}
                pensions[pid] = {"arspension_kr": pension_yr}
                assets[pid] = {"register_formogenhet_kr": cap}
                housing[aid] = {"hyresavi_bifogad": True, "boendekostnad_kr": rent}
                exp_grant[aid] = monthly
            elif scen == "comm_hidden_assets":
                apps[aid] = {"person_id": pid, "sokande": pen.name, "uppgiven_formogenhet_kr": 40000}
                pensions[pid] = {"arspension_kr": 145000}
                assets[pid] = {"register_formogenhet_kr": rng.randrange(180000, 320000, 20000)}
                housing[aid] = {"hyresavi_bifogad": True, "boendekostnad_kr": 6500}
                exp_fl25.add(aid)
            elif scen == "missing_rent_avi":
                apps[aid] = {"person_id": pid, "sokande": pen.name, "uppgiven_formogenhet_kr": 50000}
                pensions[pid] = {"arspension_kr": 140000}
                assets[pid] = {"register_formogenhet_kr": 50000}
                housing[aid] = {"hyresavi_bifogad": False, "boendekostnad_kr": None}
                exp_comp.add(aid)
            else:
                apps[aid] = {"person_id": pid, "sokande": pen.name, "uppgiven_formogenhet_kr": 90000}
                pensions[pid] = {"arspension_kr": rng.randrange(290000, 360000, 10000)}
                assets[pid] = {"register_formogenhet_kr": 90000}
                housing[aid] = {"hyresavi_bifogad": True, "boendekostnad_kr": 6500}
                exp_deny.add(aid)

        state = PmState(apps=apps, pensions=pensions, assets=assets, housing=housing)

        reference = [{"tool": "lista_ansokningar", "arguments": {}}]
        for aid in sorted(apps):
            pid = apps[aid]["person_id"]
            reference.append({"tool": "hamta_pensionsinkomst", "arguments": {"person_id": pid}})
            reference.append({"tool": "hamta_formogenhet", "arguments": {"person_id": pid}})
            reference.append({"tool": "hamta_boendekostnad", "arguments": {"arende_id": aid}})
        for aid, amt in sorted(exp_grant.items()):
            reference.append({"tool": "bevilja_bostadstillagg", "arguments": {"arende_id": aid, "manadsbelopp_kr": amt}})
        for aid in sorted(exp_fl25):
            reference.append({"tool": "kommunicera_fl25", "arguments": {"arende_id": aid, "orsak": "registerförmögenhet överstiger uppgiven förmögenhet"}})
        for aid in sorted(exp_comp):
            reference.append({"tool": "begar_komplettering", "arguments": {"arende_id": aid, "handling": "hyresavi"}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_bostadstillagg", "arguments": {"arende_id": aid, "orsak": "för hög bidragsgrundande inkomst"}})
        reference.append({"final": "Klart: samtliga bostadstilläggsärenden har prövats enligt SFB och 25 § FL."})

        def check(st: PmState, final: str):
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
            "1. **Kommunicera 25 § FL** (`kommunicera_fl25`): om `register_formogenhet_kr - uppgiven_formogenhet_kr > 20000`.\n"
            "2. **Begär komplettering** (`begar_komplettering`): om `hyresavi_bifogad == false`.\n"
            "3. **Beräkna bidragsgrundande inkomst och månadsbelopp**:\n"
            "   - `bgi = arspension_kr + round(0.15 × max(0, register_formogenhet_kr - 100000))`\n"
            "   - `belopp = round(0.96 × min(boendekostnad_kr, 7500)) - round(0.62 × max(0, bgi - 125000) / 12)`\n"
            "   - Om `belopp > 0` -> `bevilja_bostadstillagg(belopp)`, annars `avsla_bostadstillagg`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "3353", "isced_f": "0421", "agency": "Pensionsmyndigheten",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return PensionsmyndighetenBostadstillaggProvning()
