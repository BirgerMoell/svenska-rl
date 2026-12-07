"""Skolverket: lärarlegitimation, ämnesbehörighet (hp) och belastningsregister (SSYK 2351, ISCED-F 0111).

Authentic Swedish National Agency for Education (Skolverket) credentialing workflow:
- Lists teacher certification applications (`lista_legitimationsansokningar`)
- Fetches Ladok degree & subject credits (`hamta_ladok_utdrag`: lärarexamen, subject hp)
- Checks criminal record extract (`hamta_belastningsregister`: 2 kap. 16 § Skollagen)
- Actions: `utfarda_legitimation`, `begar_komplettering`, `avsla_legitimation`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Ärendekö Skolverket ({kommun}, {lan}), handläggare {clerk}, bunt #{batch_no}: pröva {n} ansökningar om lärarlegitimation och ämnesbehörighet enligt 2 kap. Skollagen.",
    "Legitimationsgranskning #{batch_no} (Skolverket, {clerk}): verifiera lärarexamen, högskolepoäng för sökt stadium och belastningsregister.",
    "Handläggarlista Skolverket ({clerk}, {kommun}): utfärda legitimation för behöriga sökande, begär komplettering eller avslå enligt behörighetsförordningen.",
]


@dataclass
class SkolverketState:
    apps: dict
    ladok: dict
    records: dict
    issued: dict = field(default_factory=dict)     # arende_id -> stadium ("7-9" | "gymnasium")
    comp_req: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_legitimationsansokningar(state: SkolverketState):
    return [
        {
            "arende_id": aid,
            **a,
            "utfardad_stadium": state.issued.get(aid),
            "komplettering_begard": aid in state.comp_req,
            "avslag": aid in state.denied,
        }
        for aid, a in state.apps.items()
    ]


def hamta_ladok_utdrag(state: SkolverketState, person_id: str):
    if person_id not in state.ladok:
        raise ToolError(f"okänd person_id: {person_id}")
    return {"person_id": person_id, **state.ladok[person_id]}


def hamta_belastningsregister(state: SkolverketState, person_id: str):
    if person_id not in state.records:
        raise ToolError(f"okänd person_id: {person_id}")
    return {"person_id": person_id, **state.records[person_id]}


def utfarda_legitimation(state: SkolverketState, arende_id: str, stadium: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if stadium not in {"7-9", "gymnasium"}:
        raise ToolError("stadium måste vara '7-9' eller 'gymnasium'")
    state.issued[arende_id] = stadium
    state.comp_req.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "utfardad", "arende_id": arende_id, "stadium": stadium}


def begar_komplettering(state: SkolverketState, arende_id: str, handling: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.comp_req.add(arende_id)
    state.issued.pop(arende_id, None)
    state.denied.discard(arende_id)
    return {"status": "komplettering_begard", "arende_id": arende_id, "handling": handling}


def avsla_legitimation(state: SkolverketState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.issued.pop(arende_id, None)
    state.comp_req.discard(arende_id)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_legitimationsansokningar", "Listar ansökningar om lärarlegitimation med person_id, ämne och sökt stadium ('7-9' eller 'gymnasium').",
         {"type": "object", "properties": {}, "required": []}, lista_legitimationsansokningar),
    Tool("hamta_ladok_utdrag", "Hämtar lärarexamen (bool), antal högskolepoäng i sökt ämne och om examensbevis är verifierat.",
         {"type": "object", "properties": {"person_id": {"type": "string"}}, "required": ["person_id"]}, hamta_ladok_utdrag),
    Tool("hamta_belastningsregister", "Kontrollerar belastningsregister enligt 2 kap. 16 § Skollagen (hinder_foreligger).",
         {"type": "object", "properties": {"person_id": {"type": "string"}}, "required": ["person_id"]}, hamta_belastningsregister),
    Tool("utfarda_legitimation", "Utfärdar lärarlegitimation för godkänt stadium ('7-9' eller 'gymnasium').",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "stadium": {"type": "string"}},
          "required": ["arende_id", "stadium"]}, utfarda_legitimation, mutates=True),
    Tool("begar_komplettering", "Begär in saknat verifierat examensbevis eller UHR-utlåtande.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "handling": {"type": "string"}},
          "required": ["arende_id", "handling"]}, begar_komplettering, mutates=True),
    Tool("avsla_legitimation", "Avslår ansökan vid hinder i belastningsregister, saknad lärarexamen eller för få högskolepoäng.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_legitimation, mutates=True),
]


class SkolverketLararlegitimationBehorighet(ToolEnvironment):
    id = "skolverket_lararlegitimation_behorighet"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        subjects = ["Matematik", "Svenska", "Engelska", "Fysik", "Historia", "Biologi"]

        scenarios = ["approve_gym", "downgrade_79_or_approve", "missing_cert", "deny_record_or_hp"]
        rng.shuffle(scenarios)

        apps, ladok, records = {}, {}, {}
        exp_issue, exp_comp, exp_deny = {}, set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            aid = f"SKV-{base + idx}"
            pid = f"LAR-{base + idx}"
            applicant = sample_persona(rng, split=self._split)
            uuids.append(applicant.uuid)
            subj = rng.choice(subjects)

            if scen == "approve_gym":
                apps[aid] = {"person_id": pid, "sokande": applicant.name, "amne": subj, "sokt_stadium": "gymnasium"}
                ladok[pid] = {"lararexamen": True, "examensbevis_verifierat": True, "amnes_hp": rng.choice([90, 105, 120])}
                records[pid] = {"hinder_foreligger": False}
                exp_issue[aid] = "gymnasium"
            elif scen == "downgrade_79_or_approve":
                # Applied for 7-9 with >= 45 hp -> approved for 7-9
                apps[aid] = {"person_id": pid, "sokande": applicant.name, "amne": subj, "sokt_stadium": "7-9"}
                ladok[pid] = {"lararexamen": True, "examensbevis_verifierat": True, "amnes_hp": rng.choice([45, 60, 75])}
                records[pid] = {"hinder_foreligger": False}
                exp_issue[aid] = "7-9"
            elif scen == "missing_cert":
                apps[aid] = {"person_id": pid, "sokande": applicant.name, "amne": subj, "sokt_stadium": "gymnasium"}
                ladok[pid] = {"lararexamen": True, "examensbevis_verifierat": False, "amnes_hp": 90}
                records[pid] = {"hinder_foreligger": False}
                exp_comp.add(aid)
            else:
                reason = rng.choice(["record", "low_hp", "no_degree"])
                apps[aid] = {"person_id": pid, "sokande": applicant.name, "amne": subj, "sokt_stadium": "gymnasium"}
                if reason == "record":
                    ladok[pid] = {"lararexamen": True, "examensbevis_verifierat": True, "amnes_hp": 90}
                    records[pid] = {"hinder_foreligger": True}
                elif reason == "low_hp":
                    ladok[pid] = {"lararexamen": True, "examensbevis_verifierat": True, "amnes_hp": 60}  # < 90 hp for gymnasium
                    records[pid] = {"hinder_foreligger": False}
                else:
                    ladok[pid] = {"lararexamen": False, "examensbevis_verifierat": True, "amnes_hp": 90}
                    records[pid] = {"hinder_foreligger": False}
                exp_deny.add(aid)

        state = SkolverketState(apps=apps, ladok=ladok, records=records)

        reference = [{"tool": "lista_legitimationsansokningar", "arguments": {}}]
        for aid in sorted(apps):
            pid = apps[aid]["person_id"]
            reference.append({"tool": "hamta_ladok_utdrag", "arguments": {"person_id": pid}})
            reference.append({"tool": "hamta_belastningsregister", "arguments": {"person_id": pid}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_legitimation", "arguments": {"arende_id": aid, "orsak": "uppfyller ej krav i Skollagen/behörighetsförordningen"}})
        for aid in sorted(exp_comp):
            reference.append({"tool": "begar_komplettering", "arguments": {"arende_id": aid, "handling": "verifierat examensbevis"}})
        for aid, stg in sorted(exp_issue.items()):
            reference.append({"tool": "utfarda_legitimation", "arguments": {"arende_id": aid, "stadium": stg}})
        reference.append({"final": "Klart: samtliga ansökningar om lärarlegitimation har handlagts."})

        def check(st: SkolverketState, final: str):
            required = len(exp_issue) + len(exp_comp) + len(exp_deny)
            correct = (
                sum(1 for a, s in exp_issue.items() if st.issued.get(a) == s)
                + sum(1 for a in exp_comp if a in st.comp_req)
                + sum(1 for a in exp_deny if a in st.denied)
            )
            wrong = (
                sum(1 for a, s in st.issued.items() if exp_issue.get(a) != s)
                + sum(1 for a in st.comp_req if a not in exp_comp)
                + sum(1 for a in st.denied if a not in exp_deny)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan i följande ordning:\n"
            "1. **Avslag direkt** (`avsla_legitimation`): om `hinder_foreligger == true` eller `lararexamen == false`.\n"
            "2. **Begär komplettering** (`begar_komplettering`): om `examensbevis_verifierat == false`.\n"
            "3. **Pröva högskolepoäng för sökt stadium**:\n"
            "   - För `gymnasium` krävs `amnes_hp >= 90`.\n"
            "   - För `7-9` krävs `amnes_hp >= 45`.\n"
            "   - Uppfylls kravet -> `utfarda_legitimation(stadium=sokt_stadium)`, annars -> `avsla_legitimation`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2351", "isced_f": "0111", "agency": "Skolverket",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return SkolverketLararlegitimationBehorighet()
