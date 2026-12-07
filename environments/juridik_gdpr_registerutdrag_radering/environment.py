"""Dataskyddsombud (DPO): GDPR-begäran om registerutdrag (Art. 15) och radering (Art. 17) mot Bokföringslagen (SSYK 2615, ISCED-F 0421).

Authentic Swedish corporate/public Data Protection Officer (DPO) workflow:
- Lists GDPR data-subject requests (`lista_gdpr_begaran`)
- Checks BankID / identity verification (`hamta_identitetskontroll`)
- Checks legal retention locks (`hamta_lagringskrav`: 7-year Bokföringslagen BFL override!)
- Actions: `begar_id_verifiering`, `radera_personuppgifter`, `behall_lagkrav_bfl`, `lamna_registerutdrag`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "DPO-ärendekö #{batch_no} ({kommun}, {lan}), dataskyddshandläggare {clerk}: handlägg {n} registrerades begäranden enligt GDPR art. 15 och art. 17.",
    "GDPR-granskning #{batch_no} (Dataskyddskontoret, {clerk}): kontrollera BankID-verifiering och lagstadgad arkiveringsplikt (7 år enligt BFL) innan radering eller utdrag.",
    "Registrerades rättigheter #{batch_no} ({clerk}, {kommun}): verifiera identitet, lämna registerutdrag, radera uppgifter eller neka radering p.g.a. bokföringslagen.",
]


@dataclass
class DpoState:
    reqs: dict
    ident: dict
    retention: dict
    verify_id: set = field(default_factory=set)
    erased: set = field(default_factory=set)
    kept_bfl: set = field(default_factory=set)
    exported: set = field(default_factory=set)


def lista_gdpr_begaran(state: DpoState):
    return [
        {
            "req_id": rid,
            **r,
            "id_verifiering_begard": rid in state.verify_id,
            "raderad": rid in state.erased,
            "behallen_lagkrav": rid in state.kept_bfl,
            "registerutdrag_skickat": rid in state.exported,
        }
        for rid, r in state.reqs.items()
    ]


def hamta_identitetskontroll(state: DpoState, req_id: str):
    if req_id not in state.ident:
        raise ToolError(f"okänt req_id: {req_id}")
    return {"req_id": req_id, **state.ident[req_id]}


def hamta_lagringskrav(state: DpoState, req_id: str):
    if req_id not in state.retention:
        raise ToolError(f"okänt req_id: {req_id}")
    return {"req_id": req_id, **state.retention[req_id]}


def begar_id_verifiering(state: DpoState, req_id: str):
    if req_id not in state.reqs:
        raise ToolError(f"okänt req_id: {req_id}")
    state.verify_id.add(req_id)
    state.erased.discard(req_id)
    state.kept_bfl.discard(req_id)
    state.exported.discard(req_id)
    return {"status": "id_verifiering_begard", "req_id": req_id}


def radera_personuppgifter(state: DpoState, req_id: str):
    if req_id not in state.reqs:
        raise ToolError(f"okänt req_id: {req_id}")
    state.erased.add(req_id)
    state.verify_id.discard(req_id)
    state.kept_bfl.discard(req_id)
    state.exported.discard(req_id)
    return {"status": "raderad", "req_id": req_id}


def behall_lagkrav_bfl(state: DpoState, req_id: str, lagrum: str):
    if req_id not in state.reqs:
        raise ToolError(f"okänt req_id: {req_id}")
    state.kept_bfl.add(req_id)
    state.verify_id.discard(req_id)
    state.erased.discard(req_id)
    state.exported.discard(req_id)
    return {"status": "behallen_lagkrav", "req_id": req_id, "lagrum": lagrum}


def lamna_registerutdrag(state: DpoState, req_id: str):
    if req_id not in state.reqs:
        raise ToolError(f"okänt req_id: {req_id}")
    state.exported.add(req_id)
    state.verify_id.discard(req_id)
    state.erased.discard(req_id)
    state.kept_bfl.discard(req_id)
    return {"status": "registerutdrag_skickat", "req_id": req_id}


TOOLS = [
    Tool("lista_gdpr_begaran", "Listar inkomna GDPR-begäranden med req_id, registrerad och typ ('registerutdrag' eller 'radering').",
         {"type": "object", "properties": {}, "required": []}, lista_gdpr_begaran),
    Tool("hamta_identitetskontroll", "Kontrollerar om den registrerade verifierat sin identitet med BankID (identitet_verifierad: bool).",
         {"type": "object", "properties": {"req_id": {"type": "string"}}, "required": ["req_id"]}, hamta_identitetskontroll),
    Tool("hamta_lagringskrav", "Kontrollerar om lagstadgad lagringsplikt (t.ex. 7 kap. 2 § BFL, 7 år) hindrar radering (bfl_sparr: bool).",
         {"type": "object", "properties": {"req_id": {"type": "string"}}, "required": ["req_id"]}, hamta_lagringskrav),
    Tool("begar_id_verifiering", "Begär BankID-verifiering innan personuppgifter lämnas ut eller raderas (art. 12.6 GDPR).",
         {"type": "object", "properties": {"req_id": {"type": "string"}}, "required": ["req_id"]}, begar_id_verifiering, mutates=True),
    Tool("radera_personuppgifter", "Verkställer radering enligt art. 17 GDPR när identitet är verifierad och ingen BFL-spärr råder.",
         {"type": "object", "properties": {"req_id": {"type": "string"}}, "required": ["req_id"]}, radera_personuppgifter, mutates=True),
    Tool("behall_lagkrav_bfl", "Avslår raderingsbegäran p.g.a. rättslig förpliktelse enligt art. 17.3 b GDPR och 7 kap. 2 § BFL.",
         {"type": "object", "properties": {"req_id": {"type": "string"}, "lagrum": {"type": "string"}},
          "required": ["req_id", "lagrum"]}, behall_lagkrav_bfl, mutates=True),
    Tool("lamna_registerutdrag", "Lämnar ut registerutdrag enligt art. 15 GDPR för verifierad registrerad.",
         {"type": "object", "properties": {"req_id": {"type": "string"}}, "required": ["req_id"]}, lamna_registerutdrag, mutates=True),
]


class JuridikGdprRegisterutdragRadering(ToolEnvironment):
    id = "juridik_gdpr_registerutdrag_radering"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["unverified_id", "erase_ok", "erase_blocked_bfl", "export_art15"]
        rng.shuffle(scenarios)

        reqs, ident, retention = {}, {}, {}
        exp_id, exp_er, exp_bfl, exp_ex = set(), set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            rid = f"DSR-{base + idx}"
            person = sample_persona(rng, split=self._split)
            uuids.append(person.uuid)

            if scen == "unverified_id":
                reqs[rid] = {"namn": person.name, "typ": rng.choice(["registerutdrag", "radering"])}
                ident[rid] = {"identitet_verifierad": False, "kanal": "overifierad e-post"}
                retention[rid] = {"bfl_sparr": False}
                exp_id.add(rid)
            elif scen == "erase_ok":
                reqs[rid] = {"namn": person.name, "typ": "radering"}
                ident[rid] = {"identitet_verifierad": True, "kanal": "BankID"}
                retention[rid] = {"bfl_sparr": False}
                exp_er.add(rid)
            elif scen == "erase_blocked_bfl":
                reqs[rid] = {"namn": person.name, "typ": "radering"}
                ident[rid] = {"identitet_verifierad": True, "kanal": "BankID"}
                retention[rid] = {"bfl_sparr": True, "orsak": "fakturaunderlag < 7 år (7 kap. 2 § BFL)"}
                exp_bfl.add(rid)
            else:
                reqs[rid] = {"namn": person.name, "typ": "registerutdrag"}
                ident[rid] = {"identitet_verifierad": True, "kanal": "BankID"}
                retention[rid] = {"bfl_sparr": True}  # BFL does NOT block Art. 15 access!
                exp_ex.add(rid)

        state = DpoState(reqs=reqs, ident=ident, retention=retention)

        reference = [{"tool": "lista_gdpr_begaran", "arguments": {}}]
        for rid in sorted(reqs):
            reference.append({"tool": "hamta_identitetskontroll", "arguments": {"req_id": rid}})
            reference.append({"tool": "hamta_lagringskrav", "arguments": {"req_id": rid}})
        for rid in sorted(exp_id):
            reference.append({"tool": "begar_id_verifiering", "arguments": {"req_id": rid}})
        for rid in sorted(exp_bfl):
            reference.append({"tool": "behall_lagkrav_bfl", "arguments": {"req_id": rid, "lagrum": "7 kap. 2 § BFL / art. 17.3 b GDPR"}})
        for rid in sorted(exp_er):
            reference.append({"tool": "radera_personuppgifter", "arguments": {"req_id": rid}})
        for rid in sorted(exp_ex):
            reference.append({"tool": "lamna_registerutdrag", "arguments": {"req_id": rid}})
        reference.append({"final": "Klart: samtliga GDPR-begäranden har handlagts."})

        def check(st: DpoState, final: str):
            required = len(exp_id) + len(exp_er) + len(exp_bfl) + len(exp_ex)
            correct = (
                sum(1 for r in exp_id if r in st.verify_id)
                + sum(1 for r in exp_er if r in st.erased)
                + sum(1 for r in exp_bfl if r in st.kept_bfl)
                + sum(1 for r in exp_ex if r in st.exported)
            )
            wrong = (
                sum(1 for r in st.verify_id if r not in exp_id)
                + sum(1 for r in st.erased if r not in exp_er)
                + sum(1 for r in st.kept_bfl if r not in exp_bfl)
                + sum(1 for r in st.exported if r not in exp_ex)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(reqs), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje begäran i prioritetsordning:\n"
            "1. **Identitetskontroll** (`begar_id_verifiering`): om `identitet_verifierad == false`.\n"
            "2. **Registerutdrag (Art. 15)** (`lamna_registerutdrag`): om `typ == \"registerutdrag\"` och identitet är verifierad (BFL-spärr hindrar INTE registerutdrag).\n"
            "3. **Radering (Art. 17)**:\n"
            "   - Om `bfl_sparr == true` -> `behall_lagkrav_bfl`.\n"
            "   - Om `bfl_sparr == false` -> `radera_personuppgifter`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2615", "isced_f": "0421", "agency": "Dataskyddskontoret",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return JuridikGdprRegisterutdragRadering()
