"""Diarieföring och OSL-sekretessbedömning i svensk kommun (SSYK 3343, ISCED-F 0322).

Grounded in `svenska-rl` documents/archive workflows and `naiss-se/swedish-personas-v3`.
Multi-turn ToolEnvironment: the municipal registrar inspects incoming correspondence,
registers public records (`diarieför_handling`) under the right classification code
(`klasskod`) while skipping spam/internal drafts, and flags documents containing sensitive
health or social-welfare data with `sekretessmarkera` (OSL 25 kap. / 26 kap.).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona, sample_personas

KLASSKODER = {
    "bygglov": "BYGG-20",
    "ekonomiskt bistånd": "SOC-31",
    "skolskjuts": "UTB-14",
    "medborgarförslag": "KS-05",
}


@dataclass
class DiariumState:
    inbox: dict            # doc_id -> dict
    registered: dict = field(default_factory=dict)   # doc_id -> {"klasskod"}
    redacted: dict = field(default_factory=dict)     # doc_id -> {"kapitel"}


def lista_inkomna(state: DiariumState):
    return [
        {
            "dokument_id": did,
            "avsandare": d["avsandare"],
            "amne": d["amne"],
            "typ": d["typ"],
            "innehall": d["innehall"],
            "diarieford": did in state.registered,
        }
        for did, d in state.inbox.items()
    ]


def diarieför_handling(state: DiariumState, dokument_id: str, klasskod: str):
    if dokument_id not in state.inbox:
        raise ToolError(f"dokument {dokument_id} finns inte")
    if dokument_id in state.registered:
        raise ToolError(f"dokument {dokument_id} är redan diariefört")
    if klasskod not in KLASSKODER.values():
        raise ToolError(f"ogiltig klasskod: {klasskod}")
    state.registered[dokument_id] = {"klasskod": klasskod}
    return {"status": "diariefört", "dokument_id": dokument_id, "klasskod": klasskod}


def sekretessmarkera(state: DiariumState, dokument_id: str, kapitel: str):
    if dokument_id not in state.inbox:
        raise ToolError(f"dokument {dokument_id} finns inte")
    if kapitel not in ("OSL 25 kap.", "OSL 26 kap."):
        raise ToolError("kapitel måste vara 'OSL 25 kap.' eller 'OSL 26 kap.'")
    state.redacted[dokument_id] = {"kapitel": kapitel}
    return {"status": "sekretessmarkerat", "dokument_id": dokument_id, "kapitel": kapitel}


TOOLS = [
    Tool("lista_inkomna", "Listar inkomna handlingar och meddelanden i kommunens registratur.",
         {"type": "object", "properties": {}, "required": []}, lista_inkomna),
    Tool("diariefor_handling", "Diarieför en allmän handling under rätt klassificeringskod.",
         {"type": "object", "properties": {
             "dokument_id": {"type": "string"},
             "klasskod": {"type": "string", "enum": list(KLASSKODER.values())},
         }, "required": ["dokument_id", "klasskod"]}, diarieför_handling, mutates=True),
    Tool("sekretessmarkera", "Sätter sekretessmarkering enligt OSL 25 kap. (hälso-/sjukvård) eller OSL 26 kap. (socialtjänst).",
         {"type": "object", "properties": {
             "dokument_id": {"type": "string"},
             "kapitel": {"type": "string", "enum": ["OSL 25 kap.", "OSL 26 kap."]},
         }, "required": ["dokument_id", "kapitel"]}, sekretessmarkera, mutates=True),
]


class DiariumArendeTriage(ToolEnvironment):
    id = "diarium_arende_triage"

    def generate(self, rng):
        registrar = sample_persona(rng, split=self._split, ssyk_prefix=("334", "262", "411"))
        n_docs = rng.randint(4, 5)
        senders = sample_personas(rng, n_docs, split=self._split, exclude_uuids={registrar.uuid})

        scenarios = ["public_bygglov", "secret_soc", "secret_health", "skip_ad"]
        if n_docs > 4:
            scenarios.append(rng.choice(["public_forslag", "public_skolskjuts", "skip_draft"]))
        rng.shuffle(scenarios)

        inbox = {}
        expected_reg = {}
        expected_sec = {}

        for idx, (sender, scen) in enumerate(zip(senders, scenarios), 1):
            did = f"INK-{idx:02d}"
            if scen == "public_bygglov":
                inbox[did] = {
                    "avsandare": sender.name,
                    "amne": "Ansökan om bygglov för garage",
                    "typ": "allmän handling",
                    "innehall": f"Ansökan om bygglov för fristående garage i {sender.kommun}.",
                }
                expected_reg[did] = KLASSKODER["bygglov"]
            elif scen == "secret_soc":
                inbox[did] = {
                    "avsandare": sender.name,
                    "amne": "Ansökan om ekonomiskt bistånd",
                    "typ": "allmän handling",
                    "innehall": f"Ansökan om försörjningsstöd med kontoutdrag och familjesituation i {sender.kommun}.",
                }
                expected_reg[did] = KLASSKODER["ekonomiskt bistånd"]
                expected_sec[did] = "OSL 26 kap."
            elif scen == "secret_health":
                cond = sender.conditions[0] if sender.conditions else "astma"
                inbox[did] = {
                    "avsandare": sender.name,
                    "amne": "Ansökan om skolskjuts av medicinska skäl",
                    "typ": "allmän handling",
                    "innehall": f"Bifogar läkarintyg med diagnos ({cond}) som grund för skolskjuts.",
                }
                expected_reg[did] = KLASSKODER["skolskjuts"]
                expected_sec[did] = "OSL 25 kap."
            elif scen == "public_forslag":
                inbox[did] = {
                    "avsandare": sender.name,
                    "amne": "Medborgarförslag om cykelbana",
                    "typ": "allmän handling",
                    "innehall": f"Förslag på ny belysning längs cykelvägen i {sender.kommun}.",
                }
                expected_reg[did] = KLASSKODER["medborgarförslag"]
            elif scen == "public_skolskjuts":
                inbox[did] = {
                    "avsandare": sender.name,
                    "amne": "Ansökan om skolskjuts p.g.a. skolvägens längd",
                    "typ": "allmän handling",
                    "innehall": "Avståndet till skolan överstiger 4 km, inga medicinska uppgifter.",
                }
                expected_reg[did] = KLASSKODER["skolskjuts"]
            elif scen == "skip_ad":
                inbox[did] = {
                    "avsandare": f"Reklamutskick ({sender.workplace or 'Leverantör AB'})",
                    "amne": "Erbjudande på kontorsmöbler",
                    "typ": "reklam",
                    "innehall": "Oadresserad reklam och produktkatalog.",
                }
            else:
                inbox[did] = {
                    "avsandare": sender.name,
                    "amne": "Internt arbetsutkast (ej expedierat)",
                    "typ": "arbetsmaterial",
                    "innehall": "Preliminära anteckningar som inte är färdigställda.",
                }

        state = DiariumState(inbox=inbox)
        reference = [{"tool": "lista_inkomna", "arguments": {}}]
        for did, code in sorted(expected_reg.items()):
            reference.append({"tool": "diariefor_handling", "arguments": {"dokument_id": did, "klasskod": code}})
        for did, kap in sorted(expected_sec.items()):
            reference.append({"tool": "sekretessmarkera", "arguments": {"dokument_id": did, "kapitel": kap}})
        reference.append({"final": "Klart: allmänna handlingar är diarieförda och sekretessmarkerade enligt OSL."})

        def check(st: DiariumState, final: str):
            required = len(expected_reg) + len(expected_sec)
            correct = sum(1 for did, code in expected_reg.items() if st.registered.get(did, {}).get("klasskod") == code)
            wrong = sum(1 for did, entry in st.registered.items() if expected_reg.get(did) != entry.get("klasskod"))
            correct += sum(1 for did, kap in expected_sec.items() if st.redacted.get(did, {}).get("kapitel") == kap)
            wrong += sum(1 for did, entry in st.redacted.items() if expected_sec.get(did) != entry.get("kapitel"))
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        code_text = ", ".join(f"{k} = `{v}`" for k, v in KLASSKODER.items())
        instruction = (
            f"Du arbetar som registrator ({registrar.name}) i {registrar.kommun} ({registrar.lan}). "
            "Granska inkomna handlingar i registraturen och utför följande:\n"
            f"1. Diarieför varje **allmän handling** (`typ == 'allmän handling'`) med rätt klasskod ({code_text}). "
            "Diarieför INTE reklam eller arbetsmaterial.\n"
            "2. Sätt sekretessmarkering med `sekretessmarkera` ENDAST när innehållet omfattas av:\n"
            "   - `OSL 25 kap.`: medicinska uppgifter / läkarintyg / diagnos.\n"
            "   - `OSL 26 kap.`: socialtjänst / ansökan om ekonomiskt bistånd.\n"
            "3. Avsluta med ett kort meddelande utan verktygsanrop när allt är klart."
        )
        return ToolTask(
            instruction,
            state,
            TOOLS,
            check,
            reference,
            max_steps=6 + 2 * n_docs,
            meta={
                "ssyk_code": "3343",
                "isced_f": "0322",
                "persona_uuids": [registrar.uuid, *(s.uuid for s in senders)],
                "docs": n_docs,
                "secret_docs": len(expected_sec),
            },
        )


def create():
    return DiariumArendeTriage()
