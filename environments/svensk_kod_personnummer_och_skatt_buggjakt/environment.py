"""Myndighets-IT: buggjakt i svensk personnummer-, samordningsnummer- och organisationsnummervalidering (SSYK 2512, ISCED-F 0613).

Archetype 8 (Swedish Code & Data-Format Engineering):
Inspects failing validation test cases (`lista_testfall`) and buggy Swedish ID validator rules
(`inspektera_kodregel`), diagnoses the exact Swedish domain bug:
- `samordningsnummer` (day = 61..91 rejected by naive `1 <= dd <= 31` check!)
- `organisationsnummer` (middle digits `mm >= 20` rejected by naive `1 <= mm <= 12` check!)
- `personnummer` 100-year `+` separator rejected by naive `'-' only` check!
- Clean rule passing all unit tests -> `godkann_modul`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Buggjakt Myndighets-IT #{batch_no} ({kommun}, {lan}), utvecklare {clerk}: granska {n} svenska ID-valideringsmoduler, kör enhetstester och patcha exakt rätt domänfel.",
    "Kodgranskning #{batch_no} ({clerk}): felsök stöd för samordningsnummer (dag 61–91), organisationsnummer (månad >= 20) och '+'-tecken för 100-åringar.",
    "Pull-request #{batch_no} ({clerk}, {kommun}): diagnostisera trasiga valideringsregler och applicera rätt patch per modul.",
]


@dataclass
class IdBugState:
    modules: dict
    tests: dict
    patched: dict = field(default_factory=dict)  # mod_id -> patch_typ
    approved: set = field(default_factory=set)


def lista_moduler(state: IdBugState):
    return [
        {"mod_id": mid, **m, "patchad": state.patched.get(mid), "godkand": mid in state.approved}
        for mid, m in state.modules.items()
    ]


def kor_enhetstest(state: IdBugState, mod_id: str):
    if mod_id not in state.tests:
        raise ToolError(f"okänt mod_id: {mod_id}")
    return {"mod_id": mod_id, **state.tests[mod_id]}


def patcha_valideringsregel(state: IdBugState, mod_id: str, patch_typ: str):
    if mod_id not in state.modules:
        raise ToolError(f"okänt mod_id: {mod_id}")
    valid = {"tillat_samordningsnummer_61_91", "tillat_orgnr_manad_ge_20", "tillat_plus_separator_100ar"}
    if patch_typ not in valid:
        raise ToolError(f"ogiltig patch_typ: {patch_typ}. Välj bland: {sorted(valid)}")
    state.patched[mod_id] = patch_typ
    state.approved.discard(mod_id)
    return {"status": "patchad", "mod_id": mod_id, "patch_typ": patch_typ}


def godkann_modul(state: IdBugState, mod_id: str):
    if mod_id not in state.modules:
        raise ToolError(f"okänt mod_id: {mod_id}")
    state.approved.add(mod_id)
    state.patched.pop(mod_id, None)
    return {"status": "godkand", "mod_id": mod_id}


TOOLS = [
    Tool("lista_moduler", "Listar svenska ID-valideringsmoduler i PR:en med mod_id, filnamn och kodsnutt.",
         {"type": "object", "properties": {}, "required": []}, lista_moduler),
    Tool("kor_enhetstest", "Kör enhetstester mot modulen och returnerar passerade/fallerande testfall samt felmeddelande.",
         {"type": "object", "properties": {"mod_id": {"type": "string"}}, "required": ["mod_id"]}, kor_enhetstest),
    Tool("patcha_valideringsregel", "Applicerar rätt domänpatch: 'tillat_samordningsnummer_61_91', 'tillat_orgnr_manad_ge_20' eller 'tillat_plus_separator_100ar'.",
         {"type": "object", "properties": {"mod_id": {"type": "string"}, "patch_typ": {"type": "string"}},
          "required": ["mod_id", "patch_typ"]}, patcha_valideringsregel, mutates=True),
    Tool("godkann_modul", "Godkänner modul där samtliga enhetstester passerar.",
         {"type": "object", "properties": {"mod_id": {"type": "string"}}, "required": ["mod_id"]}, godkann_modul, mutates=True),
]


class SvenskKodPersonnummerOchSkattBuggjakt(ToolEnvironment):
    id = "svensk_kod_personnummer_och_skatt_buggjakt"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(100, 850)

        scenarios = ["bug_samordning", "bug_orgnr", "bug_plus_100", "clean_luhn"]
        rng.shuffle(scenarios)

        modules, tests = {}, {}
        exp_patch, exp_ok = {}, set()

        for idx, scen in enumerate(scenarios, 1):
            mid = f"MOD-{base + idx}"
            if scen == "bug_samordning":
                modules[mid] = {"fil": "samordning.py", "kod": "if not (1 <= dd <= 31): raise ValueError('ogiltig dag')"}
                tests[mid] = {"passed": False, "failing_input": "19880475-1234", "error": "ValueError: ogiltig dag (75 är giltigt samordningsnummer, 15 + 60)"}
                exp_patch[mid] = "tillat_samordningsnummer_61_91"
            elif scen == "bug_orgnr":
                modules[mid] = {"fil": "orgnr.py", "kod": "if not (1 <= mm <= 12): raise ValueError('ogiltig månad')"}
                tests[mid] = {"passed": False, "failing_input": "556016-0680", "error": "ValueError: ogiltig månad (60 är giltigt för svenskt organisationsnummer, >= 20)"}
                exp_patch[mid] = "tillat_orgnr_manad_ge_20"
            elif scen == "bug_plus_100":
                modules[mid] = {"fil": "pnr_parse.py", "kod": "if sep != '-': raise ValueError('endast bindestreck')"}
                tests[mid] = {"passed": False, "failing_input": "240512+1234", "error": "ValueError: endast bindestreck ('+' används för personer >= 100 år)"}
                exp_patch[mid] = "tillat_plus_separator_100ar"
            else:
                modules[mid] = {"fil": "luhn_mod10.py", "kod": "return (10 - sum(luhn_digits) % 10) % 10 == check_digit"}
                tests[mid] = {"passed": True, "failing_input": None, "error": None}
                exp_ok.add(mid)

        state = IdBugState(modules=modules, tests=tests)

        reference = [{"tool": "lista_moduler", "arguments": {}}]
        for mid in sorted(modules):
            reference.append({"tool": "kor_enhetstest", "arguments": {"mod_id": mid}})
        for mid, pt in sorted(exp_patch.items()):
            reference.append({"tool": "patcha_valideringsregel", "arguments": {"mod_id": mid, "patch_typ": pt}})
        for mid in sorted(exp_ok):
            reference.append({"tool": "godkann_modul", "arguments": {"mod_id": mid}})
        reference.append({"final": "Klart: samtliga svenska ID-valideringsmoduler är testade och patchade."})

        def check(st: IdBugState, final: str):
            required = len(exp_patch) + len(exp_ok)
            correct = (
                sum(1 for m, p in exp_patch.items() if st.patched.get(m) == p)
                + sum(1 for m in exp_ok if m in st.approved)
            )
            wrong = (
                sum(1 for m, p in st.patched.items() if exp_patch.get(m) != p)
                + sum(1 for m in st.approved if m not in exp_ok)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(modules), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Kör `kor_enhetstest` för varje modul:\n"
            "- Om testet passerar (`passed == true`) -> `godkann_modul`.\n"
            "- Om testet fallerar -> applicera rätt `patcha_valideringsregel` (`tillat_samordningsnummer_61_91`, `tillat_orgnr_manad_ge_20` eller `tillat_plus_separator_100ar`).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=18,
            meta={"ssyk_code": "2512", "isced_f": "0613", "agency": "Myndighets-IT",
                  "archetype": "swedish_code_engineering", "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return SvenskKodPersonnummerOchSkattBuggjakt()
