"""1177 Vårdguiden: interaktiv symtomfrågeställning och telefonrådgivning/triage (SSYK 2221, ISCED-F 0913).

Archetype 2 (Interactive Citizen / Client Questioning):
A simulated Swedish caller holds hidden clinical red-flag facts. The 1177 nurse must ask
targeted clarifying questions via `fraga_patient(amne)` within a strict question budget
(max 3 questions per caller — asking irrelevant or excessive questions reduces reward!)
before assigning the exact care level (`ring_112`, `akutmottagning`, `vardcentral`, `egenvard`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "1177 Vårdguiden ({kommun}, {lan}), sjuksköterska {clerk}, samtal #{batch_no}: intervjua inringaren med max 3 riktade frågor via `fraga_patient` och besluta rätt vårdnivå.",
    "Telefonrådgivning 1177 #{batch_no} ({clerk}): ställ träffsäkra följdfrågor (max 3 st) för att fånga alarmsymtom innan du hänvisar till 112, akuten, vårdcentral eller egenvård.",
    "Triagesamtal 1177 ({clerk}, {kommun}): samla nödvändiga kliniska uppgifter med högst 3 frågor och fatta beslut om vårdnivå.",
]


@dataclass
class Triage1177State:
    caller_intro: dict
    hidden_facts: dict
    questions_asked: list = field(default_factory=list)
    decision: str | None = None


def hamta_samtalsstart(state: Triage1177State):
    return state.caller_intro


def fraga_patient(state: Triage1177State, amne: str):
    valid = {"brostsmarta_andnod", "feber_och_varaktighet", "allmantillstand_nackstelhet", "alder_och_sjukdomar", "allergi_och_kost"}
    if amne not in valid:
        raise ToolError(f"ogiltigt amne: {amne}. Välj bland: {sorted(valid)}")
    state.questions_asked.append(amne)
    return {"amne": amne, "svar": state.hidden_facts[amne], "antal_fragor_stallda": len(state.questions_asked)}


def besluta_vardniva(state: Triage1177State, niva: str, motivering: str):
    if niva not in {"ring_112", "akutmottagning", "vardcentral", "egenvard"}:
        raise ToolError("niva måste vara 'ring_112', 'akutmottagning', 'vardcentral' eller 'egenvard'")
    state.decision = niva
    return {"status": "beslutad", "niva": niva, "motivering": motivering}


TOOLS = [
    Tool("hamta_samtalsstart", "Hämtar inringarens inledande beskrivning av besväret.",
         {"type": "object", "properties": {}, "required": []}, hamta_samtalsstart),
    Tool("fraga_patient", "Ställer en riktad klinisk fråga till patienten. amne: 'brostsmarta_andnod', 'feber_och_varaktighet', 'allmantillstand_nackstelhet', 'alder_och_sjukdomar' eller 'allergi_och_kost'. Max 3 frågor!",
         {"type": "object", "properties": {"amne": {"type": "string"}}, "required": ["amne"]}, fraga_patient),
    Tool("besluta_vardniva", "Fastställer vårdnivå: 'ring_112', 'akutmottagning', 'vardcentral' eller 'egenvard'.",
         {"type": "object", "properties": {"niva": {"type": "string"}, "motivering": {"type": "string"}},
          "required": ["niva", "motivering"]}, besluta_vardniva, mutates=True),
]


class Vardguiden1177FragaOchTriagera(ToolEnvironment):
    id = "vardguiden_1177_fraga_och_triagera"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        caller = sample_persona(rng, split=self._split)
        batch_no = rng.randint(1000, 9999)

        scen = rng.choice(["chest_112", "meningitis_akut", "prolonged_fever_vc", "mild_cold_egenvard"])

        if scen == "chest_112":
            intro = {"inringare": caller.name, "inledande_besvar": "Jag känner mig plötsligt yr, kallsvettig och tung i bröstet sedan 20 minuter."}
            facts = {
                "brostsmarta_andnod": "Ja, stark tryckande bröstsmärta som strålar ut i vänster arm och tydlig andnöd.",
                "feber_och_varaktighet": "Ingen feber, började nyss.",
                "allmantillstand_nackstelhet": "Påverkad och kallsvettig, ingen nackstelhet.",
                "alder_och_sjukdomar": "64 år, högt blodtryck.",
                "allergi_och_kost": "Inga kända allergier.",
            }
            target = "ring_112"
            ref_qs = ["brostsmarta_andnod", "allmantillstand_nackstelhet"]
        elif scen == "meningitis_akut":
            intro = {"inringare": caller.name, "inledande_besvar": "Min sambo har fått hög feber och svår huvudvärk under kvällen."}
            facts = {
                "brostsmarta_andnod": "Ingen bröstsmärta eller andnöd.",
                "feber_och_varaktighet": "39,8 grader sedan i eftermiddags.",
                "allmantillstand_nackstelhet": "Slö, ljuskänslig och tydligt nackstel.",
                "alder_och_sjukdomar": "32 år, tidigare frisk.",
                "allergi_och_kost": "Inga allergier.",
            }
            target = "akutmottagning"
            ref_qs = ["feber_och_varaktighet", "allmantillstand_nackstelhet", "brostsmarta_andnod"]
        elif scen == "prolonged_fever_vc":
            intro = {"inringare": caller.name, "inledande_besvar": "Jag har haft hosta och feber ett tag nu och blir inte bättre."}
            facts = {
                "brostsmarta_andnod": "Ingen bröstsmärta, andas normalt i vila.",
                "feber_och_varaktighet": "38,4 grader i 6 dagar i sträck.",
                "allmantillstand_nackstelhet": "Trött men pigg nog att dricka och prata, ingen nackstelhet.",
                "alder_och_sjukdomar": "48 år, frisk i övrigt.",
                "allergi_och_kost": "Pollenallergi.",
            }
            target = "vardcentral"
            ref_qs = ["brostsmarta_andnod", "feber_och_varaktighet", "allmantillstand_nackstelhet"]
        else:
            intro = {"inringare": caller.name, "inledande_besvar": "Jag har blivit snuvig och har lite ont i halsen sedan igår."}
            facts = {
                "brostsmarta_andnod": "Nej, ingen bröstsmärta eller andnöd.",
                "feber_och_varaktighet": "37,6 grader sedan igår (1 dag).",
                "allmantillstand_nackstelhet": "Gott allmäntillstånd, dricker bra, ingen nackstelhet.",
                "alder_och_sjukdomar": "29 år, helt frisk.",
                "allergi_och_kost": "Inga allergier.",
            }
            target = "egenvard"
            ref_qs = ["brostsmarta_andnod", "feber_och_varaktighet", "allmantillstand_nackstelhet"]

        state = Triage1177State(caller_intro=intro, hidden_facts=facts)

        reference = [{"tool": "hamta_samtalsstart", "arguments": {}}]
        for q in ref_qs:
            reference.append({"tool": "fraga_patient", "arguments": {"amne": q}})
        reference.append({"tool": "besluta_vardniva", "arguments": {"niva": target, "motivering": f"triagebeslut {target} baserat på symtom"}})
        reference.append({"final": f"Klart: vårdnivå {target} har rekommenderats efter riktad symtomintervju."})

        def check(st: Triage1177State, final: str):
            if st.decision != target:
                return {"reward": 0.0, "score": 0.0, "decision": st.decision, "target": target, "questions": len(st.questions_asked)}
            # Reward penalizes guessing without asking OR exceeding the 3-question budget!
            n_q = len(st.questions_asked)
            if n_q == 0:
                score = 0.0
            elif n_q <= 3:
                score = 1.0
            else:
                score = max(0.2, 1.0 - 0.3 * (n_q - 3))
            return {"reward": score, "score": score, "decision": st.decision, "target": target, "questions": n_q}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Börja med `hamta_samtalsstart` och ställ därefter **1–3 riktade frågor** via `fraga_patient` (över 3 frågor ger poängavdrag).\n"
            "Beslutsregler:\n"
            "- **112 (`ring_112`)**: tryckande bröstsmärta / tydlig andnöd.\n"
            "- **Akutmottagning (`akutmottagning`)**: hög feber + slöhet/nackstelhet/ljuskänslighet (utan 112-symtom).\n"
            "- **Vårdcentral (`vardcentral`)**: feber >= 4 dagar utan alarmsymtom.\n"
            "- **Egenvård (`egenvard`)**: lindriga symtom < 4 dagar och gott allmäntillstånd.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=10,
            meta={"ssyk_code": "2221", "isced_f": "0913", "agency": "1177 Vårdguiden",
                  "archetype": "interactive_questioning", "persona_uuids": [clerk.uuid, caller.uuid], "level": "hard"},
        )


def create():
    return Vardguiden1177FragaOchTriagera()
