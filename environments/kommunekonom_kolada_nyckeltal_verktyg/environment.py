"""Kommunekonomisk nyckeltalsuppföljning mot Kolada v3 (SSYK 2411, ISCED-F 0411).

Deep 7-tool multi-turn environment grounded in official Kolada API v3 municipal
statistics (`Källa: Kolada`) + `naiss-se/swedish-personas-v3`.
The municipal controller queries real Kolada KPIs (`N15428` behörighet yrkesprogram
and `N00708` arbetslöshet) across 4 Swedish municipalities, compares against
target thresholds, identifies the best-performing benchmark municipality, and
flags municipalities falling short of targets for action plans.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.open_data import load_open_data
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Kommunal styrkortsuppföljning #{batch_no} ({kommun}, {lan}), kommunekonom {ctrl}: granska officiella Kolada-nyckeltal för {n} jämförelsekommuner mot målvärdena.",
    "Benchmarking-uppdrag #{batch_no} ({ctrl}, {kommun}): hämta verklig Kolada-statistik (Källa: Kolada), utse ledarkommun för gymnasiebehörighet och flagga kommuner som missar målnivån.",
    "Delårsrapport nyckeltal ({ctrl}, {kommun}): korsgranska behörighet till yrkesprogram (N15428) och arbetslöshet (N00708) mot uppsatta målvärden.",
]


@dataclass
class KoladaToolState:
    munis: dict                                    # kommun_id -> namn
    kpi_data: dict                                 # (kpi_id, kommun_id) -> float
    targets: dict                                  # min_behorighet, max_arbetsloshet
    top_muni: str | None = None
    flagged: set = field(default_factory=set)      # {kommun_id}
    approved: set = field(default_factory=set)     # {kommun_id}


def lista_kommuner(state: KoladaToolState):
    return [
        {
            "kommun_id": mid,
            "namn": name,
            "flaggad_atgardsplan": mid in state.flagged,
            "godkand_maluppfyllelse": mid in state.approved,
        }
        for mid, name in state.munis.items()
    ]


def hamta_kolada_nyckeltal(state: KoladaToolState, kommun_id: str, kpi_id: str):
    if kommun_id not in state.munis:
        raise ToolError(f"okänd kommun_id: {kommun_id}")
    if (kpi_id, kommun_id) not in state.kpi_data:
        raise ToolError(f"okänd kpi_id {kpi_id} för kommun {kommun_id}")
    return {
        "kommun_id": kommun_id,
        "kommun": state.munis[kommun_id],
        "kpi_id": kpi_id,
        "varde": state.kpi_data[(kpi_id, kommun_id)],
        "kalla": "Källa: Kolada",
    }


def hamta_malvarden(state: KoladaToolState):
    return dict(state.targets)


def registrera_basta_skolkommun(state: KoladaToolState, kommun_id: str):
    if kommun_id not in state.munis:
        raise ToolError(f"okänd kommun_id: {kommun_id}")
    state.top_muni = kommun_id
    return {"status": "registrerad", "basta_skolkommun": kommun_id}


def flagga_atgardsplan(state: KoladaToolState, kommun_id: str, orsak: str):
    if kommun_id not in state.munis:
        raise ToolError(f"okänd kommun_id: {kommun_id}")
    state.flagged.add(kommun_id)
    state.approved.discard(kommun_id)
    return {"status": "flaggad", "kommun_id": kommun_id, "orsak": orsak}


def godkann_maluppfyllelse(state: KoladaToolState, kommun_id: str):
    if kommun_id not in state.munis:
        raise ToolError(f"okänd kommun_id: {kommun_id}")
    state.approved.add(kommun_id)
    state.flagged.discard(kommun_id)
    return {"status": "godkand", "kommun_id": kommun_id}


TOOLS = [
    Tool("lista_kommuner", "Listar de jämförelsekommuner som ingår i styrkortsuppföljningen.",
         {"type": "object", "properties": {}, "required": []}, lista_kommuner),
    Tool("hamta_kolada_nyckeltal", "Hämtar officiellt Kolada-värde (Källa: Kolada) för en kommun och kpi_id ('N15428' = behörighet yrkesprogram %, 'N00708' = arbetslöshet %).",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}, "kpi_id": {"type": "string"}},
          "required": ["kommun_id", "kpi_id"]}, hamta_kolada_nyckeltal),
    Tool("hamta_malvarden", "Hämtar målvärden: minsta godkända gymnasiebehörighet (`min_behorighet_pct`) och högsta godkända arbetslöshet (`max_arbetsloshet_pct`).",
         {"type": "object", "properties": {}, "required": []}, hamta_malvarden),
    Tool("registrera_basta_skolkommun", "Registrerar kommunen med högst värde i N15428 (behörighet till yrkesprogram).",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}}, "required": ["kommun_id"]},
         registrera_basta_skolkommun, mutates=True),
    Tool("flagga_atgardsplan", "Flaggar kommun för åtgärdsplan om N15428 < min_behorighet_pct ELLER N00708 > max_arbetsloshet_pct.",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["kommun_id", "orsak"]}, flagga_atgardsplan, mutates=True),
    Tool("godkann_maluppfyllelse", "Godkänner måluppfyllelse när kommunen klarar BÅDA målvärdena.",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}}, "required": ["kommun_id"]},
         godkann_maluppfyllelse, mutates=True),
]


class KommunekonomKoladaNyckeltalVerktyg(ToolEnvironment):
    id = "kommunekonom_kolada_nyckeltal_verktyg"

    def generate(self, rng):
        data = load_open_data()
        ctrl = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        muni_names = data["municipalities"]
        v_beh = data["kolada_values"]["N15428"]
        v_arb = data["kolada_values"]["N00708"]

        yr = rng.choice(["2022", "2023"])
        eligible = [m for m in muni_names if yr in v_beh.get(m, {}) and yr in v_arb.get(m, {})]
        chosen = rng.sample(eligible, 4)

        munis = {m: muni_names[m] for m in chosen}
        kpi_data = {}
        beh_vals, arb_vals = [], []
        for m in chosen:
            b = v_beh[m][yr]
            a = v_arb[m][yr]
            kpi_data[("N15428", m)] = b
            kpi_data[("N00708", m)] = a
            beh_vals.append(b)
            arb_vals.append(a)

        # Pick realistic target thresholds right in the middle of the 4 municipalities
        min_beh = round(sorted(beh_vals)[1], 1)
        max_arb = round(sorted(arb_vals)[2], 1)
        targets = {"ar": yr, "min_behorighet_pct": min_beh, "max_arbetsloshet_pct": max_arb}

        exp_top = max(chosen, key=lambda m: (kpi_data[("N15428", m)], m))
        exp_flag, exp_ok = set(), set()
        for m in chosen:
            if kpi_data[("N15428", m)] < min_beh or kpi_data[("N00708", m)] > max_arb:
                exp_flag.add(m)
            else:
                exp_ok.add(m)

        state = KoladaToolState(munis=munis, kpi_data=kpi_data, targets=targets)

        reference = [
            {"tool": "lista_kommuner", "arguments": {}},
            {"tool": "hamta_malvarden", "arguments": {}},
        ]
        for m in sorted(chosen):
            reference.append({"tool": "hamta_kolada_nyckeltal", "arguments": {"kommun_id": m, "kpi_id": "N15428"}})
            reference.append({"tool": "hamta_kolada_nyckeltal", "arguments": {"kommun_id": m, "kpi_id": "N00708"}})
        reference.append({"tool": "registrera_basta_skolkommun", "arguments": {"kommun_id": exp_top}})
        for m in sorted(exp_flag):
            reference.append({"tool": "flagga_atgardsplan", "arguments": {"kommun_id": m, "orsak": "under målvärde i Kolada"}})
        for m in sorted(exp_ok):
            reference.append({"tool": "godkann_maluppfyllelse", "arguments": {"kommun_id": m}})
        reference.append({"final": "Klart: styrkortsuppföljningen på officiell Kolada-statistik är slutförd."})

        def check(st: KoladaToolState, final: str):
            required = 1 + len(exp_flag) + len(exp_ok)
            correct = (
                (1 if st.top_muni == exp_top else 0)
                + sum(1 for m in exp_flag if m in st.flagged)
                + sum(1 for m in exp_ok if m in st.approved)
            )
            wrong = (
                (1 if st.top_muni is not None and st.top_muni != exp_top else 0)
                + sum(1 for m in st.flagged if m not in exp_flag)
                + sum(1 for m in st.approved if m not in exp_ok)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(ctrl=ctrl.name, kommun=ctrl.kommun, lan=ctrl.lan, n=len(chosen), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Använd verktygen för att genomföra uppföljningen:\n"
            "1. Hämta kommunlistan, målvärdena samt båda Kolada-nyckeltalen (`N15428` och `N00708`) för varje kommun.\n"
            "2. Anropa `registrera_basta_skolkommun` för den kommun som har högst värde i `N15428`.\n"
            "3. För varje kommun: anropa `flagga_atgardsplan` om `N15428 < min_behorighet_pct` ELLER `N00708 > max_arbetsloshet_pct`; annars anropa `godkann_maluppfyllelse`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=22,
            meta={
                "ssyk_code": "2411",
                "isced_f": "0411",
                "data_source": "Källa: Kolada",
                "persona_uuids": [ctrl.uuid],
                "level": "hard",
            },
        )


def create():
    return KommunekonomKoladaNyckeltalVerktyg()
