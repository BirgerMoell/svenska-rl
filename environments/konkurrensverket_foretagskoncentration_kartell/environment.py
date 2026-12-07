"""Konkurrensverket (KKV): företagskoncentration (4 kap. KL), omsättningströsklar och Fas 2 (SSYK 2615, ISCED-F 0421).

Authentic Swedish Competition Authority (Konkurrensverket) merger control workflow:
- Lists merger notifications (`lista_koncentrationer`)
- Fetches Swedish turnover for acquiring & target firms (`hamta_omsattning_se`: > 1 000 MSEK combined AND > 200 MSEK each)
- Fetches market share analysis (`hamta_marknadsanalys`: combined share > 40% or HHI delta > 250 -> Fas 2)
- Actions: `ej_anmalningspliktig`, `lamna_utan_atgard_fas1`, `inled_sarskild_undersokning_fas2`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Koncentrationsbunt #{batch_no}, Konkurrensverket ({kommun}, {lan}), handläggare {clerk}: pröva {n} anmälda företagsförvärv enligt 4 kap. konkurrenslagen (KL).",
    "Förvärvsprövning #{batch_no} (Konkurrensverket, {clerk}): kontrollera omsättningströsklarna (1 000 MSEK / 200 MSEK) och marknadsandelar inför Fas 1/Fas 2-beslut.",
    "Handläggningslista KKV ({clerk}, {kommun}): bedöm anmälningsplikt, lämna utan åtgärd i Fas 1 eller inled särskild undersökning (Fas 2).",
]


@dataclass
class KkvState:
    deals: dict
    turnovers: dict
    markets: dict
    not_notifiable: set = field(default_factory=set)
    cleared_p1: set = field(default_factory=set)
    phase2: set = field(default_factory=set)


def lista_koncentrationer(state: KkvState):
    return [
        {
            "dnr": dnr,
            **d,
            "ej_anmalningspliktig": dnr in state.not_notifiable,
            "godkand_fas1": dnr in state.cleared_p1,
            "sarskild_undersokning_fas2": dnr in state.phase2,
        }
        for dnr, d in state.deals.items()
    ]


def hamta_omsattning_se(state: KkvState, dnr: str):
    if dnr not in state.turnovers:
        raise ToolError(f"okänt dnr: {dnr}")
    return {"dnr": dnr, **state.turnovers[dnr]}


def hamta_marknadsanalys(state: KkvState, dnr: str):
    if dnr not in state.markets:
        raise ToolError(f"okänt dnr: {dnr}")
    return {"dnr": dnr, **state.markets[dnr]}


def ej_anmalningspliktig(state: KkvState, dnr: str):
    if dnr not in state.deals:
        raise ToolError(f"okänt dnr: {dnr}")
    state.not_notifiable.add(dnr)
    state.cleared_p1.discard(dnr)
    state.phase2.discard(dnr)
    return {"status": "ej_anmalningspliktig", "dnr": dnr}


def lamna_utan_atgard_fas1(state: KkvState, dnr: str):
    if dnr not in state.deals:
        raise ToolError(f"okänt dnr: {dnr}")
    state.cleared_p1.add(dnr)
    state.not_notifiable.discard(dnr)
    state.phase2.discard(dnr)
    return {"status": "godkand_fas1", "dnr": dnr}


def inled_sarskild_undersokning_fas2(state: KkvState, dnr: str, orsak: str):
    if dnr not in state.deals:
        raise ToolError(f"okänt dnr: {dnr}")
    state.phase2.add(dnr)
    state.not_notifiable.discard(dnr)
    state.cleared_p1.discard(dnr)
    return {"status": "sarskild_undersokning_fas2", "dnr": dnr, "orsak": orsak}


TOOLS = [
    Tool("lista_koncentrationer", "Listar anmälda företagskoncentrationer med dnr, köpare, målbolag och bransch.",
         {"type": "object", "properties": {}, "required": []}, lista_koncentrationer),
    Tool("hamta_omsattning_se", "Hämtar parternas årsomsättning i Sverige: kopare_msek och malbolag_msek.",
         {"type": "object", "properties": {"dnr": {"type": "string"}}, "required": ["dnr"]}, hamta_omsattning_se),
    Tool("hamta_marknadsanalys", "Hämtar sammanlagd marknadsandel (sammanlagd_andel_pct) och HHI-ökning (hhi_delta).",
         {"type": "object", "properties": {"dnr": {"type": "string"}}, "required": ["dnr"]}, hamta_marknadsanalys),
    Tool("ej_anmalningspliktig", "Avvisar anmälan som ej anmälningspliktig när omsättningströsklarna i 4 kap. 6 § KL inte uppnås.",
         {"type": "object", "properties": {"dnr": {"type": "string"}}, "required": ["dnr"]}, ej_anmalningspliktig, mutates=True),
    Tool("lamna_utan_atgard_fas1", "Lämnar koncentrationen utan åtgärd i Fas 1 när inga konkurrensproblem föreligger.",
         {"type": "object", "properties": {"dnr": {"type": "string"}}, "required": ["dnr"]}, lamna_utan_atgard_fas1, mutates=True),
    Tool("inled_sarskild_undersokning_fas2", "Inleder särskild undersökning (Fas 2) vid hög marknadsandel (> 40 %) eller stor HHI-ökning (> 250).",
         {"type": "object", "properties": {"dnr": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["dnr", "orsak"]}, inled_sarskild_undersokning_fas2, mutates=True),
]


class KonkurrensverketForetagskoncentrationKartell(ToolEnvironment):
    id = "konkurrensverket_foretagskoncentration_kartell"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        sectors = ["Dagligvaruhandel", "Byggmaterial", "Logistik & frakt", "Fjärrvärme & energi"]
        rng.shuffle(sectors)

        scenarios = ["below_200_each", "below_1000_sum", "clear_phase1", "escalate_phase2"]
        rng.shuffle(scenarios)

        deals, turnovers, markets = {}, {}, {}
        exp_no, exp_p1, exp_p2 = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            dnr = f"KKV-{base + idx}/2026"
            deals[dnr] = {"kopare": f"NordGruppen {idx} AB", "malbolag": f"SveaBolag {idx} AB", "bransch": sectors[idx - 1]}

            if scen == "below_200_each":
                # Combined > 1000, but target <= 200 -> NOT notifiable!
                turnovers[dnr] = {"kopare_msek": rng.randrange(1200, 2500, 100), "malbolag_msek": rng.randrange(100, 190, 10)}
                markets[dnr] = {"sammanlagd_andel_pct": 48, "hhi_delta": 320}
                exp_no.add(dnr)
            elif scen == "below_1000_sum":
                # Both > 200, but combined <= 1000 -> NOT notifiable!
                turnovers[dnr] = {"kopare_msek": rng.randrange(450, 550, 50), "malbolag_msek": rng.randrange(250, 350, 50)}
                markets[dnr] = {"sammanlagd_andel_pct": 22, "hhi_delta": 100}
                exp_no.add(dnr)
            elif scen == "clear_phase1":
                turnovers[dnr] = {"kopare_msek": rng.randrange(900, 1800, 100), "malbolag_msek": rng.randrange(250, 500, 50)}
                markets[dnr] = {"sammanlagd_andel_pct": rng.randint(15, 34), "hhi_delta": rng.randint(60, 180)}
                exp_p1.add(dnr)
            else:
                turnovers[dnr] = {"kopare_msek": rng.randrange(1100, 2400, 100), "malbolag_msek": rng.randrange(300, 650, 50)}
                markets[dnr] = {"sammanlagd_andel_pct": rng.randint(43, 62), "hhi_delta": rng.randint(280, 520)}
                exp_p2.add(dnr)

        state = KkvState(deals=deals, turnovers=turnovers, markets=markets)

        reference = [{"tool": "lista_koncentrationer", "arguments": {}}]
        for dnr in sorted(deals):
            reference.append({"tool": "hamta_omsattning_se", "arguments": {"dnr": dnr}})
            reference.append({"tool": "hamta_marknadsanalys", "arguments": {"dnr": dnr}})
        for dnr in sorted(exp_no):
            reference.append({"tool": "ej_anmalningspliktig", "arguments": {"dnr": dnr}})
        for dnr in sorted(exp_p1):
            reference.append({"tool": "lamna_utan_atgard_fas1", "arguments": {"dnr": dnr}})
        for dnr in sorted(exp_p2):
            reference.append({"tool": "inled_sarskild_undersokning_fas2", "arguments": {"dnr": dnr, "orsak": "hög marknadsandel eller HHI-ökning"}})
        reference.append({"final": "Klart: samtliga koncentrationsanmälningar har prövats enligt 4 kap. KL."})

        def check(st: KkvState, final: str):
            required = len(exp_no) + len(exp_p1) + len(exp_p2)
            correct = (
                sum(1 for d in exp_no if d in st.not_notifiable)
                + sum(1 for d in exp_p1 if d in st.cleared_p1)
                + sum(1 for d in exp_p2 if d in st.phase2)
            )
            wrong = (
                sum(1 for d in st.not_notifiable if d not in exp_no)
                + sum(1 for d in st.cleared_p1 if d not in exp_p1)
                + sum(1 for d in st.phase2 if d not in exp_p2)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(deals), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje koncentrationsanmälan i prioritetsordning:\n"
            "1. **Anmälningsplikt (4 kap. 6 § KL)**: kräver BÅDE `kopare_msek + malbolag_msek > 1000` OCH `kopare_msek > 200` OCH `malbolag_msek > 200`. Om inte -> `ej_anmalningspliktig`.\n"
            "2. **Särskild undersökning (Fas 2)** (`inled_sarskild_undersokning_fas2`): om anmälningspliktig OCH (`sammanlagd_andel_pct > 40` ELLER `hhi_delta > 250`).\n"
            "3. **Lämna utan åtgärd (Fas 1)** (`lamna_utan_atgard_fas1`): för övriga anmälningspliktiga förvärv.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2615", "isced_f": "0421", "agency": "Konkurrensverket",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return KonkurrensverketForetagskoncentrationKartell()
