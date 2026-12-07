"""Allmänna reklamationsnämnden (ARN): prövningsförutsättningar, beloppsgränser och 1-årsfrist (SSYK 2611, ISCED-F 0421).

Authentic Swedish National Board for Consumer Disputes (ARN) intake-triage workflow:
- Lists incoming consumer dispute filings (`lista_arn_anmalningar`)
- Fetches dispute amount & category threshold (`hamta_tvistebelopp`: 500 kr skor/textil, 1 000 kr elektronik/resor, 2 000 kr bank/bostad)
- Fetches merchant rejection & filing date (`hamta_klagomalshistorik`: foretag_avvisat: bool, manader_sedan_klagomal <= 12)
- Actions: `avvisa_ej_klagat_till_foretag`, `avvisa_for_sent_arn`, `avvisa_under_beloppsgrans`, `ta_upp_till_provning`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Intagskö ARN ({kommun}, {lan}), föredragande {clerk}, bunt #{batch_no}: kontrollera prövningsförutsättningar för {n} konsumenttvister enligt ARN:s instruktion.",
    "ARN-granskning #{batch_no} ({clerk}): pröva föregående reklamation till företaget, 12-månadersfristen och avdelningens värdegräns (500 / 1 000 / 2 000 kr).",
    "Ärendelista ARN ({clerk}, {kommun}): avvisa ej prövningsbara anmälningar eller ta upp tvisten till sakprövning i nämnden.",
]


@dataclass
class ArnState:
    cases: dict
    values: dict
    history: dict
    no_prior: set = field(default_factory=set)
    too_late: set = field(default_factory=set)
    too_low: set = field(default_factory=set)
    accepted: set = field(default_factory=set)


def lista_arn_anmalningar(state: ArnState):
    return [
        {
            "arn_id": aid,
            **c,
            "avvisad_ej_klagat": aid in state.no_prior,
            "avvisad_for_sent": aid in state.too_late,
            "avvisad_belopp": aid in state.too_low,
            "upptagen_provning": aid in state.accepted,
        }
        for aid, c in state.cases.items()
    ]


def hamta_tvistebelopp(state: ArnState, arn_id: str):
    if arn_id not in state.values:
        raise ToolError(f"okänt arn_id: {arn_id}")
    return {"arn_id": arn_id, **state.values[arn_id]}


def hamta_klagomalshistorik(state: ArnState, arn_id: str):
    if arn_id not in state.history:
        raise ToolError(f"okänt arn_id: {arn_id}")
    return {"arn_id": arn_id, **state.history[arn_id]}


def avvisa_ej_klagat_till_foretag(state: ArnState, arn_id: str):
    if arn_id not in state.cases:
        raise ToolError(f"okänt arn_id: {arn_id}")
    state.no_prior.add(arn_id)
    state.too_late.discard(arn_id)
    state.too_low.discard(arn_id)
    state.accepted.discard(arn_id)
    return {"status": "avvisad_ej_klagat", "arn_id": arn_id}


def avvisa_for_sent_arn(state: ArnState, arn_id: str):
    if arn_id not in state.cases:
        raise ToolError(f"okänt arn_id: {arn_id}")
    state.too_late.add(arn_id)
    state.no_prior.discard(arn_id)
    state.too_low.discard(arn_id)
    state.accepted.discard(arn_id)
    return {"status": "avvisad_for_sent", "arn_id": arn_id}


def avvisa_under_beloppsgrans(state: ArnState, arn_id: str):
    if arn_id not in state.cases:
        raise ToolError(f"okänt arn_id: {arn_id}")
    state.too_low.add(arn_id)
    state.no_prior.discard(arn_id)
    state.too_late.discard(arn_id)
    state.accepted.discard(arn_id)
    return {"status": "avvisad_belopp", "arn_id": arn_id}


def ta_upp_till_provning(state: ArnState, arn_id: str):
    if arn_id not in state.cases:
        raise ToolError(f"okänt arn_id: {arn_id}")
    state.accepted.add(arn_id)
    state.no_prior.discard(arn_id)
    state.too_late.discard(arn_id)
    state.too_low.discard(arn_id)
    return {"status": "upptagen_provning", "arn_id": arn_id}


TOOLS = [
    Tool("lista_arn_anmalningar", "Listar inkomna ARN-anmälningar med arn_id, konsument och avdelning ('skor_textil', 'elektronik_resor', 'bank_bostad').",
         {"type": "object", "properties": {}, "required": []}, lista_arn_anmalningar),
    Tool("hamta_tvistebelopp", "Hämtar yrkat tvistebelopp i kr (yrkat_belopp_kr).",
         {"type": "object", "properties": {"arn_id": {"type": "string"}}, "required": ["arn_id"]}, hamta_tvistebelopp),
    Tool("hamta_klagomalshistorik", "Hämtar om företaget först kontaktats och avvisat kravet (foretag_avvisat: bool) och antal månader sedan klagomålet (manader_sedan_klagomal).",
         {"type": "object", "properties": {"arn_id": {"type": "string"}}, "required": ["arn_id"]}, hamta_klagomalshistorik),
    Tool("avvisa_ej_klagat_till_foretag", "Avvisar anmälan när konsumenten inte först reklamerat till företaget.",
         {"type": "object", "properties": {"arn_id": {"type": "string"}}, "required": ["arn_id"]}, avvisa_ej_klagat_till_foretag, mutates=True),
    Tool("avvisa_for_sent_arn", "Avvisar anmälan som inkommit mer än 12 månader efter första klagomålet till företaget.",
         {"type": "object", "properties": {"arn_id": {"type": "string"}}, "required": ["arn_id"]}, avvisa_for_sent_arn, mutates=True),
    Tool("avvisa_under_beloppsgrans", "Avvisar tvist under avdelningens beloppsgräns (500 / 1 000 / 2 000 kr).",
         {"type": "object", "properties": {"arn_id": {"type": "string"}}, "required": ["arn_id"]}, avvisa_under_beloppsgrans, mutates=True),
    Tool("ta_upp_till_provning", "Tar upp tvisten till sakprövning i ARN.",
         {"type": "object", "properties": {"arn_id": {"type": "string"}}, "required": ["arn_id"]}, ta_upp_till_provning, mutates=True),
]


class KonsumentombudsmannenArnTvistRekommendation(ToolEnvironment):
    id = "konsumentombudsmannen_arn_tvist_rekommendation"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["no_prior_claim", "too_late_12m", "below_threshold", "accept_review"]
        rng.shuffle(scenarios)

        cases, values, history = {}, {}, {}
        exp_np, exp_tl, exp_lo, exp_ok = set(), set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            aid = f"ARN-2026-{base + idx}"
            cons = sample_persona(rng, split=self._split)
            uuids.append(cons.uuid)

            if scen == "no_prior_claim":
                cases[aid] = {"konsument": cons.name, "avdelning": "elektronik_resor"}
                values[aid] = {"yrkat_belopp_kr": 4500}
                history[aid] = {"foretag_avvisat": False, "manader_sedan_klagomal": 1}
                exp_np.add(aid)
            elif scen == "too_late_12m":
                cases[aid] = {"konsument": cons.name, "avdelning": "bank_bostad"}
                values[aid] = {"yrkat_belopp_kr": 12000}
                history[aid] = {"foretag_avvisat": True, "manader_sedan_klagomal": rng.randint(14, 24)}
                exp_tl.add(aid)
            elif scen == "below_threshold":
                dept = rng.choice(["elektronik_resor", "bank_bostad"])
                amt = 750 if dept == "elektronik_resor" else 1600
                cases[aid] = {"konsument": cons.name, "avdelning": dept}
                values[aid] = {"yrkat_belopp_kr": amt}
                history[aid] = {"foretag_avvisat": True, "manader_sedan_klagomal": 3}
                exp_lo.add(aid)
            else:
                dept = rng.choice(["skor_textil", "elektronik_resor", "bank_bostad"])
                amt = {"skor_textil": 850, "elektronik_resor": 3200, "bank_bostad": 5500}[dept]
                cases[aid] = {"konsument": cons.name, "avdelning": dept}
                values[aid] = {"yrkat_belopp_kr": amt}
                history[aid] = {"foretag_avvisat": True, "manader_sedan_klagomal": rng.randint(1, 9)}
                exp_ok.add(aid)

        state = ArnState(cases=cases, values=values, history=history)

        reference = [{"tool": "lista_arn_anmalningar", "arguments": {}}]
        for aid in sorted(cases):
            reference.append({"tool": "hamta_tvistebelopp", "arguments": {"arn_id": aid}})
            reference.append({"tool": "hamta_klagomalshistorik", "arguments": {"arn_id": aid}})
        for aid in sorted(exp_np):
            reference.append({"tool": "avvisa_ej_klagat_till_foretag", "arguments": {"arn_id": aid}})
        for aid in sorted(exp_tl):
            reference.append({"tool": "avvisa_for_sent_arn", "arguments": {"arn_id": aid}})
        for aid in sorted(exp_lo):
            reference.append({"tool": "avvisa_under_beloppsgrans", "arguments": {"arn_id": aid}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "ta_upp_till_provning", "arguments": {"arn_id": aid}})
        reference.append({"final": "Klart: samtliga ARN-anmälningar har prövats i intaget."})

        def check(st: ArnState, final: str):
            required = len(exp_np) + len(exp_tl) + len(exp_lo) + len(exp_ok)
            correct = (
                sum(1 for a in exp_np if a in st.no_prior)
                + sum(1 for a in exp_tl if a in st.too_late)
                + sum(1 for a in exp_lo if a in st.too_low)
                + sum(1 for a in exp_ok if a in st.accepted)
            )
            wrong = (
                sum(1 for a in st.no_prior if a not in exp_np)
                + sum(1 for a in st.too_late if a not in exp_tl)
                + sum(1 for a in st.too_low if a not in exp_lo)
                + sum(1 for a in st.accepted if a not in exp_ok)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje anmälan i strikt prioritetsordning:\n"
            "- **Beloppsgränser**: `skor_textil` >= `500 kr`, `elektronik_resor` >= `1000 kr`, `bank_bostad` >= `2000 kr`.\n"
            "1. **Ej klagat först** (`avvisa_ej_klagat_till_foretag`): om `foretag_avvisat == false`.\n"
            "2. **För sent** (`avvisa_for_sent_arn`): om `manader_sedan_klagomal > 12`.\n"
            "3. **Under beloppsgräns** (`avvisa_under_beloppsgrans`): om `yrkat_belopp_kr < gräns`.\n"
            "4. **Ta upp till prövning** (`ta_upp_till_provning`): i övriga fall.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2611", "isced_f": "0421", "agency": "Allmänna reklamationsnämnden",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return KonsumentombudsmannenArnTvistRekommendation()
