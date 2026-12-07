"""Migrationsverket: arbetstillstånd, försörjningskrav och arbetsgivarkontroll (SSYK 3359, ISCED-F 0421).

Authentic Swedish government agency workflow (Migrationsverket):
Cross-references work-permit applications (`lista_ansokningar`) against:
- Employment offer (`hamta_anstallningserbjudande`: monthly salary vs statutory maintenance threshold 28 480 kr, 4 mandatory insurances)
- Union opinion (`hamta_fackligt_yttrande`: kollektivavtalsenliga villkor)
- Employer registry (`hamta_arbetsgivarkontroll`: 10-day Platsbanken/EURES ad, Skatteverket tax debts)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Tillståndsenheten Migrationsverket ({kommun}, {lan}), handläggare {clerk}, kö #{batch_no}: pröva {n} ansökningar om arbetstillstånd enligt 6 kap. UtlL.",
    "Arbetstillståndsärenden #{batch_no} (Migrationsverket, {clerk}): kontrollera försörjningskravet (28 480 kr/mån), fyra obligatoriska försäkringar, 10-dagars utannonsering och fackligt yttrande.",
    "Beslutsunderlag Migrationsverket ({clerk}, {kommun}): avgör beviljande, kompletteringsföreläggande till arbetsgivaren eller avslag.",
]


@dataclass
class MvState:
    apps: dict
    offers: dict
    unions: dict
    employers: dict
    granted: dict = field(default_factory=dict)          # arende_id -> manader
    comp_req: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_ansokningar(state: MvState):
    return [
        {
            "arende_id": aid,
            **a,
            "beviljat_manader": state.granted.get(aid),
            "komplettering_begard": aid in state.comp_req,
            "avslag": aid in state.denied,
        }
        for aid, a in state.apps.items()
    ]


def hamta_anstallningserbjudande(state: MvState, arende_id: str):
    if arende_id not in state.offers:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.offers[arende_id]}


def hamta_fackligt_yttrande(state: MvState, arende_id: str):
    if arende_id not in state.unions:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.unions[arende_id]}


def hamta_arbetsgivarkontroll(state: MvState, org_nr: str):
    if org_nr not in state.employers:
        raise ToolError(f"okänt org_nr: {org_nr}")
    return {"org_nr": org_nr, **state.employers[org_nr]}


def bevilja_arbetstillstand(state: MvState, arende_id: str, manader: int):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if manader <= 0 or manader > 24:
        raise ToolError("manader måste vara mellan 1 och 24")
    state.granted[arende_id] = int(manader)
    state.comp_req.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "beviljat", "arende_id": arende_id, "manader": int(manader)}


def begar_komplettering_arbetsgivare(state: MvState, arende_id: str, brist: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.comp_req.add(arende_id)
    state.granted.pop(arende_id, None)
    state.denied.discard(arende_id)
    return {"status": "komplettering_begard", "arende_id": arende_id, "brist": brist}


def avsla_arbetstillstand(state: MvState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.granted.pop(arende_id, None)
    state.comp_req.discard(arende_id)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_ansokningar", "Listar inkomna ansökningar om arbetstillstånd med org_nr, yrke och sökt avtalstid i månader (max 24 mån).",
         {"type": "object", "properties": {}, "required": []}, lista_ansokningar),
    Tool("hamta_anstallningserbjudande", "Hämtar erbjuden månadslön (kr), passets giltighetstid (månader) och om alla 4 obligatoriska försäkringar tecknats.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_anstallningserbjudande),
    Tool("hamta_fackligt_yttrande", "Hämtar fackförbundets yttrande om kollektivavtalsenliga villkor ('tillstyrker'/'avstyrker'/'ej_inkommet').",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_fackligt_yttrande),
    Tool("hamta_arbetsgivarkontroll", "Hämtar antal annonserade dagar på Platsbanken/EURES (krav >= 10) och om arbetsgivaren har skatteskulder hos Kronofogden.",
         {"type": "object", "properties": {"org_nr": {"type": "string"}}, "required": ["org_nr"]}, hamta_arbetsgivarkontroll),
    Tool("bevilja_arbetstillstand", "Beviljar arbetstillstånd för `min(24, sokt_avtalstid_manader, pass_giltighet_manader)` månader.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "manader": {"type": "integer"}},
          "required": ["arende_id", "manader"]}, bevilja_arbetstillstand, mutates=True),
    Tool("begar_komplettering_arbetsgivare", "Begär komplettering när grundkrav uppfylls men fackligt yttrande ej inkommit eller försäkringsbevis saknas.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "brist": {"type": "string"}},
          "required": ["arende_id", "brist"]}, begar_komplettering_arbetsgivare, mutates=True),
    Tool("avsla_arbetstillstand", "Avslår ansökan vid lön < 28 480 kr, utannonsering < 10 dagar, arbetsgivarskatteskuld eller fackligt avstyrkande.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_arbetstillstand, mutates=True),
]


class MigrationsverketArbetstillstandProvning(ToolEnvironment):
    id = "migrationsverket_arbetstillstand_provning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["grant_pass_cap", "deny_salary", "deny_ad_days", "deny_tax_debt", "comp_missing_ins"]
        rng.shuffle(scenarios)

        apps, offers, unions, employers = {}, {}, {}, {}
        exp_grant, exp_comp, exp_deny = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"MIG-{base + idx}"
            org = f"559{base + idx}-{1000 + idx}"
            app_p = sample_persona(rng, split=self._split)

            if scen == "grant_pass_cap":
                req_m = rng.choice([24, 24, 18])
                pass_m = rng.choice([14, 16, 20, 24])
                apps[aid] = {"org_nr": org, "sokande": app_p.name, "yrke": "Systemutvecklare", "sokt_avtalstid_manader": req_m}
                offers[aid] = {"manadslon_kr": rng.randrange(36000, 54000, 1000), "pass_giltighet_manader": pass_m, "fyra_forsakringar_ok": True}
                unions[aid] = {"yttrande": "tillstyrker"}
                employers[org] = {"annonserad_platsbanken_dagar": rng.randint(10, 21), "skatteskuld_kfm": False}
                exp_grant[aid] = min(24, req_m, pass_m)
            elif scen == "deny_salary":
                apps[aid] = {"org_nr": org, "sokande": app_p.name, "yrke": "Kökspersonal", "sokt_avtalstid_manader": 24}
                offers[aid] = {"manadslon_kr": rng.randrange(23000, 27800, 200), "pass_giltighet_manader": 36, "fyra_forsakringar_ok": True}
                unions[aid] = {"yttrande": "tillstyrker"}
                employers[org] = {"annonserad_platsbanken_dagar": 14, "skatteskuld_kfm": False}
                exp_deny.add(aid)
            elif scen == "deny_ad_days":
                apps[aid] = {"org_nr": org, "sokande": app_p.name, "yrke": "Lagerarbetare", "sokt_avtalstid_manader": 12}
                offers[aid] = {"manadslon_kr": 31000, "pass_giltighet_manader": 24, "fyra_forsakringar_ok": True}
                unions[aid] = {"yttrande": "tillstyrker"}
                employers[org] = {"annonserad_platsbanken_dagar": rng.randint(2, 8), "skatteskuld_kfm": False}
                exp_deny.add(aid)
            elif scen == "deny_tax_debt":
                apps[aid] = {"org_nr": org, "sokande": app_p.name, "yrke": "Byggnadsarbetare", "sokt_avtalstid_manader": 24}
                offers[aid] = {"manadslon_kr": 34000, "pass_giltighet_manader": 30, "fyra_forsakringar_ok": True}
                unions[aid] = {"yttrande": "tillstyrker"}
                employers[org] = {"annonserad_platsbanken_dagar": 12, "skatteskuld_kfm": True}
                exp_deny.add(aid)
            else:
                apps[aid] = {"org_nr": org, "sokande": app_p.name, "yrke": "Ingenjör", "sokt_avtalstid_manader": 24}
                offers[aid] = {"manadslon_kr": 42000, "pass_giltighet_manader": 36, "fyra_forsakringar_ok": False}
                unions[aid] = {"yttrande": rng.choice(["tillstyrker", "ej_inkommet"])}
                employers[org] = {"annonserad_platsbanken_dagar": 14, "skatteskuld_kfm": False}
                exp_comp.add(aid)

        state = MvState(apps=apps, offers=offers, unions=unions, employers=employers)

        reference = [{"tool": "lista_ansokningar", "arguments": {}}]
        for aid in sorted(apps):
            reference.append({"tool": "hamta_anstallningserbjudande", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_fackligt_yttrande", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_arbetsgivarkontroll", "arguments": {"org_nr": apps[aid]["org_nr"]}})
        for aid, m in sorted(exp_grant.items()):
            reference.append({"tool": "bevilja_arbetstillstand", "arguments": {"arende_id": aid, "manader": m}})
        for aid in sorted(exp_comp):
            reference.append({"tool": "begar_komplettering_arbetsgivare", "arguments": {"arende_id": aid, "brist": "försäkringsbevis eller fackligt yttrande saknas"}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_arbetstillstand", "arguments": {"arende_id": aid, "orsak": "bristande försörjningskrav, utannonsering eller skatteskuld"}})
        reference.append({"final": "Klart: alla arbetstillståndsärenden har prövats enligt 6 kap. UtlL."})

        def check(st: MvState, final: str):
            required = len(exp_grant) + len(exp_comp) + len(exp_deny)
            correct = (
                sum(1 for aid, m in exp_grant.items() if st.granted.get(aid) == m)
                + sum(1 for aid in exp_comp if aid in st.comp_req)
                + sum(1 for aid in exp_deny if aid in st.denied)
            )
            wrong = (
                sum(1 for aid, m in st.granted.items() if exp_grant.get(aid) != m)
                + sum(1 for aid in st.comp_req if aid not in exp_comp)
                + sum(1 for aid in st.denied if aid not in exp_deny)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan i följande prioritetsordning:\n"
            "1. **Avslag** (`avsla_arbetstillstand`): om `manadslon_kr < 28480`, ELLER `annonserad_platsbanken_dagar < 10`, ELLER `skatteskuld_kfm == true`, ELLER `yttrande == \"avstyrker\"`.\n"
            "2. **Begär komplettering** (`begar_komplettering_arbetsgivare`): om ansökan klarar steg 1 men `fyra_forsakringar_ok == false` ELLER `yttrande == \"ej_inkommet\"`.\n"
            "3. **Bevilja** (`bevilja_arbetstillstand`): för övriga, med tillståndstid = `min(24, sokt_avtalstid_manader, pass_giltighet_manader)` månader (tillstånd får aldrig överstiga passets giltighetstid eller 24 mån).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=28,
            meta={"ssyk_code": "3359", "isced_f": "0421", "agency": "Migrationsverket",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return MigrationsverketArbetstillstandProvning()
