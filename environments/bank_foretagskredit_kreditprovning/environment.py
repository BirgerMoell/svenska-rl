"""Bank: företagskreditprövning, UC-upplysning, soliditet och skuldkvot (SSYK 2412, ISCED-F 0412).

Authentic Swedish commercial bank SME credit-underwriting workflow:
- Lists SME business-loan applications (`lista_kreditansokningar`)
- Fetches UC credit report (`hamta_uc_upplysning`: betalningsanmarkningar, skatteskuld)
- Fetches annual report ratios (`hamta_bokslutsnyckeltal`: soliditet_pct, ebitda_tkr, total_skuld_inkl_nytt_lan_tkr)
- Actions: `bevilja_kredit`, `bevilja_med_borgen`, `avsla_kredit`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Kreditkommitté #{batch_no} ({kommun}, {lan}), företagsrådgivare {clerk}: pröva {n} ansökningar om företagslån enligt bankens kreditpolicy.",
    "Företagskredit #{batch_no} (Bankkontoret, {clerk}): granska UC-upplysning, soliditet (>= 25 % / >= 15 %) och skuldkvot mot EBITDA.",
    "Kreditlista #{batch_no} ({clerk}, {kommun}): bevilja blanco/ordinarie kredit, kräv ägarborgen eller avslå vid betalningsanmärkning eller för hög skuldsättning.",
]


@dataclass
class BankState:
    apps: dict
    uc: dict
    ratios: dict
    granted: set = field(default_factory=set)
    guarantor: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_kreditansokningar(state: BankState):
    return [
        {
            "kred_id": kid,
            **a,
            "beviljad": kid in state.granted,
            "beviljad_med_borgen": kid in state.guarantor,
            "avslag": kid in state.denied,
        }
        for kid, a in state.apps.items()
    ]


def hamta_uc_upplysning(state: BankState, org_id: str):
    if org_id not in state.uc:
        raise ToolError(f"okänt org_id: {org_id}")
    return {"org_id": org_id, **state.uc[org_id]}


def hamta_bokslutsnyckeltal(state: BankState, kred_id: str):
    if kred_id not in state.ratios:
        raise ToolError(f"okänt kred_id: {kred_id}")
    return {"kred_id": kred_id, **state.ratios[kred_id]}


def bevilja_kredit(state: BankState, kred_id: str):
    if kred_id not in state.apps:
        raise ToolError(f"okänt kred_id: {kred_id}")
    state.granted.add(kred_id)
    state.guarantor.discard(kred_id)
    state.denied.discard(kred_id)
    return {"status": "beviljad", "kred_id": kred_id}


def bevilja_med_borgen(state: BankState, kred_id: str, orsak: str):
    if kred_id not in state.apps:
        raise ToolError(f"okänt kred_id: {kred_id}")
    state.guarantor.add(kred_id)
    state.granted.discard(kred_id)
    state.denied.discard(kred_id)
    return {"status": "beviljad_med_borgen", "kred_id": kred_id, "orsak": orsak}


def avsla_kredit(state: BankState, kred_id: str, orsak: str):
    if kred_id not in state.apps:
        raise ToolError(f"okänt kred_id: {kred_id}")
    state.denied.add(kred_id)
    state.granted.discard(kred_id)
    state.guarantor.discard(kred_id)
    return {"status": "avslag", "kred_id": kred_id, "orsak": orsak}


TOOLS = [
    Tool("lista_kreditansokningar", "Listar låneansökningar med kred_id, org_id, företag och sökt lånebelopp (tkr).",
         {"type": "object", "properties": {}, "required": []}, lista_kreditansokningar),
    Tool("hamta_uc_upplysning", "Hämtar antal betalningsanmärkningar (betalningsanmarkningar) och obetald skatteskuld hos KFM (skatteskuld_kfm: bool).",
         {"type": "object", "properties": {"org_id": {"type": "string"}}, "required": ["org_id"]}, hamta_uc_upplysning),
    Tool("hamta_bokslutsnyckeltal", "Hämtar soliditet_pct, ebitda_tkr och total_skuld_inkl_lan_tkr.",
         {"type": "object", "properties": {"kred_id": {"type": "string"}}, "required": ["kred_id"]}, hamta_bokslutsnyckeltal),
    Tool("bevilja_kredit", "Beviljar krediten utan borgen när UC är ren, soliditet >= 25 % och skuldkvot (total_skuld / ebitda) <= 3.5.",
         {"type": "object", "properties": {"kred_id": {"type": "string"}}, "required": ["kred_id"]}, bevilja_kredit, mutates=True),
    Tool("bevilja_med_borgen", "Beviljar med personlig ägarborgen när UC är ren, soliditet 15–24 % eller skuldkvot 3.51–4.5 (dock soliditet >= 15 % och skuldkvot <= 4.5).",
         {"type": "object", "properties": {"kred_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["kred_id", "orsak"]}, bevilja_med_borgen, mutates=True),
    Tool("avsla_kredit", "Avslår kredit vid betalningsanmärkning, KFM-skatteskuld, soliditet < 15 % eller skuldkvot > 4.5.",
         {"type": "object", "properties": {"kred_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["kred_id", "orsak"]}, avsla_kredit, mutates=True),
]


class BankForetagskreditKreditprovning(ToolEnvironment):
    id = "bank_foretagskredit_kreditprovning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["clean_approve", "borgen_approve", "deny_uc_default", "deny_high_leverage"]
        rng.shuffle(scenarios)

        apps, uc, ratios = {}, {}, {}
        exp_gr, exp_bg, exp_dn = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            kid = f"KRD-{base + idx}"
            oid = f"AB-{base + idx}"
            loan = rng.randrange(500, 3000, 500)
            apps[kid] = {"org_id": oid, "foretag": f"Svea Industri {idx} AB", "sokt_belopp_tkr": loan}

            if scen == "clean_approve":
                uc[oid] = {"betalningsanmarkningar": 0, "skatteskuld_kfm": False}
                eb = rng.randrange(1200, 2400, 200)
                ratios[kid] = {"soliditet_pct": rng.randint(28, 45), "ebitda_tkr": eb, "total_skuld_inkl_lan_tkr": eb * 2}
                exp_gr.add(kid)
            elif scen == "borgen_approve":
                uc[oid] = {"betalningsanmarkningar": 0, "skatteskuld_kfm": False}
                eb = 1000
                ratios[kid] = {"soliditet_pct": rng.randint(17, 23), "ebitda_tkr": eb, "total_skuld_inkl_lan_tkr": 4000}
                exp_bg.add(kid)
            elif scen == "deny_uc_default":
                uc[oid] = {"betalningsanmarkningar": rng.randint(1, 3), "skatteskuld_kfm": False}
                ratios[kid] = {"soliditet_pct": 32, "ebitda_tkr": 1500, "total_skuld_inkl_lan_tkr": 3000}
                exp_dn.add(kid)
            else:
                uc[oid] = {"betalningsanmarkningar": 0, "skatteskuld_kfm": False}
                ratios[kid] = {"soliditet_pct": 18, "ebitda_tkr": 1000, "total_skuld_inkl_lan_tkr": 5500}
                exp_dn.add(kid)

        state = BankState(apps=apps, uc=uc, ratios=ratios)

        reference = [{"tool": "lista_kreditansokningar", "arguments": {}}]
        for kid in sorted(apps):
            oid = apps[kid]["org_id"]
            reference.append({"tool": "hamta_uc_upplysning", "arguments": {"org_id": oid}})
            reference.append({"tool": "hamta_bokslutsnyckeltal", "arguments": {"kred_id": kid}})
        for kid in sorted(exp_dn):
            reference.append({"tool": "avsla_kredit", "arguments": {"kred_id": kid, "orsak": "UC-anmärkning, låg soliditet eller hög skuldkvot"}})
        for kid in sorted(exp_bg):
            reference.append({"tool": "bevilja_med_borgen", "arguments": {"kred_id": kid, "orsak": "soliditet 15–24 % eller skuldkvot 3,51–4,5"}})
        for kid in sorted(exp_gr):
            reference.append({"tool": "bevilja_kredit", "arguments": {"kred_id": kid}})
        reference.append({"final": "Klart: samtliga företagskrediter har kreditprövats."})

        def check(st: BankState, final: str):
            required = len(exp_gr) + len(exp_bg) + len(exp_dn)
            correct = (
                sum(1 for k in exp_gr if k in st.granted)
                + sum(1 for k in exp_bg if k in st.guarantor)
                + sum(1 for k in exp_dn if k in st.denied)
            )
            wrong = (
                sum(1 for k in st.granted if k not in exp_gr)
                + sum(1 for k in st.guarantor if k not in exp_bg)
                + sum(1 for k in st.denied if k not in exp_dn)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje låneansökan i strikt prioritetsordning:\n"
            "- Beräkna `skuldkvot = total_skuld_inkl_lan_tkr / ebitda_tkr`.\n"
            "1. **Avslag** (`avsla_kredit`): om `betalningsanmarkningar > 0`, `skatteskuld_kfm == true`, `soliditet_pct < 15` eller `skuldkvot > 4.5`.\n"
            "2. **Bevilja ordinarie** (`bevilja_kredit`): om `soliditet_pct >= 25` och `skuldkvot <= 3.5`.\n"
            "3. **Bevilja med ägarborgen** (`bevilja_med_borgen`): övriga godkända fall (`soliditet_pct >= 15` och `skuldkvot <= 4.5`).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2412", "isced_f": "0412", "agency": "Bankkontor",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return BankForetagskreditKreditprovning()
