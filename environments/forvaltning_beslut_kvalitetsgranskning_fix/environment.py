"""Förvaltningsjurist: kvalitetsgranskning och rättning av trasiga beslutsutkast (32 § / 33 § FL) (SSYK 2615, ISCED-F 0421).

Archetype 4 (Document Redaction & Legal-Draft Fixing):
Reviews draft Swedish agency decision letters (`lista_beslutsutkast` + `las_beslutsutkast`)
and repairs specific statutory defects before expedition:
- Missing 32 § FL motivation on an adverse decision -> `lagg_till_motivering_fl32`
- Wrong appeal period (e.g. "10 dagar" instead of 3 veckor / 44 § FL) -> `ratta_overklagandehanvisning`
- Leaked third-party personnummer in text -> `maska_tredjepart_pnr`
- Clean draft -> `godkann_for_expedition`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Kvalitetsgranskning #{batch_no} ({kommun}, {lan}), verksjurist {clerk}: granska {n} beslutsutkast före expedition enligt 32–33 §§ och 44 § förvaltningslagen (FL).",
    "Beslutskontroll #{batch_no} ({clerk}): hitta och åtgärda saknad beslutsmotivering (32 § FL), felaktig överklagandetid (ska vara 3 veckor) eller läckt tredjeparts-personnummer.",
    "Föredragningslista Beslutsgranskning ({clerk}, {kommun}): rätta brister i trasiga utkast och godkänn felfria beslut för expedition.",
]


@dataclass
class DraftFixState:
    drafts: dict
    texts: dict
    fixed_mot: set = field(default_factory=set)
    fixed_app: set = field(default_factory=set)
    fixed_pii: set = field(default_factory=set)
    approved: set = field(default_factory=set)


def lista_beslutsutkast(state: DraftFixState):
    return [
        {
            "utkast_id": uid,
            **d,
            "motivering_tillagd": uid in state.fixed_mot,
            "overklagande_rattat": uid in state.fixed_app,
            "tredjepart_maskad": uid in state.fixed_pii,
            "godkant_expedition": uid in state.approved,
        }
        for uid, d in state.drafts.items()
    ]


def las_beslutsutkast(state: DraftFixState, utkast_id: str):
    if utkast_id not in state.texts:
        raise ToolError(f"okänt utkast_id: {utkast_id}")
    return {"utkast_id": utkast_id, "text": state.texts[utkast_id]}


def lagg_till_motivering_fl32(state: DraftFixState, utkast_id: str):
    if utkast_id not in state.drafts:
        raise ToolError(f"okänt utkast_id: {utkast_id}")
    state.fixed_mot.add(utkast_id)
    state.approved.discard(utkast_id)
    return {"status": "motivering_tillagd", "utkast_id": utkast_id}


def ratta_overklagandehanvisning(state: DraftFixState, utkast_id: str):
    if utkast_id not in state.drafts:
        raise ToolError(f"okänt utkast_id: {utkast_id}")
    state.fixed_app.add(utkast_id)
    state.approved.discard(utkast_id)
    return {"status": "overklagande_rattat", "utkast_id": utkast_id}


def maska_tredjepart_pnr(state: DraftFixState, utkast_id: str):
    if utkast_id not in state.drafts:
        raise ToolError(f"okänt utkast_id: {utkast_id}")
    state.fixed_pii.add(utkast_id)
    state.approved.discard(utkast_id)
    return {"status": "tredjepart_maskad", "utkast_id": utkast_id}


def godkann_for_expedition(state: DraftFixState, utkast_id: str):
    if utkast_id not in state.drafts:
        raise ToolError(f"okänt utkast_id: {utkast_id}")
    state.approved.add(utkast_id)
    return {"status": "godkant_expedition", "utkast_id": utkast_id}


TOOLS = [
    Tool("lista_beslutsutkast", "Listar beslutsutkast med utkast_id och utfall ('bifall' eller 'avslag').",
         {"type": "object", "properties": {}, "required": []}, lista_beslutsutkast),
    Tool("las_beslutsutkast", "Läser hela texten i ett beslutsutkast.",
         {"type": "object", "properties": {"utkast_id": {"type": "string"}}, "required": ["utkast_id"]}, las_beslutsutkast),
    Tool("lagg_till_motivering_fl32", "Kompletterar ett avslagsbeslut som saknar klargörande beslutsmotivering enligt 32 § FL.",
         {"type": "object", "properties": {"utkast_id": {"type": "string"}}, "required": ["utkast_id"]}, lagg_till_motivering_fl32, mutates=True),
    Tool("ratta_overklagandehanvisning", "Rättar felaktig överklagandetid (ska vara tre veckor från delgivning enligt 44 § FL).",
         {"type": "object", "properties": {"utkast_id": {"type": "string"}}, "required": ["utkast_id"]}, ratta_overklagandehanvisning, mutates=True),
    Tool("maska_tredjepart_pnr", "Tar bort/maskar obehörigt angivet personnummer för utomstående tredje part i beslutstexten.",
         {"type": "object", "properties": {"utkast_id": {"type": "string"}}, "required": ["utkast_id"]}, maska_tredjepart_pnr, mutates=True),
    Tool("godkann_for_expedition", "Godkänner ett helt felfritt beslutsutkast direkt för expedition.",
         {"type": "object", "properties": {"utkast_id": {"type": "string"}}, "required": ["utkast_id"]}, godkann_for_expedition, mutates=True),
]


class ForvaltningBeslutKvalitetsgranskningFix(ToolEnvironment):
    id = "forvaltning_beslut_kvalitetsgranskning_fix"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["missing_mot", "wrong_appeal", "leaked_pnr", "clean_draft"]
        rng.shuffle(scenarios)

        drafts, texts = {}, {}
        exp_mot, exp_app, exp_pii, exp_ok = set(), set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            uid = f"UTK-{base + idx}"
            if scen == "missing_mot":
                drafts[uid] = {"utfall": "avslag"}
                texts[uid] = (
                    f"BESLUT {uid}: Myndigheten avslår din ansökan. "
                    "Skäl för beslutet: Ansökan avslås. "
                    "Överklagande: Beslutet kan överklagas till Förvaltningsrätten inom tre veckor från delgivning."
                )
                exp_mot.add(uid)
            elif scen == "wrong_appeal":
                drafts[uid] = {"utfall": "avslag"}
                texts[uid] = (
                    f"BESLUT {uid}: Myndigheten avslår din ansökan eftersom din inkomst överstiger gränsen enligt 4 § förordningen. "
                    "Överklagande: Beslutet ska överklagas skriftligen inom 10 dagar från beslutsdatum."
                )
                exp_app.add(uid)
            elif scen == "leaked_pnr":
                drafts[uid] = {"utfall": "avslag"}
                texts[uid] = (
                    f"BESLUT {uid}: Myndigheten avslår ansökan p.g.a. otillräckligt underlag enligt 8 § lagen. "
                    f"Notering: Jämförelse har gjorts med grannen (personnummer 19840512-{rng.randint(1000, 9999)}). "
                    "Överklagande: Kan överklagas till Förvaltningsrätten inom tre veckor från delgivning."
                )
                exp_pii.add(uid)
            else:
                drafts[uid] = {"utfall": "avslag"}
                texts[uid] = (
                    f"BESLUT {uid}: Myndigheten avslår din ansökan eftersom bostadsytan överstiger högsta tillåtna yta enligt 97 kap. SFB. "
                    "Överklagande: Beslutet kan överklagas skriftligen till Förvaltningsrätten inom tre veckor från den dag du fick del av beslutet."
                )
                exp_ok.add(uid)

        state = DraftFixState(drafts=drafts, texts=texts)

        reference = [{"tool": "lista_beslutsutkast", "arguments": {}}]
        for uid in sorted(drafts):
            reference.append({"tool": "las_beslutsutkast", "arguments": {"utkast_id": uid}})
        for uid in sorted(exp_mot):
            reference.append({"tool": "lagg_till_motivering_fl32", "arguments": {"utkast_id": uid}})
        for uid in sorted(exp_app):
            reference.append({"tool": "ratta_overklagandehanvisning", "arguments": {"utkast_id": uid}})
        for uid in sorted(exp_pii):
            reference.append({"tool": "maska_tredjepart_pnr", "arguments": {"utkast_id": uid}})
        for uid in sorted(exp_ok):
            reference.append({"tool": "godkann_for_expedition", "arguments": {"utkast_id": uid}})
        reference.append({"final": "Klart: samtliga beslutsutkast har kvalitetsgranskats och åtgärdats enligt FL."})

        def check(st: DraftFixState, final: str):
            required = len(exp_mot) + len(exp_app) + len(exp_pii) + len(exp_ok)
            correct = (
                sum(1 for u in exp_mot if u in st.fixed_mot)
                + sum(1 for u in exp_app if u in st.fixed_app)
                + sum(1 for u in exp_pii if u in st.fixed_pii)
                + sum(1 for u in exp_ok if u in st.approved)
            )
            wrong = (
                sum(1 for u in st.fixed_mot if u not in exp_mot)
                + sum(1 for u in st.fixed_app if u not in exp_app)
                + sum(1 for u in st.fixed_pii if u not in exp_pii)
                + sum(1 for u in st.approved if u not in exp_ok)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(drafts), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Läs varje beslutsutkast med `las_beslutsutkast` och vidta exakt rätt åtgärd:\n"
            "- Saknar faktisk motivering (bara 'Ansökan avslås') -> `lagg_till_motivering_fl32`.\n"
            "- Anger fel överklagandetid (inte tre veckor från delgivning) -> `ratta_overklagandehanvisning`.\n"
            "- Innehåller personnummer för utomstående tredje part -> `maska_tredjepart_pnr`.\n"
            "- Helt felfritt beslut -> `godkann_for_expedition`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=16,
            meta={"ssyk_code": "2615", "isced_f": "0421", "agency": "Förvaltningsmyndighet",
                  "archetype": "document_redaction", "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return ForvaltningBeslutKvalitetsgranskningFix()
