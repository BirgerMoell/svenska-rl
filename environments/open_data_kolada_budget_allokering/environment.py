"""Open-Data Analytiker (Kolada v3): flerårsanalys och riktad statsbidragsallokering (SSYK 2422, ISCED-F 0411).

Archetype 7 (Swedish Open-Data Analyst — Real Kolada v3):
Uses our frozen official Kolada API v3 dataset (`svrl.kontoret.open_data`, Källa: Kolada)
for 40 real Swedish municipalities. The analyst queries real 2022–2023 unemployment (`N00708`)
and school eligibility (`N15428`) across 4 municipalities, identifies the exact municipality
with the highest need score (highest unemployment + lowest school eligibility), and allocates
a targeted state grant (`tilldela_statsbidrag`) while marking strong performers as `ej_stodbehov`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.open_data import load_open_data
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Statsbidragsanalys #{batch_no} ({kommun}, {lan}), analytiker {clerk}: använd officiell Kolada-statistik (Källa: Kolada) för att utse vilken av {n} kommuner som ska få riktat statsbidrag och vilka som har god måluppfyllelse.",
    "Kolada-allokering #{batch_no} ({clerk}): hämta verkliga nyckeltal N00708 (arbetslöshet) och N15428 (behörighet yrkesprogram) och fördela statsbidrag enligt behovsindex.",
    "Regional nyckeltalsanalys ({clerk}, {kommun}): räkna ut behovsindex (`arbetsloshet_pct + (100 - behorighet_pct)`) för varje kommun från Kolada v3 och tilldela bidrag till kommunen med högst behov.",
]


@dataclass
class KoladaAllocState:
    munis: dict
    kpis: dict
    grant_muni: str | None = None
    no_need: set = field(default_factory=set)


def lista_kommuner(state: KoladaAllocState):
    return [
        {"kommun_id": mid, "namn": name, "tilldelad_bidrag": state.grant_muni == mid, "ej_stodbehov": mid in state.no_need}
        for mid, name in state.munis.items()
    ]


def hamta_kolada_kommun(state: KoladaAllocState, kommun_id: str):
    if kommun_id not in state.kpis:
        raise ToolError(f"okänt kommun_id: {kommun_id}")
    return {"kommun_id": kommun_id, "namn": state.munis[kommun_id], **state.kpis[kommun_id], "kalla": "Kolada API v3"}


def tilldela_statsbidrag(state: KoladaAllocState, kommun_id: str, behovsindex: float):
    if kommun_id not in state.munis:
        raise ToolError(f"okänt kommun_id: {kommun_id}")
    state.grant_muni = kommun_id
    state.no_need.discard(kommun_id)
    return {"status": "statsbidrag_tilldelat", "kommun_id": kommun_id, "behovsindex": round(float(behovsindex), 2)}


def markera_ej_stodbehov(state: KoladaAllocState, kommun_id: str):
    if kommun_id not in state.munis:
        raise ToolError(f"okänt kommun_id: {kommun_id}")
    state.no_need.add(kommun_id)
    if state.grant_muni == kommun_id:
        state.grant_muni = None
    return {"status": "ej_stodbehov", "kommun_id": kommun_id}


TOOLS = [
    Tool("lista_kommuner", "Listar de 4 kommunerna i årets analysurval.",
         {"type": "object", "properties": {}, "required": []}, lista_kommuner),
    Tool("hamta_kolada_kommun", "Hämtar verkliga Kolada-nyckeltal: arbetsloshet_pct (N00708) och behorighet_pct (N15428).",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}}, "required": ["kommun_id"]}, hamta_kolada_kommun),
    Tool("tilldela_statsbidrag", "Tilldelar riktat statsbidrag till kommunen med HÖGST behovsindex (`arbetsloshet_pct + (100 - behorighet_pct)`).",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}, "behovsindex": {"type": "number"}},
          "required": ["kommun_id", "behovsindex"]}, tilldela_statsbidrag, mutates=True),
    Tool("markera_ej_stodbehov", "Markerar övriga 3 kommuner som ej prioriterade för detta statsbidrag.",
         {"type": "object", "properties": {"kommun_id": {"type": "string"}}, "required": ["kommun_id"]}, markera_ej_stodbehov, mutates=True),
]


class OpenDataKoladaBudgetAllokering(ToolEnvironment):
    id = "open_data_kolada_budget_allokering"

    def generate(self, rng):
        data = load_open_data()
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        muni_names = data["municipalities"]
        v_beh = data["kolada_values"]["N15428"]
        v_arb = data["kolada_values"]["N00708"]

        yr = rng.choice(["2022", "2023"])
        eligible = [m for m in muni_names if yr in v_beh.get(m, {}) and yr in v_arb.get(m, {})]
        chosen = rng.sample(eligible, 4)

        munis = {m: muni_names[m] for m in chosen}
        kpis = {}
        scores = {}
        for m in chosen:
            a = round(float(v_arb[m][yr]), 2)
            b = round(float(v_beh[m][yr]), 2)
            kpis[m] = {"ar": yr, "arbetsloshet_pct": a, "behorighet_pct": b}
            scores[m] = round(a + (100.0 - b), 2)

        top_need = max(chosen, key=lambda m: (scores[m], m))
        others = set(chosen) - {top_need}
        state = KoladaAllocState(munis=munis, kpis=kpis)

        reference = [{"tool": "lista_kommuner", "arguments": {}}]
        for m in sorted(chosen):
            reference.append({"tool": "hamta_kolada_kommun", "arguments": {"kommun_id": m}})
        reference.append({"tool": "tilldela_statsbidrag", "arguments": {"kommun_id": top_need, "behovsindex": scores[top_need]}})
        for m in sorted(others):
            reference.append({"tool": "markera_ej_stodbehov", "arguments": {"kommun_id": m}})
        reference.append({"final": f"Klart: statsbidrag tilldelat {munis[top_need]} utifrån Kolada-behovsindex."})

        def check(st: KoladaAllocState, final: str):
            correct = (1 if st.grant_muni == top_need else 0) + sum(1 for m in others if m in st.no_need)
            wrong = (1 if st.grant_muni and st.grant_muni != top_need else 0) + sum(1 for m in st.no_need if m not in others)
            score = max(0.0, (correct - wrong) / 4)
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "top_need": top_need}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=4, batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Hämta Kolada-data för alla 4 kommuner med `hamta_kolada_kommun`:\n"
            "1. Beräkna `behovsindex = arbetsloshet_pct + (100 - behorighet_pct)` för varje kommun.\n"
            "2. Anropa `tilldela_statsbidrag` för kommunen med **högst** behovsindex.\n"
            "3. Anropa `markera_ej_stodbehov` för de övriga 3 kommunerna.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=16,
            meta={"ssyk_code": "2422", "isced_f": "0411", "agency": "Open-Data Analys (Kolada)",
                  "archetype": "open_data_analyst", "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return OpenDataKoladaBudgetAllokering()
