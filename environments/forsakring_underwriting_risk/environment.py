"""Försäkringsunderwriting: riskregister, skadehistorik och prissättning (SSYK 3321, ISCED-F 0416).

Grounded in `task_catalogue` blueprint `3321-03` (Försäkringssäljare och
försäkringsrådgivare: "Utreda och bedöma risker i ansökningar för att fastställa
premier och villkor") + `naiss-se/swedish-personas-v3`.

Deep 7-tool underwriting workflow requiring cross-referencing 4 tables:
- Applications (`lista_ansokningar`)
- Claims history (`hamta_skadehistorik`)
- Property & credit risk register (`hamta_riskregister`)
- Tariff table (`hamta_tariff`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Underwriting-kö #{batch_no} ({kommun}, {lan}), försäkringsrådgivare {uw}: riskbedöm och prissätt {n} nya fastighets- och villaförsäkringar.",
    "Nyteckningsärenden #{batch_no} ({uw}, {kommun}): korsgranska skadehistorik, översvämningszon, brandlarm och betalningsanmärkningar mot tariffen.",
    "Riskbedömning bostadsförsäkring ({uw}, {kommun}): fastställ standardpremie, förhöjd riskpremie/självrisk eller avslag enligt bolagets riktlinjer.",
]


@dataclass
class UnderwritingState:
    apps: dict
    claims: dict
    risks: dict
    tariffs: dict
    standard: dict = field(default_factory=dict)          # ansokan_id -> arspremie_kr
    loaded: dict = field(default_factory=dict)            # ansokan_id -> (arspremie_kr, sjalvrisk_kr)
    declined: set = field(default_factory=set)            # {ansokan_id}


def lista_ansokningar(state: UnderwritingState):
    return [
        {
            "ansokan_id": aid,
            **a,
            "beviljad_standard": state.standard.get(aid),
            "beviljad_forhojd": state.loaded.get(aid),
            "avslagen": aid in state.declined,
        }
        for aid, a in state.apps.items()
    ]


def hamta_skadehistorik(state: UnderwritingState, kund_id: str):
    if kund_id not in state.claims:
        raise ToolError(f"okänd kund_id: {kund_id}")
    return {"kund_id": kund_id, **state.claims[kund_id]}


def hamta_riskregister(state: UnderwritingState, fastighet_id: str):
    if fastighet_id not in state.risks:
        raise ToolError(f"okänd fastighet_id: {fastighet_id}")
    return {"fastighet_id": fastighet_id, **state.risks[fastighet_id]}


def hamta_tariff(state: UnderwritingState, produkt: str):
    if produkt not in state.tariffs:
        raise ToolError(f"okänd produkt: {produkt}")
    return {"produkt": produkt, **state.tariffs[produkt]}


def bevilja_standard(state: UnderwritingState, ansokan_id: str, arspremie_kr: int):
    if ansokan_id not in state.apps:
        raise ToolError(f"okänd ansokan_id: {ansokan_id}")
    state.standard[ansokan_id] = int(arspremie_kr)
    state.loaded.pop(ansokan_id, None)
    state.declined.discard(ansokan_id)
    return {"status": "beviljad_standard", "ansokan_id": ansokan_id, "arspremie_kr": int(arspremie_kr)}


def bevilja_med_forhojd_sjalvrisk(state: UnderwritingState, ansokan_id: str, arspremie_kr: int, sjalvrisk_kr: int):
    if ansokan_id not in state.apps:
        raise ToolError(f"okänd ansokan_id: {ansokan_id}")
    state.loaded[ansokan_id] = (int(arspremie_kr), int(sjalvrisk_kr))
    state.standard.pop(ansokan_id, None)
    state.declined.discard(ansokan_id)
    return {"status": "beviljad_forhojd", "ansokan_id": ansokan_id, "arspremie_kr": int(arspremie_kr), "sjalvrisk_kr": int(sjalvrisk_kr)}


def avsla_ansokan(state: UnderwritingState, ansokan_id: str, orsak: str):
    if ansokan_id not in state.apps:
        raise ToolError(f"okänd ansokan_id: {ansokan_id}")
    state.declined.add(ansokan_id)
    state.standard.pop(ansokan_id, None)
    state.loaded.pop(ansokan_id, None)
    return {"status": "avslagen", "ansokan_id": ansokan_id, "orsak": orsak}


TOOLS = [
    Tool("lista_ansokningar", "Listar inkomna försäkringsansökningar med kund_id, fastighet_id och produkt ('villa'/'fritidshus'/'foretag').",
         {"type": "object", "properties": {}, "required": []}, lista_ansokningar),
    Tool("hamta_skadehistorik", "Hämtar kundens antal skador senaste 3 åren och eventuella betalningsanmärkningar.",
         {"type": "object", "properties": {"kund_id": {"type": "string"}}, "required": ["kund_id"]}, hamta_skadehistorik),
    Tool("hamta_riskregister", "Hämtar fastighetens översvämningszon (true/false), godkänt brandlarm (true/false) och riskklass.",
         {"type": "object", "properties": {"fastighet_id": {"type": "string"}}, "required": ["fastighet_id"]}, hamta_riskregister),
    Tool("hamta_tariff", "Hämtar grundpremie (kr/år) och grundsjälvrisk (kr) för en försäkringsprodukt.",
         {"type": "object", "properties": {"produkt": {"type": "string"}}, "required": ["produkt"]}, hamta_tariff),
    Tool("bevilja_standard", "Beviljar ansökan till standardpremie (ev. med 10 % rabatt vid godkänt brandlarm).",
         {"type": "object", "properties": {"ansokan_id": {"type": "string"}, "arspremie_kr": {"type": "integer"}},
          "required": ["ansokan_id", "arspremie_kr"]}, bevilja_standard, mutates=True),
    Tool("bevilja_med_forhojd_sjalvrisk", "Beviljar med +25 % förhöjd premie och dubblad självrisk vid översvämningszon eller >= 2 skador.",
         {"type": "object", "properties": {"ansokan_id": {"type": "string"}, "arspremie_kr": {"type": "integer"}, "sjalvrisk_kr": {"type": "integer"}},
          "required": ["ansokan_id", "arspremie_kr", "sjalvrisk_kr"]}, bevilja_med_forhojd_sjalvrisk, mutates=True),
    Tool("avsla_ansokan", "Avslår ansökan vid betalningsanmärkningar >= 2 eller saknat brandlarm i hög riskklass ('hog').",
         {"type": "object", "properties": {"ansokan_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["ansokan_id", "orsak"]}, avsla_ansokan, mutates=True),
]


class ForsakringUnderwritingRisk(ToolEnvironment):
    id = "forsakring_underwriting_risk"

    def generate(self, rng):
        uw = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        tariffs = {
            "villa": {"grundpremie_kr": rng.choice([6000, 7200, 8000]), "grundsjalvrisk_kr": 3000},
            "fritidshus": {"grundpremie_kr": rng.choice([4000, 4800, 5200]), "grundsjalvrisk_kr": 3000},
            "foretag": {"grundpremie_kr": rng.choice([12000, 14000, 16000]), "grundsjalvrisk_kr": 5000},
        }

        scenarios = ["std_alarm", "loaded_flood", "loaded_claims", "decline_credit", "decline_highrisk"]
        rng.shuffle(scenarios)

        apps, claims, risks = {}, {}, {}
        exp_std, exp_load, exp_dec = {}, {}, set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"UW-{base + idx}"
            kid = f"KND-{base + idx}"
            fid = f"FST-{base + idx}"
            cust = sample_persona(rng, split=self._split)
            if scen == "std_alarm":
                prod = "villa"
                apps[aid] = {"kund_id": kid, "kund": cust.name, "fastighet_id": fid, "produkt": prod}
                claims[kid] = {"skador_3_ar": rng.choice([0, 1]), "betalningsanmarkningar": 0}
                risks[fid] = {"oversvamningszon": False, "godkant_brandlarm": True, "riskklass": "normal"}
                exp_std[aid] = round(tariffs[prod]["grundpremie_kr"] * 0.90)
            elif scen == "loaded_flood":
                prod = "fritidshus"
                apps[aid] = {"kund_id": kid, "kund": cust.name, "fastighet_id": fid, "produkt": prod}
                claims[kid] = {"skador_3_ar": 0, "betalningsanmarkningar": 0}
                risks[fid] = {"oversvamningszon": True, "godkant_brandlarm": False, "riskklass": "normal"}
                exp_load[aid] = (round(tariffs[prod]["grundpremie_kr"] * 1.25), tariffs[prod]["grundsjalvrisk_kr"] * 2)
            elif scen == "loaded_claims":
                prod = "villa"
                apps[aid] = {"kund_id": kid, "kund": cust.name, "fastighet_id": fid, "produkt": prod}
                claims[kid] = {"skador_3_ar": rng.choice([2, 3]), "betalningsanmarkningar": 1}
                risks[fid] = {"oversvamningszon": False, "godkant_brandlarm": False, "riskklass": "normal"}
                exp_load[aid] = (round(tariffs[prod]["grundpremie_kr"] * 1.25), tariffs[prod]["grundsjalvrisk_kr"] * 2)
            elif scen == "decline_credit":
                prod = "villa"
                apps[aid] = {"kund_id": kid, "kund": cust.name, "fastighet_id": fid, "produkt": prod}
                claims[kid] = {"skador_3_ar": 0, "betalningsanmarkningar": rng.choice([2, 3])}
                risks[fid] = {"oversvamningszon": False, "godkant_brandlarm": True, "riskklass": "normal"}
                exp_dec.add(aid)
            else:
                prod = "foretag"
                apps[aid] = {"kund_id": kid, "kund": cust.name, "fastighet_id": fid, "produkt": prod}
                claims[kid] = {"skador_3_ar": 0, "betalningsanmarkningar": 0}
                risks[fid] = {"oversvamningszon": False, "godkant_brandlarm": False, "riskklass": "hog"}
                exp_dec.add(aid)

        state = UnderwritingState(apps=apps, claims=claims, risks=risks, tariffs=tariffs)

        reference = [{"tool": "lista_ansokningar", "arguments": {}}]
        for prod in sorted({a["produkt"] for a in apps.values()}):
            reference.append({"tool": "hamta_tariff", "arguments": {"produkt": prod}})
        for aid in sorted(apps):
            reference.append({"tool": "hamta_skadehistorik", "arguments": {"kund_id": apps[aid]["kund_id"]}})
            reference.append({"tool": "hamta_riskregister", "arguments": {"fastighet_id": apps[aid]["fastighet_id"]}})
        for aid, prem in sorted(exp_std.items()):
            reference.append({"tool": "bevilja_standard", "arguments": {"ansokan_id": aid, "arspremie_kr": prem}})
        for aid, (prem, ded) in sorted(exp_load.items()):
            reference.append({"tool": "bevilja_med_forhojd_sjalvrisk", "arguments": {"ansokan_id": aid, "arspremie_kr": prem, "sjalvrisk_kr": ded}})
        for aid in sorted(exp_dec):
            reference.append({"tool": "avsla_ansokan", "arguments": {"ansokan_id": aid, "orsak": "betalningsanmärkningar eller saknat brandlarm i hög riskklass"}})
        reference.append({"final": "Klart: alla försäkringsansökningar är riskbedömda och prissatta."})

        def check(st: UnderwritingState, final: str):
            required = len(exp_std) + len(exp_load) + len(exp_dec)
            correct = (
                sum(1 for aid, p in exp_std.items() if st.standard.get(aid) == p)
                + sum(1 for aid, v in exp_load.items() if st.loaded.get(aid) == v)
                + sum(1 for aid in exp_dec if aid in st.declined)
            )
            wrong = (
                sum(1 for aid, p in st.standard.items() if exp_std.get(aid) != p)
                + sum(1 for aid, v in st.loaded.items() if exp_load.get(aid) != v)
                + sum(1 for aid in st.declined if aid not in exp_dec)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(uw=uw.name, kommun=uw.kommun, lan=uw.lan, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Bedöm varje ansökan i följande prioritetsordning:\n"
            "1. **Avslag** (`avsla_ansokan`): om `betalningsanmarkningar >= 2` ELLER (`riskklass == \"hog\"` OCH `godkant_brandlarm == false`).\n"
            "2. **Förhöjd risk** (`bevilja_med_forhojd_sjalvrisk`): om ansökan passerar steg 1 OCH (`oversvamningszon == true` ELLER `skador_3_ar >= 2`). Sätt `arspremie_kr = round(grundpremie_kr × 1.25)` och `sjalvrisk_kr = grundsjalvrisk_kr × 2`.\n"
            "3. **Standard** (`bevilja_standard`): i övriga fall. Om `godkant_brandlarm == true`, ge 10 % rabatt (`round(grundpremie_kr × 0.90)`), annars `grundpremie_kr`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "3321", "isced_f": "0416", "task_catalogue_id": "3321-03",
                  "persona_uuids": [uw.uuid], "level": "hard"},
        )


def create():
    return ForsakringUnderwritingRisk()
