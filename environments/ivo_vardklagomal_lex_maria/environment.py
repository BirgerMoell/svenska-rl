"""IVO: vårdklagomål, första linjens klagomål och Lex Maria-granskning (SSYK 2221, ISCED-F 0913).

Authentic Swedish government agency workflow (Inspektionen för vård och omsorg, IVO):
Cross-references incoming patient complaints and Lex Maria reports (`lista_arenden`)
against:
- Provider investigation status (`hamta_vardgivarutredning`: whether first-line provider complaint was filed, whether Lex Maria root-cause analysis & action plan are complete)
- Clinical harm assessment (`hamta_skadebedomning`: permanent severe harm / death / coercive care)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Tillsynskö IVO (Inspektionen för vård och omsorg, {kommun}, {lan}), inspektör {insp}, bunt #{batch_no}: bedöm {n} vårdklagomål och Lex Maria-anmälningar enligt PSL.",
    "Ärendeprövning IVO #{batch_no} ({insp}, {kommun}): tillämpa vårdgivarens första linjens utredningsskyldighet (7 kap. 11 § PSL) och granska Lex Maria-utredningar.",
    "Patientklagomål och Lex Maria ({insp}, IVO): hänvisa till vårdgivare, avsluta godkänd utredning, inled IVO-utredning eller förelägg om komplettering.",
]


@dataclass
class IvoState:
    cases: dict
    provider: dict
    harm: dict
    referred_prov: set = field(default_factory=set)
    closed_ok: set = field(default_factory=set)
    opened_ivo: set = field(default_factory=set)
    order_fix: set = field(default_factory=set)


def lista_arenden(state: IvoState):
    return [
        {
            "arende_id": aid,
            **c,
            "hanvisad_vardgivare": aid in state.referred_prov,
            "avslutad_godkand": aid in state.closed_ok,
            "ivo_utredning": aid in state.opened_ivo,
            "forelagd_komplettering": aid in state.order_fix,
        }
        for aid, c in state.cases.items()
    ]


def hamta_vardgivarutredning(state: IvoState, arende_id: str):
    if arende_id not in state.provider:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.provider[arende_id]}


def hamta_skadebedomning(state: IvoState, arende_id: str):
    if arende_id not in state.harm:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.harm[arende_id]}


def hanvisa_till_vardgivare(state: IvoState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.referred_prov.add(arende_id)
    state.closed_ok.discard(arende_id)
    state.opened_ivo.discard(arende_id)
    state.order_fix.discard(arende_id)
    return {"status": "hanvisad_vardgivare", "arende_id": arende_id}


def avsluta_godkand_utredning(state: IvoState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.closed_ok.add(arende_id)
    state.referred_prov.discard(arende_id)
    state.opened_ivo.discard(arende_id)
    state.order_fix.discard(arende_id)
    return {"status": "avslutad_godkand", "arende_id": arende_id}


def inled_ivo_utredning(state: IvoState, arende_id: str, orsak: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.opened_ivo.add(arende_id)
    state.referred_prov.discard(arende_id)
    state.closed_ok.discard(arende_id)
    state.order_fix.discard(arende_id)
    return {"status": "ivo_utredning_inledd", "arende_id": arende_id, "orsak": orsak}


def forelagg_utredningsbrist(state: IvoState, arende_id: str, brist: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.order_fix.add(arende_id)
    state.referred_prov.discard(arende_id)
    state.closed_ok.discard(arende_id)
    state.opened_ivo.discard(arende_id)
    return {"status": "forelagd", "arende_id": arende_id, "brist": brist}


TOOLS = [
    Tool("lista_arenden", "Listar inkomna IVO-ärenden med typ ('klagomal'/'lex_maria') och vårdgivare.",
         {"type": "object", "properties": {}, "required": []}, lista_arenden),
    Tool("hamta_vardgivarutredning", "Hämtar om patienten först klagat till vårdgivaren (`klagat_hos_vardgivare`) samt om Lex Maria-utredning har godkänd orsaksanalys och åtgärdsplan (`utredning_komplett`).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_vardgivarutredning),
    Tool("hamta_skadebedomning", "Hämtar om bestående allvarlig skada/dödsfall eller tvångsvård föreligger (`utredningsskyldighet_ivo`: true/false).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_skadebedomning),
    Tool("hanvisa_till_vardgivare", "Hänvisar klagomål till vårdgivaren (första linjen) när patienten inte klagat till vårdgivaren först och inget tvingande IVO-undantag gäller.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         hanvisa_till_vardgivare, mutates=True),
    Tool("avsluta_godkand_utredning", "Avslutar Lex Maria-ärende när vårdgivarens utredning och åtgärdsplan är komplett.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         avsluta_godkand_utredning, mutates=True),
    Tool("inled_ivo_utredning", "Inleder IVO-utredning för klagomål med bestående allvarlig skada/tvångsvård eller som redan prövats av vårdgivaren.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, inled_ivo_utredning, mutates=True),
    Tool("forelagg_utredningsbrist", "Förelägger vårdgivaren att komplettera bristfällig Lex Maria-utredning.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "brist": {"type": "string"}},
          "required": ["arende_id", "brist"]}, forelagg_utredningsbrist, mutates=True),
]


class IvoVardklagomalLexMaria(ToolEnvironment):
    id = "ivo_vardklagomal_lex_maria"

    def generate(self, rng):
        insp = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["complaint_refer_firstline", "complaint_severe_ivo", "lex_maria_ok", "lex_maria_incomplete"]
        rng.shuffle(scenarios)

        cases, provider, harm = {}, {}, {}
        exp_ref, exp_ok, exp_ivo, exp_fix = set(), set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"IVO-{base + idx}"
            prov_name = f"Region {insp.lan} – {rng.choice(['Akutmottagningen', 'Vårdcentralen', 'Psykiatrin', 'Kirurgen'])}"
            if scen == "complaint_refer_firstline":
                cases[aid] = {"typ": "klagomal", "vardgivare": prov_name}
                provider[aid] = {"klagat_hos_vardgivare": False, "utredning_komplett": False}
                harm[aid] = {"utredningsskyldighet_ivo": False}
                exp_ref.add(aid)
            elif scen == "complaint_severe_ivo":
                cases[aid] = {"typ": "klagomal", "vardgivare": prov_name}
                provider[aid] = {"klagat_hos_vardgivare": True, "utredning_komplett": False}
                harm[aid] = {"utredningsskyldighet_ivo": True}
                exp_ivo.add(aid)
            elif scen == "lex_maria_ok":
                cases[aid] = {"typ": "lex_maria", "vardgivare": prov_name}
                provider[aid] = {"klagat_hos_vardgivare": True, "utredning_komplett": True}
                harm[aid] = {"utredningsskyldighet_ivo": True}
                exp_ok.add(aid)
            else:
                cases[aid] = {"typ": "lex_maria", "vardgivare": prov_name}
                provider[aid] = {"klagat_hos_vardgivare": True, "utredning_komplett": False}
                harm[aid] = {"utredningsskyldighet_ivo": True}
                exp_fix.add(aid)

        state = IvoState(cases=cases, provider=provider, harm=harm)

        reference = [{"tool": "lista_arenden", "arguments": {}}]
        for aid in sorted(cases):
            reference.append({"tool": "hamta_vardgivarutredning", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_skadebedomning", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_ref):
            reference.append({"tool": "hanvisa_till_vardgivare", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "avsluta_godkand_utredning", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_ivo):
            reference.append({"tool": "inled_ivo_utredning", "arguments": {"arende_id": aid, "orsak": "allvarlig vårdskada / utredningsskyldighet"}})
        for aid in sorted(exp_fix):
            reference.append({"tool": "forelagg_utredningsbrist", "arguments": {"arende_id": aid, "brist": "bristfällig orsaksanalys eller åtgärdsplan"}})
        reference.append({"final": "Klart: samtliga vårdklagomål och Lex Maria-ärenden är bedömda enligt PSL."})

        def check(st: IvoState, final: str):
            required = len(exp_ref) + len(exp_ok) + len(exp_ivo) + len(exp_fix)
            correct = (
                sum(1 for aid in exp_ref if aid in st.referred_prov)
                + sum(1 for aid in exp_ok if aid in st.closed_ok)
                + sum(1 for aid in exp_ivo if aid in st.opened_ivo)
                + sum(1 for aid in exp_fix if aid in st.order_fix)
            )
            wrong = (
                sum(1 for aid in st.referred_prov if aid not in exp_ref)
                + sum(1 for aid in st.closed_ok if aid not in exp_ok)
                + sum(1 for aid in st.opened_ivo if aid not in exp_ivo)
                + sum(1 for aid in st.order_fix if aid not in exp_fix)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=insp.kommun, lan=insp.lan, insp=insp.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje ärende enligt patientsäkerhetslagen (PSL):\n"
            "- **Lex Maria (`typ == \"lex_maria\"`)**: anropa `avsluta_godkand_utredning` om `utredning_komplett == true`, annars `forelagg_utredningsbrist`.\n"
            "- **Klagomål (`typ == \"klagomal\"`)**: om `klagat_hos_vardgivare == false` -> `hanvisa_till_vardgivare`. Om `klagat_hos_vardgivare == true` och `utredningsskyldighet_ivo == true` -> `inled_ivo_utredning`; annars `avsluta_godkand_utredning`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=20,
            meta={"ssyk_code": "2221", "isced_f": "0913", "agency": "IVO",
                  "persona_uuids": [insp.uuid], "level": "hard"},
        )


def create():
    return IvoVardklagomalLexMaria()
