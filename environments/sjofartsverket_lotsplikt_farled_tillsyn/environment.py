"""Sjöfartsverket: lotsplikt, lotsdispens (PEC) och farligt gods i svensk farled (SSYK 3152, ISCED-F 1041).

Authentic Swedish Maritime Administration (Sjöfartsverket) VTS / pilotage workflow:
- Lists incoming vessel passages (`lista_fartygsanlop`)
- Fetches vessel dimensions & cargo (`hamta_fartygsdata`: length >= 70m OR farligt_gods -> lotsplikt!)
- Checks Pilot Exemption Certificate (`hamta_lotsdispens`: valid PEC for this specific fairway?)
- Actions: `bevilja_passage_utan_lots`, `beordra_lots`, `stoppa_avgang_is_eller_brist`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "VTS-passagelista #{batch_no}, Sjöfartsverket ({kommun}, {lan}), lotsbeställare {clerk}: pröva lotsplikt och säkerhet för {n} fartygsanlöp.",
    "Lotspliktsgranskning #{batch_no} (Sjöfartsverket, {clerk}): kontrollera fartygslängd (>= 70 m), farligt gods, giltig PEC-dispens och isklass/säkerhetsbrist.",
    "Farledskö Sjöfartsverket ({clerk}, {kommun}): bevilja fri passage, beordra lots eller stoppa avgång vid bristande isklass/navigationsfel.",
]


@dataclass
class SjofartState:
    vessels: dict
    specs: dict
    pec: dict
    free_pass: set = field(default_factory=set)
    pilot_ordered: set = field(default_factory=set)
    stopped: set = field(default_factory=set)


def lista_fartygsanlop(state: SjofartState):
    return [
        {
            "anlop_id": aid,
            **v,
            "fri_passage": aid in state.free_pass,
            "lots_beordrad": aid in state.pilot_ordered,
            "stoppad": aid in state.stopped,
        }
        for aid, v in state.vessels.items()
    ]


def hamta_fartygsdata(state: SjofartState, anlop_id: str):
    if anlop_id not in state.specs:
        raise ToolError(f"okänt anlop_id: {anlop_id}")
    return {"anlop_id": anlop_id, **state.specs[anlop_id]}


def hamta_lotsdispens(state: SjofartState, anlop_id: str):
    if anlop_id not in state.pec:
        raise ToolError(f"okänt anlop_id: {anlop_id}")
    return {"anlop_id": anlop_id, **state.pec[anlop_id]}


def bevilja_passage_utan_lots(state: SjofartState, anlop_id: str):
    if anlop_id not in state.vessels:
        raise ToolError(f"okänt anlop_id: {anlop_id}")
    state.free_pass.add(anlop_id)
    state.pilot_ordered.discard(anlop_id)
    state.stopped.discard(anlop_id)
    return {"status": "fri_passage", "anlop_id": anlop_id}


def beordra_lots(state: SjofartState, anlop_id: str, orsak: str):
    if anlop_id not in state.vessels:
        raise ToolError(f"okänt anlop_id: {anlop_id}")
    state.pilot_ordered.add(anlop_id)
    state.free_pass.discard(anlop_id)
    state.stopped.discard(anlop_id)
    return {"status": "lots_beordrad", "anlop_id": anlop_id, "orsak": orsak}


def stoppa_avgang_brist(state: SjofartState, anlop_id: str, orsak: str):
    if anlop_id not in state.vessels:
        raise ToolError(f"okänt anlop_id: {anlop_id}")
    state.stopped.add(anlop_id)
    state.free_pass.discard(anlop_id)
    state.pilot_ordered.discard(anlop_id)
    return {"status": "stoppad", "anlop_id": anlop_id, "orsak": orsak}


TOOLS = [
    Tool("lista_fartygsanlop", "Listar anmälda fartygsanlöp med anlop_id, fartygsnamn och farled.",
         {"type": "object", "properties": {}, "required": []}, lista_fartygsanlop),
    Tool("hamta_fartygsdata", "Hämtar längd (langd_m), farligt_gods (bool) och om allvarlig säkerhets-/isklassbrist råder (sakerhetsbrist: bool).",
         {"type": "object", "properties": {"anlop_id": {"type": "string"}}, "required": ["anlop_id"]}, hamta_fartygsdata),
    Tool("hamta_lotsdispens", "Kontrollerar om befälhavaren har giltig lotsdispens (PEC) för aktuell farled (giltig_pec_farled: bool).",
         {"type": "object", "properties": {"anlop_id": {"type": "string"}}, "required": ["anlop_id"]}, hamta_lotsdispens),
    Tool("bevilja_passage_utan_lots", "Beviljar passage utan lots när ingen lotsplikt gäller eller giltig PEC för farleden finns (ej vid farligt gods klass 1/kemtanker).",
         {"type": "object", "properties": {"anlop_id": {"type": "string"}}, "required": ["anlop_id"]}, bevilja_passage_utan_lots, mutates=True),
    Tool("beordra_lots", "Beordrar obligatorisk lots ombord vid lotsplikt utan giltig PEC-dispens.",
         {"type": "object", "properties": {"anlop_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["anlop_id", "orsak"]}, beordra_lots, mutates=True),
    Tool("stoppa_avgang_brist", "Stoppar passage omedelbart vid allvarlig säkerhets- eller isklassbrist.",
         {"type": "object", "properties": {"anlop_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["anlop_id", "orsak"]}, stoppa_avgang_brist, mutates=True),
]


class SjofartsverketLotspliktFarledTillsyn(ToolEnvironment):
    id = "sjofartsverket_lotsplikt_farled_tillsyn"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        fairways = ["Landsort–Södertälje", "Göteborgs inlopp", "Malmö–Flintrännan", "Luleå isfarled"]
        rng.shuffle(fairways)

        scenarios = ["small_free", "large_with_pec", "hazmat_or_no_pec_pilot", "safety_stop"]
        rng.shuffle(scenarios)

        vessels, specs, pec = {}, {}, {}
        exp_free, exp_pil, exp_stop = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"VTS-{base + idx}"
            vessels[aid] = {"fartyg": f"M/S Nordstjärnan {idx}", "farled": fairways[idx - 1]}

            if scen == "small_free":
                specs[aid] = {"langd_m": rng.randint(42, 65), "farligt_gods": False, "sakerhetsbrist": False}
                pec[aid] = {"giltig_pec_farled": False}
                exp_free.add(aid)
            elif scen == "large_with_pec":
                specs[aid] = {"langd_m": rng.randint(85, 130), "farligt_gods": False, "sakerhetsbrist": False}
                pec[aid] = {"giltig_pec_farled": True}
                exp_free.add(aid)
            elif scen == "hazmat_or_no_pec_pilot":
                if rng.random() < 0.5:
                    specs[aid] = {"langd_m": rng.randint(60, 110), "farligt_gods": True, "sakerhetsbrist": False}
                    pec[aid] = {"giltig_pec_farled": False}
                else:
                    specs[aid] = {"langd_m": rng.randint(95, 160), "farligt_gods": False, "sakerhetsbrist": False}
                    pec[aid] = {"giltig_pec_farled": False}
                exp_pil.add(aid)
            else:
                specs[aid] = {"langd_m": rng.randint(80, 140), "farligt_gods": False, "sakerhetsbrist": True}
                pec[aid] = {"giltig_pec_farled": True}
                exp_stop.add(aid)

        state = SjofartState(vessels=vessels, specs=specs, pec=pec)

        reference = [{"tool": "lista_fartygsanlop", "arguments": {}}]
        for aid in sorted(vessels):
            reference.append({"tool": "hamta_fartygsdata", "arguments": {"anlop_id": aid}})
            reference.append({"tool": "hamta_lotsdispens", "arguments": {"anlop_id": aid}})
        for aid in sorted(exp_stop):
            reference.append({"tool": "stoppa_avgang_brist", "arguments": {"anlop_id": aid, "orsak": "allvarlig säkerhets- eller isklassbrist"}})
        for aid in sorted(exp_pil):
            reference.append({"tool": "beordra_lots", "arguments": {"anlop_id": aid, "orsak": "lotsplikt utan giltig PEC-dispens"}})
        for aid in sorted(exp_free):
            reference.append({"tool": "bevilja_passage_utan_lots", "arguments": {"anlop_id": aid}})
        reference.append({"final": "Klart: samtliga fartygsanlöp har handlagts av Sjöfartsverket VTS."})

        def check(st: SjofartState, final: str):
            required = len(exp_free) + len(exp_pil) + len(exp_stop)
            correct = (
                sum(1 for a in exp_free if a in st.free_pass)
                + sum(1 for a in exp_pil if a in st.pilot_ordered)
                + sum(1 for a in exp_stop if a in st.stopped)
            )
            wrong = (
                sum(1 for a in st.free_pass if a not in exp_free)
                + sum(1 for a in st.pilot_ordered if a not in exp_pil)
                + sum(1 for a in st.stopped if a not in exp_stop)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(vessels), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje fartygsanlöp i strikt prioritetsordning:\n"
            "1. **Stoppa passage** (`stoppa_avgang_brist`): om `sakerhetsbrist == true`.\n"
            "2. **Lotsplikt**: gäller om `langd_m >= 70` ELLER `farligt_gods == true`.\n"
            "   - Om lotsplikt gäller och `giltig_pec_farled == false` -> `beordra_lots`.\n"
            "   - Annars (ingen lotsplikt, eller giltig PEC-dispens) -> `bevilja_passage_utan_lots`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3152", "isced_f": "1041", "agency": "Sjöfartsverket",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return SjofartsverketLotspliktFarledTillsyn()
