"""PRV (Patent- och registreringsverket): varumärkesgranskning, särskiljningsförmåga och förväxlingshinder (SSYK 2619, ISCED-F 0421).

Authentic Swedish Intellectual Property Office (PRV) trademark examination workflow:
- Lists trademark applications (`lista_varumarkesansokningar`)
- Checks distinctiveness under 2 kap. 5 § Varumärkeslagen (`hamta_sarskiljningsbedomning`)
- Searches Swedish/EUIPO prior-mark register (`hamta_registerhinder`: identical/confusingly similar in overlapping Nice class)
- Actions: `godkann_registrering`, `forelaggande_registerhinder`, `avsla_saknar_sarskiljning`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Varumärkesbunt #{batch_no}, PRV ({kommun}, {lan}), jurist {clerk}: granska {n} varumärkesansökningar enligt 2 kap. varumärkeslagen (VML).",
    "PRV-granskning #{batch_no} ({clerk}): pröva absoluta hinder (särskiljningsförmåga) och relativa registerhinder i Svensk Varumärkesdatabas/EUIPO.",
    "Ärendelista PRV ({clerk}, {kommun}): godkänn registrerbara varumärken, skicka föreläggande vid förväxlingshinder eller avslå beskrivande märken.",
]


@dataclass
class PrvState:
    apps: dict
    distinct: dict
    conflicts: dict
    registered: set = field(default_factory=set)
    conflict_order: set = field(default_factory=set)
    refused_desc: set = field(default_factory=set)


def lista_varumarkesansokningar(state: PrvState):
    return [
        {
            "ans_nr": aid,
            **a,
            "godkand_registrering": aid in state.registered,
            "forelaggande_hinder": aid in state.conflict_order,
            "avslag_beskrivande": aid in state.refused_desc,
        }
        for aid, a in state.apps.items()
    ]


def hamta_sarskiljningsbedomning(state: PrvState, ans_nr: str):
    if ans_nr not in state.distinct:
        raise ToolError(f"okänt ans_nr: {ans_nr}")
    return {"ans_nr": ans_nr, **state.distinct[ans_nr]}


def hamta_registerhinder(state: PrvState, ans_nr: str):
    if ans_nr not in state.conflicts:
        raise ToolError(f"okänt ans_nr: {ans_nr}")
    return {"ans_nr": ans_nr, **state.conflicts[ans_nr]}


def godkann_registrering(state: PrvState, ans_nr: str):
    if ans_nr not in state.apps:
        raise ToolError(f"okänt ans_nr: {ans_nr}")
    state.registered.add(ans_nr)
    state.conflict_order.discard(ans_nr)
    state.refused_desc.discard(ans_nr)
    return {"status": "godkand_registrering", "ans_nr": ans_nr}


def forelaggande_registerhinder(state: PrvState, ans_nr: str, hinder_marke: str):
    if ans_nr not in state.apps:
        raise ToolError(f"okänt ans_nr: {ans_nr}")
    state.conflict_order.add(ans_nr)
    state.registered.discard(ans_nr)
    state.refused_desc.discard(ans_nr)
    return {"status": "forelaggande_hinder", "ans_nr": ans_nr, "hinder_marke": hinder_marke}


def avsla_saknar_sarskiljning(state: PrvState, ans_nr: str, orsak: str):
    if ans_nr not in state.apps:
        raise ToolError(f"okänt ans_nr: {ans_nr}")
    state.refused_desc.add(ans_nr)
    state.registered.discard(ans_nr)
    state.conflict_order.discard(ans_nr)
    return {"status": "avslag_beskrivande", "ans_nr": ans_nr, "orsak": orsak}


TOOLS = [
    Tool("lista_varumarkesansokningar", "Listar inkomna varumärkesansökningar med ans_nr, sökt ordmärke och Nice-klasser.",
         {"type": "object", "properties": {}, "required": []}, lista_varumarkesansokningar),
    Tool("hamta_sarskiljningsbedomning", "Bedömer absolut hinder enligt 2 kap. 5 § VML (saknar_sarskiljning: bool, inarbetat: bool).",
         {"type": "object", "properties": {"ans_nr": {"type": "string"}}, "required": ["ans_nr"]}, hamta_sarskiljningsbedomning),
    Tool("hamta_registerhinder", "Söker äldre förväxlingsbara märken i överlappande Nice-klass (forvaxlingsbart_hinder: bool, samtycke_bifogat: bool, aldre_marke).",
         {"type": "object", "properties": {"ans_nr": {"type": "string"}}, "required": ["ans_nr"]}, hamta_registerhinder),
    Tool("godkann_registrering", "Godkänner varumärket för registrering och kungörelse i Svensk Varumärkestidning.",
         {"type": "object", "properties": {"ans_nr": {"type": "string"}}, "required": ["ans_nr"]}, godkann_registrering, mutates=True),
    Tool("forelaggande_registerhinder", "Skickar föreläggande om relativt registerhinder när förväxlingsbart äldre märke finns utan samtycke.",
         {"type": "object", "properties": {"ans_nr": {"type": "string"}, "hinder_marke": {"type": "string"}},
          "required": ["ans_nr", "hinder_marke"]}, forelaggande_registerhinder, mutates=True),
    Tool("avsla_saknar_sarskiljning", "Avslår ansökan på absolut hinder när märket är enbart beskrivande och saknar inarbetning.",
         {"type": "object", "properties": {"ans_nr": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["ans_nr", "orsak"]}, avsla_saknar_sarskiljning, mutates=True),
]


class PrvVarumarkePatentGranskning(ToolEnvironment):
    id = "prv_varumarke_patent_granskning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["clean_register", "register_with_consent", "conflict_order", "refuse_descriptive"]
        rng.shuffle(scenarios)

        apps, distinct, conflicts = {}, {}, {}
        exp_reg, exp_conf, exp_desc = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"PRV-2026-{base + idx}"
            if scen == "clean_register":
                apps[aid] = {"marke": f"KRONOVEX {idx}", "nice_klasser": [9, 42]}
                distinct[aid] = {"saknar_sarskiljning": False, "inarbetat": False}
                conflicts[aid] = {"forvaxlingsbart_hinder": False, "samtycke_bifogat": False, "aldre_marke": None}
                exp_reg.add(aid)
            elif scen == "register_with_consent":
                # Prior mark exists, BUT letter of consent is attached -> register!
                apps[aid] = {"marke": f"NORDLUMEN {idx}", "nice_klasser": [11]}
                distinct[aid] = {"saknar_sarskiljning": False, "inarbetat": False}
                conflicts[aid] = {"forvaxlingsbart_hinder": True, "samtycke_bifogat": True, "aldre_marke": "NORDLUMA"}
                exp_reg.add(aid)
            elif scen == "conflict_order":
                apps[aid] = {"marke": f"SVEAPULS {idx}", "nice_klasser": [35, 36]}
                distinct[aid] = {"saknar_sarskiljning": False, "inarbetat": False}
                conflicts[aid] = {"forvaxlingsbart_hinder": True, "samtycke_bifogat": False, "aldre_marke": "SVEAPULSE (EUIPO)"}
                exp_conf.add(aid)
            else:
                apps[aid] = {"marke": "BILLIGA SKOR SVERIGE", "nice_klasser": [25, 35]}
                distinct[aid] = {"saknar_sarskiljning": True, "inarbetat": False}
                conflicts[aid] = {"forvaxlingsbart_hinder": False, "samtycke_bifogat": False, "aldre_marke": None}
                exp_desc.add(aid)

        state = PrvState(apps=apps, distinct=distinct, conflicts=conflicts)

        reference = [{"tool": "lista_varumarkesansokningar", "arguments": {}}]
        for aid in sorted(apps):
            reference.append({"tool": "hamta_sarskiljningsbedomning", "arguments": {"ans_nr": aid}})
            reference.append({"tool": "hamta_registerhinder", "arguments": {"ans_nr": aid}})
        for aid in sorted(exp_desc):
            reference.append({"tool": "avsla_saknar_sarskiljning", "arguments": {"ans_nr": aid, "orsak": "beskrivande utan inarbetning (2 kap. 5 § VML)"}})
        for aid in sorted(exp_conf):
            reference.append({"tool": "forelaggande_registerhinder", "arguments": {"ans_nr": aid, "hinder_marke": conflicts[aid]["aldre_marke"]}})
        for aid in sorted(exp_reg):
            reference.append({"tool": "godkann_registrering", "arguments": {"ans_nr": aid}})
        reference.append({"final": "Klart: samtliga varumärkesansökningar hos PRV är granskade."})

        def check(st: PrvState, final: str):
            required = len(exp_reg) + len(exp_conf) + len(exp_desc)
            correct = (
                sum(1 for a in exp_reg if a in st.registered)
                + sum(1 for a in exp_conf if a in st.conflict_order)
                + sum(1 for a in exp_desc if a in st.refused_desc)
            )
            wrong = (
                sum(1 for a in st.registered if a not in exp_reg)
                + sum(1 for a in st.conflict_order if a not in exp_conf)
                + sum(1 for a in st.refused_desc if a not in exp_desc)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan i strikt ordning:\n"
            "1. **Absolut hinder** (`avsla_saknar_sarskiljning`): om `saknar_sarskiljning == true` och `inarbetat == false`.\n"
            "2. **Relativt registerhinder** (`forelaggande_registerhinder`): om `forvaxlingsbart_hinder == true` och `samtycke_bifogat == false`.\n"
            "3. **Godkänn registrering** (`godkann_registrering`): för övriga märken (inkl. fall där äldre innehavare lämnat medgivande/samtycke).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2619", "isced_f": "0421", "agency": "PRV",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return PrvVarumarkePatentGranskning()
