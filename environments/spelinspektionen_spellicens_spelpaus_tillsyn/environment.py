"""Spelinspektionen: spellicenstillsyn (Spellagen), Spelpaus.se och bonusförbud (SSYK 2615, ISCED-F 0421).

Authentic Swedish Gambling Authority (Spelinspektionen) supervision workflow:
- Lists licensed gambling operators under review (`lista_spelbolag_tillsyn`)
- Checks Spelpaus.se integration & bonus compliance (`hamta_spelpaus_och_bonus`: 14 kap. 9 § Spellagen!)
- Fetches operator GGR & prior warnings (`hamta_spelbolag_ggr`)
- Actions: `avsluta_godkand`, `varning_och_sanktionsavgift`, `aterkalla_spellicens`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Licenstillsyn #{batch_no}, Spelinspektionen ({kommun}, {lan}), jurist {clerk}: pröva {n} licenshavare enligt spellagen (2018:1138).",
    "Spelinspektionen tillsynsbunt #{batch_no} ({clerk}): kontrollera Spelpaus.se-koppling, förbud mot upprepade bonusar och beräkna sanktionsavgift utifrån GGR.",
    "Ärendelista Spelinspektionen ({clerk}, {kommun}): avsluta godkända bolag, meddela varning + sanktionsavgift eller återkalla spellicens vid grova/upprepade brott.",
]


@dataclass
class SpelState:
    ops: dict
    checks: dict
    ggr: dict
    closed_ok: set = field(default_factory=set)
    sanction: dict = field(default_factory=dict)  # arende_id -> msek
    revoked: set = field(default_factory=set)


def lista_spelbolag_tillsyn(state: SpelState):
    return [
        {
            "arende_id": aid,
            **o,
            "avslutad_godkand": aid in state.closed_ok,
            "sanktionsavgift_msek": state.sanction.get(aid),
            "licens_aterkallad": aid in state.revoked,
        }
        for aid, o in state.ops.items()
    ]


def hamta_spelpaus_och_bonus(state: SpelState, arende_id: str):
    if arende_id not in state.checks:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.checks[arende_id]}


def hamta_spelbolag_ggr(state: SpelState, bolag_id: str):
    if bolag_id not in state.ggr:
        raise ToolError(f"okänt bolag_id: {bolag_id}")
    return {"bolag_id": bolag_id, **state.ggr[bolag_id]}


def avsluta_godkand(state: SpelState, arende_id: str):
    if arende_id not in state.ops:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.closed_ok.add(arende_id)
    state.sanction.pop(arende_id, None)
    state.revoked.discard(arende_id)
    return {"status": "avslutad_godkand", "arende_id": arende_id}


def varning_och_sanktionsavgift(state: SpelState, arende_id: str, avgift_msek: int):
    if arende_id not in state.ops:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if avgift_msek <= 0:
        raise ToolError("avgift_msek måste vara positivt")
    state.sanction[arende_id] = int(avgift_msek)
    state.closed_ok.discard(arende_id)
    state.revoked.discard(arende_id)
    return {"status": "varning_och_sanktionsavgift", "arende_id": arende_id, "avgift_msek": int(avgift_msek)}


def aterkalla_spellicens(state: SpelState, arende_id: str, orsak: str):
    if arende_id not in state.ops:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.revoked.add(arende_id)
    state.closed_ok.discard(arende_id)
    state.sanction.pop(arende_id, None)
    return {"status": "licens_aterkallad", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_spelbolag_tillsyn", "Listar tillsynsärenden med arende_id, bolag_id och licenshavare.",
         {"type": "object", "properties": {}, "required": []}, lista_spelbolag_tillsyn),
    Tool("hamta_spelpaus_och_bonus", "Kontrollerar Spelpaus.se-bortfall (spelpaus_brist: bool) och olagliga upprepade bonusar (otillaten_bonus: bool).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_spelpaus_och_bonus),
    Tool("hamta_spelbolag_ggr", "Hämtar nettoomsättning/GGR i MSEK (ggr_msek) och antal tidigare varningar (tidigare_varningar).",
         {"type": "object", "properties": {"bolag_id": {"type": "string"}}, "required": ["bolag_id"]}, hamta_spelbolag_ggr),
    Tool("avsluta_godkand", "Avslutar tillsynen när både Spelpaus.se och bonusregler följs.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, avsluta_godkand, mutates=True),
    Tool("varning_och_sanktionsavgift", "Meddelar varning + sanktionsavgift (MSEK = round(ggr_msek * 0.05)) vid förstagångsöverträdelse (tidigare_varningar == 0).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "avgift_msek": {"type": "integer"}},
          "required": ["arende_id", "avgift_msek"]}, varning_och_sanktionsavgift, mutates=True),
    Tool("aterkalla_spellicens", "Återkallar spellicensen enligt 18 kap. 12 § spellagen vid allvarlig Spelpaus-brist med >= 1 tidigare varning eller dubbla överträdelser + återfall.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, aterkalla_spellicens, mutates=True),
]


class SpelinspektionenSpellicensSpelpausTillsyn(ToolEnvironment):
    id = "spelinspektionen_spellicens_spelpaus_tillsyn"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        names = ["NordBet Sverige AB", "SveaCasino Ltd", "KronoOdds AB", "SkandiSpel AB"]
        rng.shuffle(names)

        scenarios = ["clean_close", "first_bonus_fine", "first_spelpaus_fine", "repeat_revoke"]
        rng.shuffle(scenarios)

        ops, checks, ggr = {}, {}, {}
        exp_ok, exp_sanc, exp_rev = set(), {}, set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"SI-{base + idx}"
            bid = f"BOL-{base + idx}"
            g = rng.randrange(100, 800, 100)
            ops[aid] = {"bolag_id": bid, "licenshavare": names[idx - 1]}

            if scen == "clean_close":
                checks[aid] = {"spelpaus_brist": False, "otillaten_bonus": False}
                ggr[bid] = {"ggr_msek": g, "tidigare_varningar": 0}
                exp_ok.add(aid)
            elif scen == "first_bonus_fine":
                checks[aid] = {"spelpaus_brist": False, "otillaten_bonus": True}
                ggr[bid] = {"ggr_msek": g, "tidigare_varningar": 0}
                exp_sanc[aid] = round(g * 0.05)
            elif scen == "first_spelpaus_fine":
                checks[aid] = {"spelpaus_brist": True, "otillaten_bonus": False}
                ggr[bid] = {"ggr_msek": g, "tidigare_varningar": 0}
                exp_sanc[aid] = round(g * 0.05)
            else:
                checks[aid] = {"spelpaus_brist": True, "otillaten_bonus": rng.choice([True, False])}
                ggr[bid] = {"ggr_msek": g, "tidigare_varningar": rng.randint(1, 2)}
                exp_rev.add(aid)

        state = SpelState(ops=ops, checks=checks, ggr=ggr)

        reference = [{"tool": "lista_spelbolag_tillsyn", "arguments": {}}]
        for aid in sorted(ops):
            bid = ops[aid]["bolag_id"]
            reference.append({"tool": "hamta_spelpaus_och_bonus", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_spelbolag_ggr", "arguments": {"bolag_id": bid}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "avsluta_godkand", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_rev):
            reference.append({"tool": "aterkalla_spellicens", "arguments": {"arende_id": aid, "orsak": "upprepad överträdelse av spellagen / Spelpaus"}})
        for aid, msek in sorted(exp_sanc.items()):
            reference.append({"tool": "varning_och_sanktionsavgift", "arguments": {"arende_id": aid, "avgift_msek": msek}})
        reference.append({"final": "Klart: samtliga licenstillsynsärenden hos Spelinspektionen är handlagda."})

        def check(st: SpelState, final: str):
            required = len(exp_ok) + len(exp_sanc) + len(exp_rev)
            correct = (
                sum(1 for a in exp_ok if a in st.closed_ok)
                + sum(1 for a, m in exp_sanc.items() if st.sanction.get(a) == m)
                + sum(1 for a in exp_rev if a in st.revoked)
            )
            wrong = (
                sum(1 for a in st.closed_ok if a not in exp_ok)
                + sum(1 for a, m in st.sanction.items() if exp_sanc.get(a) != m)
                + sum(1 for a in st.revoked if a not in exp_rev)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(ops), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Bedöm varje licenshavare:\n"
            "1. **Godkänd** (`avsluta_godkand`): om både `spelpaus_brist == false` och `otillaten_bonus == false`.\n"
            "2. **Återkalla licens** (`aterkalla_spellicens`): om överträdelse föreligger (`spelpaus_brist` eller `otillaten_bonus`) OCH `tidigare_varningar >= 1`.\n"
            "3. **Varning + sanktionsavgift** (`varning_och_sanktionsavgift`): om överträdelse föreligger och `tidigare_varningar == 0` -> `avgift_msek = round(ggr_msek × 0.05)`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2615", "isced_f": "0421", "agency": "Spelinspektionen",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return SpelinspektionenSpellicensSpelpausTillsyn()
