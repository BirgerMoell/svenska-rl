"""AKC (Center mot arbetslivskriminalitet): multi-myndighetsrouting enligt lag (2016:774) (SSYK 3352, ISCED-F 0421).

Archetype 5 (Cross-Agency Coordination & OSL Secrecy-Breaking):
Joint Swedish anti-labor-crime center (AKC: Skatteverket, Arbetsmiljöverket, Migrationsverket, EBM).
Inspects multi-agency field-inspection findings and routes notifications to the EXACT
subset of partner agencies authorized under Lag (2016:774) om uppgiftsskyldighet vid samverkan.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "AKC-insats #{batch_no} ({kommun}, {lan}), samverkanskoordinator {clerk}: routa fynd från {n} gemensamma arbetsplatskontroller till exakt rätt samverkansmyndigheter enligt lag (2016:774).",
    "Arbetslivskriminalitet #{batch_no} (AKC, {clerk}): underrätta Skatteverket, Arbetsmiljöverket, Migrationsverket och/eller EBM enbart när respektive lagkriterium är uppfyllt.",
    "Samverkanslista AKC ({clerk}, {kommun}): skicka korrekta myndighetsunderrättelser utan att överdela obehöriga uppgifter.",
]


@dataclass
class AkcState:
    raids: dict
    findings: dict
    notified: dict = field(default_factory=dict)  # akc_id -> set of agency names


def lista_akc_kontroller(state: AkcState):
    return [
        {"akc_id": aid, **r, "underrattade": sorted(state.notified.get(aid, set()))}
        for aid, r in state.raids.items()
    ]


def hamta_kontrollfynd(state: AkcState, akc_id: str):
    if akc_id not in state.findings:
        raise ToolError(f"okänt akc_id: {akc_id}")
    return {"akc_id": akc_id, **state.findings[akc_id]}


def underratta_myndighet(state: AkcState, akc_id: str, myndighet: str):
    if akc_id not in state.raids:
        raise ToolError(f"okänt akc_id: {akc_id}")
    valid = {"Skatteverket", "Arbetsmiljoverket", "Migrationsverket", "Ekobrottsmyndigheten"}
    if myndighet not in valid:
        raise ToolError(f"ogiltig myndighet: {myndighet}. Välj bland: {sorted(valid)}")
    state.notified.setdefault(akc_id, set()).add(myndighet)
    return {"status": "underrattad", "akc_id": akc_id, "myndighet": myndighet}


TOOLS = [
    Tool("lista_akc_kontroller", "Listar genomförda AKC-kontroller med akc_id, arbetsplats och bransch.",
         {"type": "object", "properties": {}, "required": []}, lista_akc_kontroller),
    Tool("hamta_kontrollfynd", "Hämtar fynd: svart_arbetskraft (bool), saknat_arbetstillstand (bool), allvarlig_arbetsmiljorisk (bool), falska_fakturor_storskaligt (bool).",
         {"type": "object", "properties": {"akc_id": {"type": "string"}}, "required": ["akc_id"]}, hamta_kontrollfynd),
    Tool("underratta_myndighet", "Skickar lagstadgad underrättelse (lag 2016:774) till 'Skatteverket', 'Arbetsmiljoverket', 'Migrationsverket' eller 'Ekobrottsmyndigheten'.",
         {"type": "object", "properties": {"akc_id": {"type": "string"}, "myndighet": {"type": "string"}},
          "required": ["akc_id", "myndighet"]}, underratta_myndighet, mutates=True),
]


class SamverkanSkatteverketKfmEbmRouting(ToolEnvironment):
    id = "samverkan_skatteverket_kfm_ebm_routing"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        raids, findings, expected = {}, {}, {}
        combos = [
            ("Byggarbetsplats", {"svart_arbetskraft": True, "saknat_arbetstillstand": False, "allvarlig_arbetsmiljorisk": True, "falska_fakturor_storskaligt": False}),
            ("Restaurangkök", {"svart_arbetskraft": True, "saknat_arbetstillstand": True, "allvarlig_arbetsmiljorisk": False, "falska_fakturor_storskaligt": False}),
            ("Bemanningsföretag", {"svart_arbetskraft": False, "saknat_arbetstillstand": False, "allvarlig_arbetsmiljorisk": False, "falska_fakturor_storskaligt": True}),
        ]
        rng.shuffle(combos)

        for idx, (site, fnd) in enumerate(combos, 1):
            aid = f"AKC-{base + idx}"
            raids[aid] = {"arbetsplats": f"{site} #{idx}"}
            findings[aid] = fnd
            exp = set()
            if fnd["svart_arbetskraft"]:
                exp.add("Skatteverket")
            if fnd["allvarlig_arbetsmiljorisk"]:
                exp.add("Arbetsmiljoverket")
            if fnd["saknat_arbetstillstand"]:
                exp.add("Migrationsverket")
            if fnd["falska_fakturor_storskaligt"]:
                exp.add("Ekobrottsmyndigheten")
            expected[aid] = exp

        state = AkcState(raids=raids, findings=findings)

        reference = [{"tool": "lista_akc_kontroller", "arguments": {}}]
        for aid in sorted(raids):
            reference.append({"tool": "hamta_kontrollfynd", "arguments": {"akc_id": aid}})
        for aid in sorted(expected):
            for ag in sorted(expected[aid]):
                reference.append({"tool": "underratta_myndighet", "arguments": {"akc_id": aid, "myndighet": ag}})
        reference.append({"final": "Klart: samtliga AKC-fynd har routats till behöriga myndigheter."})

        def check(st: AkcState, final: str):
            req_pairs = {(a, g) for a, gs in expected.items() for g in gs}
            got_pairs = {(a, g) for a, gs in st.notified.items() for g in gs}
            correct = len(req_pairs & got_pairs)
            wrong = len(got_pairs - req_pairs)
            score = max(0.0, (correct - wrong) / max(1, len(req_pairs)))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": len(req_pairs)}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(raids), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Anropa `underratta_myndighet` för varje uppfyllt kriterium (och skicka ALDRIG obehöriga underrättelser):\n"
            "- `svart_arbetskraft == true` -> `Skatteverket`\n"
            "- `allvarlig_arbetsmiljorisk == true` -> `Arbetsmiljoverket`\n"
            "- `saknat_arbetstillstand == true` -> `Migrationsverket`\n"
            "- `falska_fakturor_storskaligt == true` -> `Ekobrottsmyndigheten`\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=18,
            meta={"ssyk_code": "3352", "isced_f": "0421", "agency": "AKC",
                  "archetype": "cross_agency_osl", "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return SamverkanSkatteverketKfmEbmRouting()
