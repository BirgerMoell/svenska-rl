"""Konsumentverket / KO: tillsyn av rea-prissättning (30-dagarsregeln), greenwashing och vitesföreläggande (SSYK 2615, ISCED-F 0421).

Authentic Swedish Consumer Agency (Konsumentverket) supervision workflow:
- Lists consumer complaints (`lista_anmalningar`)
- Fetches 30-day price history (`hamta_prishistorik`: Prisinformationslagen 7 a §)
- Fetches marketing substantiation & prior KO warnings (`hamta_tillsynsregister`)
- Actions: `avskriv_anmalan`, `skicka_tillsynsbrev`, `forbudsforelaggande_vite`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Tillsynsbunt #{batch_no}, Konsumentverket ({kommun}, {lan}), jurist {clerk}: pröva {n} konsumentanmälningar enligt Marknadsföringslagen (MFL) och Prisinformationslagen.",
    "KO-granskning #{batch_no} (Konsumentverket, {clerk}): kontrollera 30-dagars lägsta pris vid rea, styrkta miljöpåståenden och tidigare tillsynsvarningar.",
    "Ärendelista Konsumentverket ({clerk}, {kommun}): avskriv sakliga kampanjer, skicka tillsynsbrev eller utfärda förbudsföreläggande med vite vid upprepade överträdelser.",
]


@dataclass
class KoState:
    cases: dict
    prices: dict
    history: dict
    dismissed: set = field(default_factory=set)
    warned: set = field(default_factory=set)
    vite_orders: dict = field(default_factory=dict)  # arende_id -> vite_kr


def lista_anmalningar(state: KoState):
    return [
        {
            "arende_id": aid,
            **c,
            "avskriven": aid in state.dismissed,
            "tillsynsbrev": aid in state.warned,
            "forbud_vite_kr": state.vite_orders.get(aid),
        }
        for aid, c in state.cases.items()
    ]


def hamta_prishistorik(state: KoState, arende_id: str):
    if arende_id not in state.prices:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.prices[arende_id]}


def hamta_tillsynsregister(state: KoState, foretag_id: str):
    if foretag_id not in state.history:
        raise ToolError(f"okänt foretag_id: {foretag_id}")
    return {"foretag_id": foretag_id, **state.history[foretag_id]}


def avskriv_anmalan(state: KoState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.dismissed.add(arende_id)
    state.warned.discard(arende_id)
    state.vite_orders.pop(arende_id, None)
    return {"status": "avskriven", "arende_id": arende_id}


def skicka_tillsynsbrev(state: KoState, arende_id: str, overtradelse: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.warned.add(arende_id)
    state.dismissed.discard(arende_id)
    state.vite_orders.pop(arende_id, None)
    return {"status": "tillsynsbrev", "arende_id": arende_id, "overtradelse": overtradelse}


def forbudsforelaggande_vite(state: KoState, arende_id: str, vite_kr: int):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if vite_kr <= 0:
        raise ToolError("vite_kr måste vara positivt")
    state.vite_orders[arende_id] = int(vite_kr)
    state.dismissed.discard(arende_id)
    state.warned.discard(arende_id)
    return {"status": "forbudsforelaggande_vite", "arende_id": arende_id, "vite_kr": int(vite_kr)}


TOOLS = [
    Tool("lista_anmalningar", "Listar inkomna konsumentanmälningar med arende_id, foretag_id, kampanjtyp ('rea' eller 'miljopastaende') och annonserat jämförpris.",
         {"type": "object", "properties": {}, "required": []}, lista_anmalningar),
    Tool("hamta_prishistorik", "Hämtar produktens verkliga lägsta pris senaste 30 dagarna samt om miljöpåstående har oberoende verifiering.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_prishistorik),
    Tool("hamta_tillsynsregister", "Hämtar antal tidigare KO-varningar för företaget samt årsomsättning i MSEK.",
         {"type": "object", "properties": {"foretag_id": {"type": "string"}}, "required": ["foretag_id"]}, hamta_tillsynsregister),
    Tool("avskriv_anmalan", "Avskriver anmälan när marknadsföringen följer MFL och Prisinformationslagen.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, avskriv_anmalan, mutates=True),
    Tool("skicka_tillsynsbrev", "Skickar tillsynsbrev med begäran om rättelse vid förstagångsöverträdelse (0 tidigare varningar).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "overtradelse": {"type": "string"}},
          "required": ["arende_id", "overtradelse"]}, skicka_tillsynsbrev, mutates=True),
    Tool("forbudsforelaggande_vite", "Utfärdar förbudsföreläggande med vite (kr) vid överträdelse där företaget redan har >= 1 tidigare varning.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "vite_kr": {"type": "integer"}},
          "required": ["arende_id", "vite_kr"]}, forbudsforelaggande_vite, mutates=True),
]


class KonsumentverketMarknadsforingAvtalsvillkor(ToolEnvironment):
    id = "konsumentverket_marknadsforing_avtalsvillkor"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        firms = ["NordicHem AB", "SveaMode E-handel AB", "GrönKraft Energi AB", "KronoElektronik AB", "SkandiSport AB"]
        rng.shuffle(firms)

        scenarios = ["compliant_dismiss", "fake_rea_first_warn", "repeat_greenwash_vite", "repeat_rea_vite"]
        rng.shuffle(scenarios)

        cases, prices, history = {}, {}, {}
        exp_dis, exp_warn, exp_vite = set(), set(), {}

        for idx, scen in enumerate(scenarios, 1):
            aid = f"KO-{base + idx}"
            fid = f"ORG-{base + idx}"
            firm = firms[idx - 1]
            oms = rng.choice([25, 80, 220])

            if scen == "compliant_dismiss":
                low30 = rng.randrange(499, 1499, 100)
                cases[aid] = {"foretag_id": fid, "foretag": firm, "typ": "rea", "annonserat_jamforpris_kr": low30}
                prices[aid] = {"lagsta_pris_30d_kr": low30, "verifierat_miljopastaende": True}
                history[fid] = {"tidigare_varningar": 0, "omsattning_msek": oms}
                exp_dis.add(aid)
            elif scen == "fake_rea_first_warn":
                low30 = rng.randrange(500, 1200, 100)
                cases[aid] = {"foretag_id": fid, "foretag": firm, "typ": "rea", "annonserat_jamforpris_kr": low30 + 300}
                prices[aid] = {"lagsta_pris_30d_kr": low30, "verifierat_miljopastaende": True}
                history[fid] = {"tidigare_varningar": 0, "omsattning_msek": oms}
                exp_warn.add(aid)
            elif scen == "repeat_greenwash_vite":
                cases[aid] = {"foretag_id": fid, "foretag": firm, "typ": "miljopastaende", "annonserat_jamforpris_kr": None}
                prices[aid] = {"lagsta_pris_30d_kr": None, "verifierat_miljopastaende": False}
                history[fid] = {"tidigare_varningar": rng.randint(1, 3), "omsattning_msek": oms}
                vite = 250000 if oms < 50 else (500000 if oms < 150 else 1000000)
                exp_vite[aid] = vite
            else:
                low30 = rng.randrange(600, 1500, 100)
                cases[aid] = {"foretag_id": fid, "foretag": firm, "typ": "rea", "annonserat_jamforpris_kr": low30 + 400}
                prices[aid] = {"lagsta_pris_30d_kr": low30, "verifierat_miljopastaende": True}
                history[fid] = {"tidigare_varningar": rng.randint(1, 2), "omsattning_msek": oms}
                vite = 250000 if oms < 50 else (500000 if oms < 150 else 1000000)
                exp_vite[aid] = vite

        state = KoState(cases=cases, prices=prices, history=history)

        reference = [{"tool": "lista_anmalningar", "arguments": {}}]
        for aid in sorted(cases):
            fid = cases[aid]["foretag_id"]
            reference.append({"tool": "hamta_prishistorik", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_tillsynsregister", "arguments": {"foretag_id": fid}})
        for aid in sorted(exp_dis):
            reference.append({"tool": "avskriv_anmalan", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_warn):
            reference.append({"tool": "skicka_tillsynsbrev", "arguments": {"arende_id": aid, "overtradelse": "vilseledande jämförpris (7 a § PIL)"}})
        for aid, v in sorted(exp_vite.items()):
            reference.append({"tool": "forbudsforelaggande_vite", "arguments": {"arende_id": aid, "vite_kr": v}})
        reference.append({"final": "Klart: samtliga konsumenttillsynsärenden är handlagda enligt MFL."})

        def check(st: KoState, final: str):
            required = len(exp_dis) + len(exp_warn) + len(exp_vite)
            correct = (
                sum(1 for a in exp_dis if a in st.dismissed)
                + sum(1 for a in exp_warn if a in st.warned)
                + sum(1 for a, v in exp_vite.items() if st.vite_orders.get(a) == v)
            )
            wrong = (
                sum(1 for a in st.dismissed if a not in exp_dis)
                + sum(1 for a in st.warned if a not in exp_warn)
                + sum(1 for a, v in st.vite_orders.items() if exp_vite.get(a) != v)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Bedöm varje anmälan:\n"
            "- **Överträdelse föreligger** om:\n"
            "  - `typ == \"rea\"` och `annonserat_jamforpris_kr > lagsta_pris_30d_kr` (brott mot 30-dagarsregeln), ELLER\n"
            "  - `typ == \"miljopastaende\"` och `verifierat_miljopastaende == false` (ostyrkt miljöpåstående).\n"
            "- **Ingen överträdelse** -> `avskriv_anmalan`.\n"
            "- **Överträdelse + `tidigare_varningar == 0`** -> `skicka_tillsynsbrev`.\n"
            "- **Överträdelse + `tidigare_varningar >= 1`** -> `forbudsforelaggande_vite` med vitesbelopp efter `omsattning_msek`: `< 50` -> `250000 kr`, `50–149` -> `500000 kr`, `>= 150` -> `1000000 kr`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2615", "isced_f": "0421", "agency": "Konsumentverket",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return KonsumentverketMarknadsforingAvtalsvillkor()
