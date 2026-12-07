"""Bolagsverket: nyregistrering av aktiebolag, namnprövning och näringsförbud (SSYK 3359, ISCED-F 0421).

Authentic Swedish government agency workflow (Bolagsverket):
Cross-references new AB registration filings (`lista_anmalningar`) against:
- Incorporation documents (`hamta_stiftelseurkund`: aktiekapital >= 25 000 kr, bankintyg, EES-bosättningskrav >= 50 %)
- Company-name registry (`sok_foretagsnamn`: confusingly similar existing names in same sector)
- Disqualification register (`hamta_naringsforbud`: checks whether any board member has active näringsförbud!)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Registreringskö Bolagsverket i Sundsvall (handläggare {clerk}, bunt #{batch_no}): granska {n} nyregistreringar av aktiebolag enligt ABL och lagen om företagsnamn.",
    "Företagsregistrering #{batch_no} (Bolagsverket, {clerk}): kontrollera aktiekapital (minst 25 000 kr), bankintyg, EES-krav, namnkonflikter och näringsförbudsregistret.",
    "Handläggarlista Bolagsverket ({clerk}): fatta beslut om registrering, kompletteringsföreläggande, namnändring eller avslag vid näringsförbud.",
]


@dataclass
class BvState:
    filings: dict
    docs: dict
    name_hits: dict
    bans: dict
    registered: set = field(default_factory=set)
    name_req: set = field(default_factory=set)
    comp_req: set = field(default_factory=set)
    denied_ban: set = field(default_factory=set)


def lista_anmalningar(state: BvState):
    return [
        {
            "arende_id": aid,
            **f,
            "registrerat": aid in state.registered,
            "namnandring_forelagd": aid in state.name_req,
            "komplettering_forelagd": aid in state.comp_req,
            "avslag_naringsforbud": aid in state.denied_ban,
        }
        for aid, f in state.filings.items()
    ]


def hamta_stiftelseurkund(state: BvState, arende_id: str):
    if arende_id not in state.docs:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.docs[arende_id]}


def sok_foretagsnamn(state: BvState, foretagsnamn: str):
    return {"foretagsnamn": foretagsnamn, "forvaxlingsbara_namn": state.name_hits.get(foretagsnamn, [])}


def hamta_naringsforbud(state: BvState, person_namn: str):
    return {"person": person_namn, "aktivt_naringsforbud": bool(state.bans.get(person_namn, False))}


def registrera_aktiebolag(state: BvState, arende_id: str):
    if arende_id not in state.filings:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.registered.add(arende_id)
    state.name_req.discard(arende_id)
    state.comp_req.discard(arende_id)
    state.denied_ban.discard(arende_id)
    return {"status": "registrerat", "arende_id": arende_id}


def forelagg_namnandring(state: BvState, arende_id: str, orsak: str):
    if arende_id not in state.filings:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.name_req.add(arende_id)
    state.registered.discard(arende_id)
    state.comp_req.discard(arende_id)
    state.denied_ban.discard(arende_id)
    return {"status": "namnandring_forelagd", "arende_id": arende_id, "orsak": orsak}


def forelagg_komplettering(state: BvState, arende_id: str, brist: str):
    if arende_id not in state.filings:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.comp_req.add(arende_id)
    state.registered.discard(arende_id)
    state.name_req.discard(arende_id)
    state.denied_ban.discard(arende_id)
    return {"status": "komplettering_forelagd", "arende_id": arende_id, "brist": brist}


def avsla_naringsforbud(state: BvState, arende_id: str, person: str):
    if arende_id not in state.filings:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied_ban.add(arende_id)
    state.registered.discard(arende_id)
    state.name_req.discard(arende_id)
    state.comp_req.discard(arende_id)
    return {"status": "avslag_naringsforbud", "arende_id": arende_id, "person": person}


TOOLS = [
    Tool("lista_anmalningar", "Listar nyregistreringsanmälningar för aktiebolag med föreslaget företagsnamn och styrelseledamot.",
         {"type": "object", "properties": {}, "required": []}, lista_anmalningar),
    Tool("hamta_stiftelseurkund", "Hämtar aktiekapital (kr), om bankintyg är bifogat och andel av styrelsen bosatt inom EES (%).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_stiftelseurkund),
    Tool("sok_foretagsnamn", "Söker i Bolagsverkets namnregister efter förväxlingsbara befintliga företagsnamn i samma bransch.",
         {"type": "object", "properties": {"foretagsnamn": {"type": "string"}}, "required": ["foretagsnamn"]}, sok_foretagsnamn),
    Tool("hamta_naringsforbud", "Kontrollerar om en styrelseledamot har aktivt näringsförbud.",
         {"type": "object", "properties": {"person_namn": {"type": "string"}}, "required": ["person_namn"]}, hamta_naringsforbud),
    Tool("registrera_aktiebolag", "Registrerar aktiebolaget och tilldelar organisationsnummer när samtliga lagkrav är uppfyllda.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         registrera_aktiebolag, mutates=True),
    Tool("forelagg_namnandring", "Förelägger bolaget att föreslå nytt företagsnamn vid förväxlingsrisk i namnregistret.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, forelagg_namnandring, mutates=True),
    Tool("forelagg_komplettering", "Förelägger komplettering vid saknat bankintyg, aktiekapital < 25 000 kr eller EES-bosättning < 50 %.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "brist": {"type": "string"}},
          "required": ["arende_id", "brist"]}, forelagg_komplettering, mutates=True),
    Tool("avsla_naringsforbud", "Avslår registreringen när styrelseledamoten har aktivt näringsförbud.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "person": {"type": "string"}},
          "required": ["arende_id", "person"]}, avsla_naringsforbud, mutates=True),
]


class BolagsverketNyregistreringForetag(ToolEnvironment):
    id = "bolagsverket_nyregistrering_foretag"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["register_ok", "name_conflict", "missing_bank", "ban_reject"]
        rng.shuffle(scenarios)

        filings, docs, name_hits, bans = {}, {}, {}, {}
        exp_reg, exp_name, exp_comp, exp_ban = set(), set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"BV-{base + idx}"
            founder = sample_persona(rng, split=self._split)
            cname = f"{founder.kommun} Teknik {base + idx} AB"
            filings[aid] = {"foretagsnamn": cname, "styrelseledamot": founder.name}

            if scen == "register_ok":
                docs[aid] = {"aktiekapital_kr": rng.choice([25000, 50000, 100000]), "bankintyg_bifogat": True, "ees_andel_pct": 100}
                name_hits[cname] = []
                bans[founder.name] = False
                exp_reg.add(aid)
            elif scen == "name_conflict":
                docs[aid] = {"aktiekapital_kr": 25000, "bankintyg_bifogat": True, "ees_andel_pct": 100}
                name_hits[cname] = [f"{founder.kommun} Teknikgruppen AB"]
                bans[founder.name] = False
                exp_name.add(aid)
            elif scen == "missing_bank":
                bad_cap = rng.choice([True, False])
                docs[aid] = {"aktiekapital_kr": 15000 if bad_cap else 25000, "bankintyg_bifogat": bad_cap, "ees_andel_pct": 100}
                name_hits[cname] = []
                bans[founder.name] = False
                exp_comp.add(aid)
            else:
                docs[aid] = {"aktiekapital_kr": 50000, "bankintyg_bifogat": True, "ees_andel_pct": 100}
                name_hits[cname] = []
                bans[founder.name] = True
                exp_ban.add(aid)

        state = BvState(filings=filings, docs=docs, name_hits=name_hits, bans=bans)

        reference = [{"tool": "lista_anmalningar", "arguments": {}}]
        for aid in sorted(filings):
            f = filings[aid]
            reference.append({"tool": "hamta_stiftelseurkund", "arguments": {"arende_id": aid}})
            reference.append({"tool": "sok_foretagsnamn", "arguments": {"foretagsnamn": f["foretagsnamn"]}})
            reference.append({"tool": "hamta_naringsforbud", "arguments": {"person_namn": f["styrelseledamot"]}})
        for aid in sorted(exp_reg):
            reference.append({"tool": "registrera_aktiebolag", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_name):
            reference.append({"tool": "forelagg_namnandring", "arguments": {"arende_id": aid, "orsak": "förväxlingsbart företagsnamn"}})
        for aid in sorted(exp_comp):
            reference.append({"tool": "forelagg_komplettering", "arguments": {"arende_id": aid, "brist": "saknat bankintyg eller för lågt aktiekapital"}})
        for aid in sorted(exp_ban):
            reference.append({"tool": "avsla_naringsforbud", "arguments": {"arende_id": aid, "person": filings[aid]["styrelseledamot"]}})
        reference.append({"final": "Klart: alla nyregistreringsärenden hos Bolagsverket är granskade och beslutade."})

        def check(st: BvState, final: str):
            required = len(exp_reg) + len(exp_name) + len(exp_comp) + len(exp_ban)
            correct = (
                sum(1 for aid in exp_reg if aid in st.registered)
                + sum(1 for aid in exp_name if aid in st.name_req)
                + sum(1 for aid in exp_comp if aid in st.comp_req)
                + sum(1 for aid in exp_ban if aid in st.denied_ban)
            )
            wrong = (
                sum(1 for aid in st.registered if aid not in exp_reg)
                + sum(1 for aid in st.name_req if aid not in exp_name)
                + sum(1 for aid in st.comp_req if aid not in exp_comp)
                + sum(1 for aid in st.denied_ban if aid not in exp_ban)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(clerk=clerk.name, n=len(filings), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje nyregistrering i följande prioritetsordning:\n"
            "1. **Avslag näringsförbud** (`avsla_naringsforbud`): om `aktivt_naringsforbud == true` för styrelseledamoten.\n"
            "2. **Förelägg komplettering** (`forelagg_komplettering`): om `aktiekapital_kr < 25000` ELLER `bankintyg_bifogat == false` ELLER `ees_andel_pct < 50`.\n"
            "3. **Förelägg namnändring** (`forelagg_namnandring`): om `forvaxlingsbara_namn` inte är tom.\n"
            "4. **Registrera** (`registrera_aktiebolag`): när samtliga krav ovan är uppfyllda.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "3359", "isced_f": "0421", "agency": "Bolagsverket",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return BolagsverketNyregistreringForetag()
