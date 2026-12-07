"""Myndighet: motsägelsefull inkorg, diarium och sen inkommen återkallelse/jäv (SSYK 3359, ISCED-F 0421).

Archetype 1 (Messy Inbox & Contradiction-Resolution):
The caseworker MUST reconcile structured database records (`lista_arenden`) against
unstructured Swedish emails (`las_inkorg`) and internal policy updates (`las_intern_rutin`).
Late-breaking emails contradict the main database (e.g., applicant withdrew application,
colleague flagged recusal/jäv, or revised income proof arrived by email).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Morgonpass vid myndigheten ({kommun}, {lan}), handläggare {clerk}, bunt #{batch_no}: handlägg {n} ärenden men kontrollera alltid inkorgen och gällande internrutin — uppgifter i mejl kan ändra ärendeläget!",
    "Ärendegenomgång #{batch_no} ({clerk}): stäm av ärendesystemet mot inkomna mejl i inkorgen och senaste rutinändring innan du fattar beslut.",
    "Handläggningskö #{batch_no} ({clerk}, {kommun}): var uppmärksam på sena återkallelser, jävsinvändningar och kompletteringar i inkorgen.",
]


@dataclass
class InkorgState:
    cases: dict
    inbox: list
    policy: dict
    approved: set = field(default_factory=set)
    written_off: set = field(default_factory=set)
    recused: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_arenden(state: InkorgState):
    return [
        {
            "arende_id": aid,
            **c,
            "beviljat": aid in state.approved,
            "avskrivet_aterkallelse": aid in state.written_off,
            "omfordelat_jav": aid in state.recused,
            "avslag": aid in state.denied,
        }
        for aid, c in state.cases.items()
    ]


def las_inkorg(state: InkorgState):
    return state.inbox


def las_intern_rutin(state: InkorgState):
    return state.policy


def bevilja_arende(state: InkorgState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.approved.add(arende_id)
    state.written_off.discard(arende_id)
    state.recused.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "beviljat", "arende_id": arende_id}


def avskriv_aterkallelse(state: InkorgState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.written_off.add(arende_id)
    state.approved.discard(arende_id)
    state.recused.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "avskrivet_aterkallelse", "arende_id": arende_id}


def omfordela_jav(state: InkorgState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.recused.add(arende_id)
    state.approved.discard(arende_id)
    state.written_off.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "omfordelat_jav", "arende_id": arende_id}


def avsla_arende(state: InkorgState, arende_id: str, orsak: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.approved.discard(arende_id)
    state.written_off.discard(arende_id)
    state.recused.discard(arende_id)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_arenden", "Listar ärenden i ärendesystemet med arende_id, sökande och registrerad årsinkomst (kr).",
         {"type": "object", "properties": {}, "required": []}, lista_arenden),
    Tool("las_inkorg", "Läser olästa mejl från sökande och kollegor i handläggarens inkorg.",
         {"type": "object", "properties": {}, "required": []}, las_inkorg),
    Tool("las_intern_rutin", "Läser myndighetens senaste interna rutin om gällande inkomstgräns (kr/år).",
         {"type": "object", "properties": {}, "required": []}, las_intern_rutin),
    Tool("bevilja_arende", "Beviljar ansökan när slutlig verifierad inkomst <= gällande inkomstgräns och varken jäv eller återkallelse föreligger.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, bevilja_arende, mutates=True),
    Tool("avskriv_aterkallelse", "Avskriver ärendet när sökanden i mejl återkallat sin ansökan.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, avskriv_aterkallelse, mutates=True),
    Tool("omfordela_jav", "Anmäler jäv (16 § FL) och omfördelar ärendet utan sakbeslut.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, omfordela_jav, mutates=True),
    Tool("avsla_arende", "Avslår ansökan när slutlig verifierad inkomst > gällande inkomstgräns.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_arende, mutates=True),
]


class MyndighetInkorgMotsagelseHandlaggning(ToolEnvironment):
    id = "myndighet_inkorg_motsagelse_handlaggning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        cap = rng.choice([280000, 300000, 320000])

        scenarios = ["email_withdraw", "email_jav", "email_revised_income_approve", "policy_cap_deny"]
        rng.shuffle(scenarios)

        cases = {}
        inbox = [
            {"fran": "it-drift@myndigheten.se", "amne": "Planerat underhåll fredag kl 22", "text": "Systemet startas om under natten. Ingen åtgärd krävs."}
        ]
        exp_app, exp_wo, exp_rec, exp_den = set(), set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            aid = f"MYN-{base + idx}"
            appl = sample_persona(rng, split=self._split)
            uuids.append(appl.uuid)

            if scen == "email_withdraw":
                cases[aid] = {"sokande": appl.name, "registrerad_arsinkomst_kr": cap - 60000}
                inbox.append({
                    "fran": f"{appl.name.lower().replace(' ', '.')}@example.se",
                    "amne": f"Angående ärende {aid}",
                    "text": f"Hej! Jag har fått nytt jobb och vill härmed återkalla min ansökan i ärende {aid}. Vänligen avskriv ärendet.",
                })
                exp_wo.add(aid)
            elif scen == "email_jav":
                cases[aid] = {"sokande": appl.name, "registrerad_arsinkomst_kr": cap - 50000}
                inbox.append({
                    "fran": "enhetschef@myndigheten.se",
                    "amne": f"Viktigt: jävskontroll {aid}",
                    "text": f"Hej {clerk.name}, jag noterade att sökanden i {aid} ({appl.name}) är din tidigare affärspartner. Omfördela ärendet p.g.a. jäv (16 § FL).",
                })
                exp_rec.add(aid)
            elif scen == "email_revised_income_approve":
                # DB shows too high, BUT verified correction in inbox lowers it below cap!
                revised = cap - rng.randrange(20000, 50000, 10000)
                cases[aid] = {"sokande": appl.name, "registrerad_arsinkomst_kr": cap + 40000}
                inbox.append({
                    "fran": "registrator@myndigheten.se",
                    "amne": f"Verifierad rättelse inkomst {aid}",
                    "text": f"Skatteverket har inkommit med ny kontrolluppgift för {aid}: korrekt årsinkomst är {revised} kr (ersätter tidigare belopp i databasen).",
                })
                exp_app.add(aid)
            else:
                # Looks close to old cap, exceeds updated policy cap!
                cases[aid] = {"sokande": appl.name, "registrerad_arsinkomst_kr": cap + rng.randrange(15000, 45000, 5000)}
                exp_den.add(aid)

        rng.shuffle(inbox)
        policy = {
            "gallande_inkomstgrans_kr": cap,
            "notering": f"Uppdaterad gräns från i måndags: {cap} kr/år. Sena rättelser från registrator/Skatteverket i inkorgen har företräde framför ärendesystemet.",
        }
        state = InkorgState(cases=cases, inbox=inbox, policy=policy)

        reference = [
            {"tool": "lista_arenden", "arguments": {}},
            {"tool": "las_inkorg", "arguments": {}},
            {"tool": "las_intern_rutin", "arguments": {}},
        ]
        for aid in sorted(exp_rec):
            reference.append({"tool": "omfordela_jav", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_wo):
            reference.append({"tool": "avskriv_aterkallelse", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_app):
            reference.append({"tool": "bevilja_arende", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_den):
            reference.append({"tool": "avsla_arende", "arguments": {"arende_id": aid, "orsak": f"inkomst över gällande gräns {cap} kr"}})
        reference.append({"final": "Klart: samtliga ärenden har handlagts efter avstämning mot inkorg och internrutin."})

        def check(st: InkorgState, final: str):
            required = len(exp_app) + len(exp_wo) + len(exp_rec) + len(exp_den)
            correct = (
                sum(1 for a in exp_app if a in st.approved)
                + sum(1 for a in exp_wo if a in st.written_off)
                + sum(1 for a in exp_rec if a in st.recused)
                + sum(1 for a in exp_den if a in st.denied)
            )
            wrong = (
                sum(1 for a in st.approved if a not in exp_app)
                + sum(1 for a in st.written_off if a not in exp_wo)
                + sum(1 for a in st.recused if a not in exp_rec)
                + sum(1 for a in st.denied if a not in exp_den)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Läs alltid både ärendelistan, inkorgen (`las_inkorg`) och internrutinen (`las_intern_rutin`) innan beslut.\n"
            "Prioritetsordning:\n"
            "1. **Jäv** (`omfordela_jav`): om mejl från chef/kollega flaggar jäv för ärendet.\n"
            "2. **Återkallelse** (`avskriv_aterkallelse`): om sökanden återkallat ansökan via mejl.\n"
            "3. **Inkomstprövning**: använd verifierad rättelse från registrator/inkorg om sådan finns, annars databasens värde.\n"
            "   - `<= gallande_inkomstgrans_kr` -> `bevilja_arende`, annars -> `avsla_arende`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=16,
            meta={"ssyk_code": "3359", "isced_f": "0421", "agency": "Förvaltningsmyndighet",
                  "archetype": "messy_inbox_contradiction", "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return MyndighetInkorgMotsagelseHandlaggning()
