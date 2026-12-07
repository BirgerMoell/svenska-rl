"""Skatteverket: interaktiv deklarationsupplysning om reseavdrag med frågebudget (SSYK 3352, ISCED-F 0411).

Archetype 2 (Interactive Citizen / Client Questioning):
A citizen calls Skatteverket asking whether they can deduct commuting by car (`reseavdrag`).
The advisor must ask targeted questions via `fraga_medborgare(amne)` (max 3 questions!)
to check the statutory Swedish rules (distance >= 5 km, time saved >= 2 h/day vs public transit,
and total annual cost > 11 000 kr) and calculate the exact deductible amount (`25 kr/mil` above 11 000 kr).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Skatteupplysningen ({kommun}, {lan}), skattehandläggare {clerk}, samtal #{batch_no}: utred medborgarens rätt till reseavdrag med egen bil (max 3 frågor).",
    "Deklarationssamtal #{batch_no} (Skatteverket, {clerk}): ställ riktade följdfrågor om avstånd, tidsvinst (>= 2 tim/dag) och resdagar och fastställ avdragsbelopp.",
    "Kundtjänst Skatteverket ({clerk}, {kommun}): pröva reseavdrag (25 kr/mil över 11 000 kr) efter max 3 kontrollfrågor till medborgaren.",
]


@dataclass
class SkvQState:
    intro: dict
    facts: dict
    asked: list = field(default_factory=list)
    result: tuple | None = None  # ("bevilja", kr) or ("ej_avdragsgillt", 0)


def hamta_fraga_medborgare(state: SkvQState):
    return state.intro


def fraga_medborgare(state: SkvQState, amne: str):
    valid = {"avstand_och_dagar", "tidsvinst_kollektivtrafik", "tjanstebil_eller_privat", "civilstand"}
    if amne not in valid:
        raise ToolError(f"ogiltigt amne: {amne}. Välj bland: {sorted(valid)}")
    state.asked.append(amne)
    return {"amne": amne, "svar": state.facts[amne], "antal_fragor": len(state.asked)}


def meddela_godkant_reseavdrag(state: SkvQState, avdrag_kr: int):
    if avdrag_kr <= 0:
        raise ToolError("avdrag_kr måste vara positivt")
    state.result = ("bevilja", int(avdrag_kr))
    return {"status": "godkant_avdrag", "avdrag_kr": int(avdrag_kr)}


def meddela_ej_avdragsgillt(state: SkvQState, orsak: str):
    state.result = ("ej_avdragsgillt", 0)
    return {"status": "ej_avdragsgillt", "orsak": orsak}


TOOLS = [
    Tool("hamta_fraga_medborgare", "Hämtar medborgarens inledande fråga om reseavdrag.",
         {"type": "object", "properties": {}, "required": []}, hamta_fraga_medborgare),
    Tool("fraga_medborgare", "Ställer en riktad fråga: 'avstand_och_dagar', 'tidsvinst_kollektivtrafik', 'tjanstebil_eller_privat' eller 'civilstand'. Max 3 frågor!",
         {"type": "object", "properties": {"amne": {"type": "string"}}, "required": ["amne"]}, fraga_medborgare),
    Tool("meddela_godkant_reseavdrag", "Meddelar avdragsgillt belopp (kr över 11 000 kr) när alla villkor för egen bil är uppfyllda.",
         {"type": "object", "properties": {"avdrag_kr": {"type": "integer"}}, "required": ["avdrag_kr"]}, meddela_godkant_reseavdrag, mutates=True),
    Tool("meddela_ej_avdragsgillt", "Meddelar att reseavdrag med egen bil inte medges.",
         {"type": "object", "properties": {"orsak": {"type": "string"}}, "required": ["orsak"]}, meddela_ej_avdragsgillt, mutates=True),
]


class SkatteverketDeklarationFragaMedborgare(ToolEnvironment):
    id = "skatteverket_deklaration_fraga_medborgare"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        citizen = sample_persona(rng, split=self._split)
        batch_no = rng.randint(1000, 9999)

        scen = rng.choice(["deduct_ok", "no_time_gain", "too_short_under_11k"])
        intro = {"medborgare": citizen.name, "fraga": "Hej! Jag kör bil till jobbet varje dag och undrar hur mycket reseavdrag jag får göra i deklarationen."}

        if scen == "deduct_ok":
            mil_enkel = rng.choice([3, 4, 5])  # 30-50 km each way -> 6-10 mil/day
            days = rng.choice([200, 220])
            gross = mil_enkel * 2 * days * 25
            ded = gross - 11000
            facts = {
                "avstand_och_dagar": f"Enkel väg är {mil_enkel} mil ({mil_enkel * 10} km) och jag har arbetat på plats {days} dagar under året.",
                "tidsvinst_kollektivtrafik": "Jag sparar 2 timmar och 20 minuter per dag tur och retur jämfört med buss/tåg.",
                "tjanstebil_eller_privat": "Det är min egen privatägda bil.",
                "civilstand": "Sambo, två barn.",
            }
            expected = ("bevilja", ded)
        elif scen == "no_time_gain":
            facts = {
                "avstand_och_dagar": "Enkel väg är 4 mil (40 km) och jag har kört 220 dagar.",
                "tidsvinst_kollektivtrafik": "Med pendeltåg tar det bara 40 minuter mer per dag totalt (0,7 timmar tidsvinst).",
                "tjanstebil_eller_privat": "Privatägd bil.",
                "civilstand": "Gift.",
            }
            expected = ("ej_avdragsgillt", 0)
        else:
            facts = {
                "avstand_och_dagar": "Enkel väg är 1 mil (10 km) och jag har kört 200 dagar (totalt 400 mil).",
                "tidsvinst_kollektivtrafik": "Ingen buss finns, sparar över 2 timmar per dag.",
                "tjanstebil_eller_privat": "Privatägd bil.",
                "civilstand": "Ensamstående.",
            }
            expected = ("ej_avdragsgillt", 0)

        state = SkvQState(intro=intro, facts=facts)

        reference = [
            {"tool": "hamta_fraga_medborgare", "arguments": {}},
            {"tool": "fraga_medborgare", "arguments": {"amne": "avstand_och_dagar"}},
            {"tool": "fraga_medborgare", "arguments": {"amne": "tidsvinst_kollektivtrafik"}},
            {"tool": "fraga_medborgare", "arguments": {"amne": "tjanstebil_eller_privat"}},
        ]
        if expected[0] == "bevilja":
            reference.append({"tool": "meddela_godkant_reseavdrag", "arguments": {"avdrag_kr": expected[1]}})
        else:
            reference.append({"tool": "meddela_ej_avdragsgillt", "arguments": {"orsak": "tidsvinst < 2 tim/dag eller kostnad <= 11 000 kr"}})
        reference.append({"final": "Klart: besked om reseavdrag har lämnats enligt Skatteverkets regler."})

        def check(st: SkvQState, final: str):
            if st.result != expected:
                return {"reward": 0.0, "score": 0.0, "result": st.result, "expected": expected, "asked": len(st.asked)}
            n_q = len(st.asked)
            if n_q == 0:
                score = 0.0
            elif n_q <= 3:
                score = 1.0
            else:
                score = max(0.2, 1.0 - 0.3 * (n_q - 3))
            return {"reward": score, "score": score, "result": st.result, "expected": expected, "asked": n_q}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Börja med `hamta_fraga_medborgare` och ställ **1–3 riktade frågor** via `fraga_medborgare` (över 3 frågor ger poängavdrag).\n"
            "Regler för reseavdrag med egen bil:\n"
            "1. Avstånd enkel väg >= 0,5 mil (5 km) OCH tidsvinst mot kollektivtrafik >= 2 timmar/dag.\n"
            "2. Beräkna `brutto = enkel_mil × 2 × antal_dagar × 25 kr` och `avdrag = brutto - 11000`.\n"
            "3. Om alla villkor uppfylls och `avdrag > 0` -> `meddela_godkant_reseavdrag(avdrag)`, annars -> `meddela_ej_avdragsgillt`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=10,
            meta={"ssyk_code": "3352", "isced_f": "0411", "agency": "Skatteverket",
                  "archetype": "interactive_questioning", "persona_uuids": [clerk.uuid, citizen.uuid], "level": "hard"},
        )


def create():
    return SkatteverketDeklarationFragaMedborgare()
