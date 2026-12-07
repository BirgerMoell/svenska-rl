"""DIGG (Myndigheten för digital förvaltning): DOS-lagen, WCAG 2.1 AA-tillsyn och vite (SSYK 2512, ISCED-F 0612).

Authentic Swedish Agency for Digital Government (DIGG) web-accessibility supervision workflow (DOS-lagen 2018:1937):
- Lists public-sector websites/apps under supervision (`lista_dos_tillsyn`)
- Fetches WCAG 2.1 AA audit (`hamta_wcag_granskning`: kritiska_wcag_brister, tillganglighetsredogorelse_ok)
- Fetches prior DIGG notices & disproportionate-burden claim (`hamta_dos_historik`: tidigare_papekande_ej_atgardat, godkant_undantag)
- Actions: `avsluta_godkand`, `forelaggande_ratta_wcag`, `forelaggande_med_vite_digg`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "DOS-tillsynsbunt #{batch_no}, DIGG ({kommun}, {lan}), tillsynshandläggare {clerk}: granska {n} offentliga webbplatser/appar enligt DOS-lagen (2018:1937).",
    "WCAG-granskning #{batch_no} (DIGG, {clerk}): kontrollera WCAG 2.1 AA-brister, tillgänglighetsredogörelse och tidigare påpekanden inför vitesprövning.",
    "Tillsynslista DIGG ({clerk}, {kommun}): avsluta godkända tjänster, utfärda föreläggande eller vitesföreläggande vid utebliven rättelse.",
]


@dataclass
class DiggState:
    sites: dict
    wcag: dict
    hist: dict
    closed_ok: set = field(default_factory=set)
    order: set = field(default_factory=set)
    vite: set = field(default_factory=set)


def lista_dos_tillsyn(state: DiggState):
    return [
        {
            "dos_id": did,
            **s,
            "avslutad_godkand": did in state.closed_ok,
            "forelaggande_wcag": did in state.order,
            "forelaggande_vite": did in state.vite,
        }
        for did, s in state.sites.items()
    ]


def hamta_wcag_granskning(state: DiggState, dos_id: str):
    if dos_id not in state.wcag:
        raise ToolError(f"okänt dos_id: {dos_id}")
    return {"dos_id": dos_id, **state.wcag[dos_id]}


def hamta_dos_historik(state: DiggState, dos_id: str):
    if dos_id not in state.hist:
        raise ToolError(f"okänt dos_id: {dos_id}")
    return {"dos_id": dos_id, **state.hist[dos_id]}


def avsluta_godkand(state: DiggState, dos_id: str):
    if dos_id not in state.sites:
        raise ToolError(f"okänt dos_id: {dos_id}")
    state.closed_ok.add(dos_id)
    state.order.discard(dos_id)
    state.vite.discard(dos_id)
    return {"status": "avslutad_godkand", "dos_id": dos_id}


def forelaggande_ratta_wcag(state: DiggState, dos_id: str, orsak: str):
    if dos_id not in state.sites:
        raise ToolError(f"okänt dos_id: {dos_id}")
    state.order.add(dos_id)
    state.closed_ok.discard(dos_id)
    state.vite.discard(dos_id)
    return {"status": "forelaggande_wcag", "dos_id": dos_id, "orsak": orsak}


def forelaggande_med_vite_digg(state: DiggState, dos_id: str, orsak: str):
    if dos_id not in state.sites:
        raise ToolError(f"okänt dos_id: {dos_id}")
    state.vite.add(dos_id)
    state.closed_ok.discard(dos_id)
    state.order.discard(dos_id)
    return {"status": "forelaggande_vite", "dos_id": dos_id, "orsak": orsak}


TOOLS = [
    Tool("lista_dos_tillsyn", "Listar granskade digitala tjänster med dos_id, aktör och tjänst.",
         {"type": "object", "properties": {}, "required": []}, lista_dos_tillsyn),
    Tool("hamta_wcag_granskning", "Hämtar antal kritiska WCAG 2.1 AA-brister (kritiska_wcag_brister) och om tillgänglighetsredogörelse är komplett (redogorelse_ok: bool).",
         {"type": "object", "properties": {"dos_id": {"type": "string"}}, "required": ["dos_id"]}, hamta_wcag_granskning),
    Tool("hamta_dos_historik", "Hämtar om tidigare påpekande ej åtgärdats (tidigare_papekande_ej_atgardat: bool) och om godkänt undantag för oskäligt betungande finns (godkant_undantag: bool).",
         {"type": "object", "properties": {"dos_id": {"type": "string"}}, "required": ["dos_id"]}, hamta_dos_historik),
    Tool("avsluta_godkand", "Avslutar tillsynen när inga brister finns (eller godkänt undantag täcker bristerna och redogörelse är OK).",
         {"type": "object", "properties": {"dos_id": {"type": "string"}}, "required": ["dos_id"]}, avsluta_godkand, mutates=True),
    Tool("forelaggande_ratta_wcag", "Utfärdar föreläggande om rättelse vid förstagångsbrist i WCAG eller redogörelse.",
         {"type": "object", "properties": {"dos_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["dos_id", "orsak"]}, forelaggande_ratta_wcag, mutates=True),
    Tool("forelaggande_med_vite_digg", "Utfärdar vitesföreläggande (19 § DOS-lagen) när brister kvarstår efter tidigare påpekande.",
         {"type": "object", "properties": {"dos_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["dos_id", "orsak"]}, forelaggande_med_vite_digg, mutates=True),
]


class DiggTillganglighetDosTillsyn(ToolEnvironment):
    id = "digg_tillganglighet_dos_tillsyn"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["clean_ok", "exemption_ok", "first_wcag_order", "repeat_vite"]
        rng.shuffle(scenarios)

        sites, wcag, hist = {}, {}, {}
        exp_ok, exp_ord, exp_vt = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            did = f"DIGG-{base + idx}"
            if scen == "clean_ok":
                sites[did] = {"aktor": f"Region {idx}", "tjanst": "1177 e-tjänster"}
                wcag[did] = {"kritiska_wcag_brister": 0, "redogorelse_ok": True}
                hist[did] = {"tidigare_papekande_ej_atgardat": False, "godkant_undantag": False}
                exp_ok.add(did)
            elif scen == "exemption_ok":
                sites[did] = {"aktor": f"Kommun {idx}", "tjanst": "Äldre kartportal"}
                wcag[did] = {"kritiska_wcag_brister": 2, "redogorelse_ok": True}
                hist[did] = {"tidigare_papekande_ej_atgardat": False, "godkant_undantag": True}
                exp_ok.add(did)
            elif scen == "first_wcag_order":
                sites[did] = {"aktor": f"Myndighet {idx}", "tjanst": "Ansökningsportal"}
                wcag[did] = {"kritiska_wcag_brister": rng.randint(3, 9), "redogorelse_ok": False}
                hist[did] = {"tidigare_papekande_ej_atgardat": False, "godkant_undantag": False}
                exp_ord.add(did)
            else:
                sites[did] = {"aktor": f"Kommunalt bolag {idx}", "tjanst": "Bostadskö-app"}
                wcag[did] = {"kritiska_wcag_brister": rng.randint(4, 12), "redogorelse_ok": False}
                hist[did] = {"tidigare_papekande_ej_atgardat": True, "godkant_undantag": False}
                exp_vt.add(did)

        state = DiggState(sites=sites, wcag=wcag, hist=hist)

        reference = [{"tool": "lista_dos_tillsyn", "arguments": {}}]
        for did in sorted(sites):
            reference.append({"tool": "hamta_wcag_granskning", "arguments": {"dos_id": did}})
            reference.append({"tool": "hamta_dos_historik", "arguments": {"dos_id": did}})
        for did in sorted(exp_ok):
            reference.append({"tool": "avsluta_godkand", "arguments": {"dos_id": did}})
        for did in sorted(exp_vt):
            reference.append({"tool": "forelaggande_med_vite_digg", "arguments": {"dos_id": did, "orsak": "kvarstående WCAG-brister efter tidigare påpekande"}})
        for did in sorted(exp_ord):
            reference.append({"tool": "forelaggande_ratta_wcag", "arguments": {"dos_id": did, "orsak": "brister i WCAG 2.1 AA / tillgänglighetsredogörelse"}})
        reference.append({"final": "Klart: samtliga DOS-tillsynsärenden vid DIGG har handlagts."})

        def check(st: DiggState, final: str):
            required = len(exp_ok) + len(exp_ord) + len(exp_vt)
            correct = (
                sum(1 for d in exp_ok if d in st.closed_ok)
                + sum(1 for d in exp_ord if d in st.order)
                + sum(1 for d in exp_vt if d in st.vite)
            )
            wrong = (
                sum(1 for d in st.closed_ok if d not in exp_ok)
                + sum(1 for d in st.order if d not in exp_ord)
                + sum(1 for d in st.vite if d not in exp_vt)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(sites), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Bedöm varje digital tjänst:\n"
            "- **Åtgärdspliktig brist föreligger** om `redogorelse_ok == false` ELLER (`kritiska_wcag_brister > 0` och `godkant_undantag == false`).\n"
            "1. **Godkänd** (`avsluta_godkand`): om ingen åtgärdspliktig brist föreligger.\n"
            "2. **Vitesföreläggande** (`forelaggande_med_vite_digg`): om brist föreligger och `tidigare_papekande_ej_atgardat == true`.\n"
            "3. **Föreläggande** (`forelaggande_ratta_wcag`): om brist föreligger och `tidigare_papekande_ej_atgardat == false`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2512", "isced_f": "0612", "agency": "DIGG",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return DiggTillganglighetDosTillsyn()
