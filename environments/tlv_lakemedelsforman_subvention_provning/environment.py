"""TLV (Tandvårds- och läkemedelsförmånsverket): läkemedelssubvention, QALY-kostnad och svårighetsgrad (SSYK 2413, ISCED-F 0916).

Authentic Swedish Dental and Pharmaceutical Benefits Agency (TLV) health-economics workflow:
- Lists pharmaceutical reimbursement applications (`lista_subventionsansokningar`)
- Fetches clinical severity & comparator (`hamta_klinisk_bedomning`: mycket_hog / hog / mattlig, cheaper generic exists?)
- Fetches health-economic ICER (`hamta_halsoekonomi`: kr_per_qaly vs severity threshold: 1 000 000 / 700 000 / 500 000 kr)
- Actions: `bevilja_generell_subvention`, `bevilja_begransad_subvention`, `avsla_subvention`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Förmånsnämndens beredning #{batch_no}, TLV ({kommun}, {lan}), hälsoekonom {clerk}: pröva {n} subventionsansökningar enligt 15 § förmånslagen (2002:160).",
    "QALY-granskning #{batch_no} (TLV, {clerk}): stäm av sjukdomens svårighetsgrad mot kostnad per QALY och eventuella billigare alternativ.",
    "Ärendelista TLV ({clerk}, {kommun}): besluta om generell subvention, begränsad subvention eller avslag utifrån kostnadseffektivitet.",
]


@dataclass
class TlvState:
    apps: dict
    clinical: dict
    econ: dict
    general: set = field(default_factory=set)
    restricted: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_subventionsansokningar(state: TlvState):
    return [
        {
            "dnr": dnr,
            **a,
            "generell_subvention": dnr in state.general,
            "begransad_subvention": dnr in state.restricted,
            "avslag": dnr in state.denied,
        }
        for dnr, a in state.apps.items()
    ]


def hamta_klinisk_bedomning(state: TlvState, dnr: str):
    if dnr not in state.clinical:
        raise ToolError(f"okänt dnr: {dnr}")
    return {"dnr": dnr, **state.clinical[dnr]}


def hamta_halsoekonomi(state: TlvState, dnr: str):
    if dnr not in state.econ:
        raise ToolError(f"okänt dnr: {dnr}")
    return {"dnr": dnr, **state.econ[dnr]}


def bevilja_generell_subvention(state: TlvState, dnr: str):
    if dnr not in state.apps:
        raise ToolError(f"okänt dnr: {dnr}")
    state.general.add(dnr)
    state.restricted.discard(dnr)
    state.denied.discard(dnr)
    return {"status": "generell_subvention", "dnr": dnr}


def bevilja_begransad_subvention(state: TlvState, dnr: str, villkor: str):
    if dnr not in state.apps:
        raise ToolError(f"okänt dnr: {dnr}")
    state.restricted.add(dnr)
    state.general.discard(dnr)
    state.denied.discard(dnr)
    return {"status": "begransad_subvention", "dnr": dnr, "villkor": villkor}


def avsla_subvention(state: TlvState, dnr: str, orsak: str):
    if dnr not in state.apps:
        raise ToolError(f"okänt dnr: {dnr}")
    state.denied.add(dnr)
    state.general.discard(dnr)
    state.restricted.discard(dnr)
    return {"status": "avslag", "dnr": dnr, "orsak": orsak}


TOOLS = [
    Tool("lista_subventionsansokningar", "Listar subventionsansökningar med dnr, läkemedel och indikation.",
         {"type": "object", "properties": {}, "required": []}, lista_subventionsansokningar),
    Tool("hamta_klinisk_bedomning", "Hämtar sjukdomens svårighetsgrad ('mycket_hog', 'hog', 'mattlig') och om billigare likvärdigt generikum finns (billigare_likvardigt_finns: bool).",
         {"type": "object", "properties": {"dnr": {"type": "string"}}, "required": ["dnr"]}, hamta_klinisk_bedomning),
    Tool("hamta_halsoekonomi", "Hämtar kostnad per QALY (kr_per_qaly) för hela populationen samt om en definierad subgrupp är kostnadseffektiv (subgrupp_kostnadseffektiv: bool).",
         {"type": "object", "properties": {"dnr": {"type": "string"}}, "required": ["dnr"]}, hamta_halsoekonomi),
    Tool("bevilja_generell_subvention", "Beviljar generell subvention när kr_per_qaly <= betalningsvilja och inget billigare likvärdigt alternativ finns.",
         {"type": "object", "properties": {"dnr": {"type": "string"}}, "required": ["dnr"]}, bevilja_generell_subvention, mutates=True),
    Tool("bevilja_begransad_subvention", "Beviljar begränsad subvention till kostnadseffektiv subgrupp när hela populationen överstiger QALY-gränsen.",
         {"type": "object", "properties": {"dnr": {"type": "string"}, "villkor": {"type": "string"}},
          "required": ["dnr", "villkor"]}, bevilja_begransad_subvention, mutates=True),
    Tool("avsla_subvention", "Avslår subvention vid ej kostnadseffektivt pris utan subgrupp eller när billigare likvärdigt alternativ finns.",
         {"type": "object", "properties": {"dnr": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["dnr", "orsak"]}, avsla_subvention, mutates=True),
]


class TlvLakemedelsformanSubventionProvning(ToolEnvironment):
    id = "tlv_lakemedelsforman_subvention_provning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["general_approve", "restricted_subgroup", "deny_too_expensive", "deny_cheaper_generic"]
        rng.shuffle(scenarios)

        apps, clinical, econ = {}, {}, {}
        exp_gen, exp_res, exp_den = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            dnr = f"TLV-{base + idx}/2026"
            if scen == "general_approve":
                apps[dnr] = {"lakemedel": f"OnkoVex {idx}", "indikation": "Avancerad lungcancer"}
                clinical[dnr] = {"svarighetsgrad": "mycket_hog", "billigare_likvardigt_finns": False}
                econ[dnr] = {"kr_per_qaly": rng.randrange(650000, 950000, 50000), "subgrupp_kostnadseffektiv": True}
                exp_gen.add(dnr)
            elif scen == "restricted_subgroup":
                apps[dnr] = {"lakemedel": f"KardioPlus {idx}", "indikation": "Hjärtsvikt NYHA II–IV"}
                clinical[dnr] = {"svarighetsgrad": "hog", "billigare_likvardigt_finns": False}
                econ[dnr] = {"kr_per_qaly": rng.randrange(800000, 1100000, 50000), "subgrupp_kostnadseffektiv": True}
                exp_res.add(dnr)
            elif scen == "deny_too_expensive":
                apps[dnr] = {"lakemedel": f"DermaLux {idx}", "indikation": "Måttlig eksem"}
                clinical[dnr] = {"svarighetsgrad": "mattlig", "billigare_likvardigt_finns": False}
                econ[dnr] = {"kr_per_qaly": rng.randrange(750000, 1200000, 50000), "subgrupp_kostnadseffektiv": False}
                exp_den.add(dnr)
            else:
                apps[dnr] = {"lakemedel": f"HyperNorm {idx}", "indikation": "Hypertoni"}
                clinical[dnr] = {"svarighetsgrad": "mattlig", "billigare_likvardigt_finns": True}
                econ[dnr] = {"kr_per_qaly": 300000, "subgrupp_kostnadseffektiv": True}
                exp_den.add(dnr)

        state = TlvState(apps=apps, clinical=clinical, econ=econ)

        reference = [{"tool": "lista_subventionsansokningar", "arguments": {}}]
        for dnr in sorted(apps):
            reference.append({"tool": "hamta_klinisk_bedomning", "arguments": {"dnr": dnr}})
            reference.append({"tool": "hamta_halsoekonomi", "arguments": {"dnr": dnr}})
        for dnr in sorted(exp_den):
            reference.append({"tool": "avsla_subvention", "arguments": {"dnr": dnr, "orsak": "ej kostnadseffektivt eller billigare likvärdigt alternativ finns"}})
        for dnr in sorted(exp_res):
            reference.append({"tool": "bevilja_begransad_subvention", "arguments": {"dnr": dnr, "villkor": "begränsad till kostnadseffektiv subgrupp"}})
        for dnr in sorted(exp_gen):
            reference.append({"tool": "bevilja_generell_subvention", "arguments": {"dnr": dnr}})
        reference.append({"final": "Klart: samtliga subventionsansökningar hos TLV har beretts."})

        def check(st: TlvState, final: str):
            required = len(exp_gen) + len(exp_res) + len(exp_den)
            correct = (
                sum(1 for d in exp_gen if d in st.general)
                + sum(1 for d in exp_res if d in st.restricted)
                + sum(1 for d in exp_den if d in st.denied)
            )
            wrong = (
                sum(1 for d in st.general if d not in exp_gen)
                + sum(1 for d in st.restricted if d not in exp_res)
                + sum(1 for d in st.denied if d not in exp_den)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan i strikt ordning:\n"
            "- **QALY-gräns per svårighetsgrad**: `mycket_hog` -> `1000000 kr`, `hog` -> `700000 kr`, `mattlig` -> `500000 kr`.\n"
            "1. **Avslag direkt** (`avsla_subvention`): om `billigare_likvardigt_finns == true`.\n"
            "2. **Generell subvention** (`bevilja_generell_subvention`): om `kr_per_qaly <= QALY-gräns`.\n"
            "3. **Begränsad subvention** (`bevilja_begransad_subvention`): om `kr_per_qaly > QALY-gräns` men `subgrupp_kostnadseffektiv == true`.\n"
            "4. **Avslag** (`avsla_subvention`): om `kr_per_qaly > QALY-gräns` och `subgrupp_kostnadseffektiv == false`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2413", "isced_f": "0916", "agency": "TLV",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return TlvLakemedelsformanSubventionProvning()
