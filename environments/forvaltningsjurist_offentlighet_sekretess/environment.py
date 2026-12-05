"""Utlämnande av allmän handling och sekretessprövning enligt TF/OSL (SSYK 2615, ISCED-F 0421).

Grounded in `task_catalogue` blueprint `2615-02` (Förvaltnings- och
organisationsjurister: "Pröva begäran om utlämnande av allmän handling enligt
tryckfrihetsförordningen (TF) och offentlighets- och sekretesslagen (OSL)") +
`naiss-se/swedish-personas-v3`.

Deep 7-tool Swedish administrative-law workflow requiring cross-referencing 3 sources:
- Public-access requests (`lista_utlamnanden`)
- Document registry metadata (`hamta_handling`: expedierad/inkommen vs arbetsmaterial, sekretesskategori, delvis maskningsbar)
- OSL legal reference (`hamta_osl_paragraf`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Utlämnandekö #{batch_no} hos förvaltningsjurist {jurist} i {kommun} ({lan}): pröva {n} skyndsamma begäranden om allmän handling enligt TF och OSL.",
    "Sekretessprövning #{batch_no} ({jurist}, {kommun}): avgör om begärda handlingar är allmänna handlingar och om de ska lämnas ut helt, maskeras med OSL-hänvisning eller avslås.",
    "Diariet {kommun} ({jurist}): {n} begäranden om utlämnande har inkommit — kontrollera handlingsstatus och tillämplig OSL-paragraf före beslut.",
]


@dataclass
class FoiaState:
    requests: dict
    docs: dict
    osl: dict
    released_full: set = field(default_factory=set)
    released_redacted: dict = field(default_factory=dict)   # arende_id -> osl_paragraf
    denied_secrecy: dict = field(default_factory=dict)      # arende_id -> osl_paragraf
    not_public: set = field(default_factory=set)


def lista_utlamnanden(state: FoiaState):
    return [
        {
            "arende_id": aid,
            **r,
            "utlamnad_helt": aid in state.released_full,
            "utlamnad_maskerad": state.released_redacted.get(aid),
            "avslag_sekretess": state.denied_secrecy.get(aid),
            "ej_allman_handling": aid in state.not_public,
        }
        for aid, r in state.requests.items()
    ]


def hamta_handling(state: FoiaState, handling_id: str):
    if handling_id not in state.docs:
        raise ToolError(f"okänd handling_id: {handling_id}")
    return {"handling_id": handling_id, **state.docs[handling_id]}


def hamta_osl_paragraf(state: FoiaState, kategori: str):
    if kategori not in state.osl:
        raise ToolError(f"okänd sekretesskategori: {kategori}")
    return {"kategori": kategori, **state.osl[kategori]}


def lamna_ut_helt(state: FoiaState, arende_id: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.released_full.add(arende_id)
    state.released_redacted.pop(arende_id, None)
    state.denied_secrecy.pop(arende_id, None)
    state.not_public.discard(arende_id)
    return {"status": "utlamnad_helt", "arende_id": arende_id}


def lamna_ut_maskerad(state: FoiaState, arende_id: str, osl_paragraf: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.released_redacted[arende_id] = osl_paragraf
    state.released_full.discard(arende_id)
    state.denied_secrecy.pop(arende_id, None)
    state.not_public.discard(arende_id)
    return {"status": "utlamnad_maskerad", "arende_id": arende_id, "osl_paragraf": osl_paragraf}


def avslag_sekretess(state: FoiaState, arende_id: str, osl_paragraf: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied_secrecy[arende_id] = osl_paragraf
    state.released_full.discard(arende_id)
    state.released_redacted.pop(arende_id, None)
    state.not_public.discard(arende_id)
    return {"status": "avslag_sekretess", "arende_id": arende_id, "osl_paragraf": osl_paragraf}


def avvisa_ej_allman_handling(state: FoiaState, arende_id: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.not_public.add(arende_id)
    state.released_full.discard(arende_id)
    state.released_redacted.pop(arende_id, None)
    state.denied_secrecy.pop(arende_id, None)
    return {"status": "ej_allman_handling", "arende_id": arende_id}


TOOLS = [
    Tool("lista_utlamnanden", "Listar inkomna begäranden om utlämnande av allmän handling med handling_id och sökande.",
         {"type": "object", "properties": {}, "required": []}, lista_utlamnanden),
    Tool("hamta_handling", "Hämtar handlingens status (allman_handling true/false, sekretess_kategori, kan_maskeras_delvis).",
         {"type": "object", "properties": {"handling_id": {"type": "string"}}, "required": ["handling_id"]}, hamta_handling),
    Tool("hamta_osl_paragraf", "Hämtar tillämplig OSL-paragraf för en sekretesskategori ('halso_sjukvard'/'socialtjanst'/'affarssekretess'/'sakerhet').",
         {"type": "object", "properties": {"kategori": {"type": "string"}}, "required": ["kategori"]}, hamta_osl_paragraf),
    Tool("lamna_ut_helt", "Lämnar ut allmän handling i sin helhet utan sekretessmaskering.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         lamna_ut_helt, mutates=True),
    Tool("lamna_ut_maskerad", "Lämnar ut allmän handling i maskerat skick med angiven OSL-paragraf.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "osl_paragraf": {"type": "string"}},
          "required": ["arende_id", "osl_paragraf"]}, lamna_ut_maskerad, mutates=True),
    Tool("avslag_sekretess", "Avslår begäran i sin helhet med stöd av angiven OSL-paragraf när handlingen inte kan maskeras.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "osl_paragraf": {"type": "string"}},
          "required": ["arende_id", "osl_paragraf"]}, avslag_sekretess, mutates=True),
    Tool("avvisa_ej_allman_handling", "Meddelar avslag/avvisning då handlingen är internt arbetsmaterial (ej allmän handling enligt 2 kap. TF).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         avvisa_ej_allman_handling, mutates=True),
]


class ForvaltningsjuristOffentlighetSekretess(ToolEnvironment):
    id = "forvaltningsjurist_offentlighet_sekretess"

    def generate(self, rng):
        jurist = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        osl = {
            "halso_sjukvard": {"osl_paragraf": "25 kap. 1 § OSL"},
            "socialtjanst": {"osl_paragraf": "26 kap. 1 § OSL"},
            "affarssekretess": {"osl_paragraf": "31 kap. 16 § OSL"},
            "sakerhet": {"osl_paragraf": "18 kap. 8 § OSL"},
        }

        scenarios = ["full_release", "redact_trade", "deny_social", "not_public_draft", rng.choice(["redact_health", "deny_sec"])]
        rng.shuffle(scenarios)

        requests, docs = {}, {}
        exp_full, exp_red, exp_deny, exp_np = set(), {}, {}, set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"UTL-{base + idx}"
            hid = f"HND-{base + idx}"
            req_by = sample_persona(rng, split=self._split)
            requests[aid] = {"handling_id": hid, "sokande": req_by.name}

            if scen == "full_release":
                docs[hid] = {"titel": "Beslutsprotokoll kommunstyrelsen", "allman_handling": True, "sekretess_kategori": None, "kan_maskeras_delvis": False}
                exp_full.add(aid)
            elif scen == "redact_trade":
                docs[hid] = {"titel": "Upphandlingsanbud med prisbilaga", "allman_handling": True, "sekretess_kategori": "affarssekretess", "kan_maskeras_delvis": True}
                exp_red[aid] = "31 kap. 16 § OSL"
            elif scen == "redact_health":
                docs[hid] = {"titel": "Avvikelserapport med patientinitialer", "allman_handling": True, "sekretess_kategori": "halso_sjukvard", "kan_maskeras_delvis": True}
                exp_red[aid] = "25 kap. 1 § OSL"
            elif scen == "deny_social":
                docs[hid] = {"titel": "Barnavårdsutredning (LVU)", "allman_handling": True, "sekretess_kategori": "socialtjanst", "kan_maskeras_delvis": False}
                exp_deny[aid] = "26 kap. 1 § OSL"
            elif scen == "deny_sec":
                docs[hid] = {"titel": "Larmritning kommunalt vattenverk", "allman_handling": True, "sekretess_kategori": "sakerhet", "kan_maskeras_delvis": False}
                exp_deny[aid] = "18 kap. 8 § OSL"
            else:
                docs[hid] = {"titel": "Oexpedierat tjänsteutlåtande (internt utkast)", "allman_handling": False, "sekretess_kategori": "affarssekretess", "kan_maskeras_delvis": True}
                exp_np.add(aid)

        state = FoiaState(requests=requests, docs=docs, osl=osl)

        reference = [{"tool": "lista_utlamnanden", "arguments": {}}]
        cats = set()
        for aid in sorted(requests):
            hid = requests[aid]["handling_id"]
            reference.append({"tool": "hamta_handling", "arguments": {"handling_id": hid}})
            c = docs[hid]["sekretess_kategori"]
            if c:
                cats.add(c)
        for c in sorted(cats):
            reference.append({"tool": "hamta_osl_paragraf", "arguments": {"kategori": c}})
        for aid in sorted(exp_full):
            reference.append({"tool": "lamna_ut_helt", "arguments": {"arende_id": aid}})
        for aid, p in sorted(exp_red.items()):
            reference.append({"tool": "lamna_ut_maskerad", "arguments": {"arende_id": aid, "osl_paragraf": p}})
        for aid, p in sorted(exp_deny.items()):
            reference.append({"tool": "avslag_sekretess", "arguments": {"arende_id": aid, "osl_paragraf": p}})
        for aid in sorted(exp_np):
            reference.append({"tool": "avvisa_ej_allman_handling", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: samtliga begäranden om utlämnande av allmän handling är prövade enligt TF och OSL."})

        def check(st: FoiaState, final: str):
            required = len(exp_full) + len(exp_red) + len(exp_deny) + len(exp_np)
            correct = (
                sum(1 for aid in exp_full if aid in st.released_full)
                + sum(1 for aid, p in exp_red.items() if st.released_redacted.get(aid) == p)
                + sum(1 for aid, p in exp_deny.items() if st.denied_secrecy.get(aid) == p)
                + sum(1 for aid in exp_np if aid in st.not_public)
            )
            wrong = (
                sum(1 for aid in st.released_full if aid not in exp_full)
                + sum(1 for aid, p in st.released_redacted.items() if exp_red.get(aid) != p)
                + sum(1 for aid, p in st.denied_secrecy.items() if exp_deny.get(aid) != p)
                + sum(1 for aid in st.not_public if aid not in exp_np)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(jurist=jurist.name, kommun=jurist.kommun, lan=jurist.lan, n=len(requests), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ärende i följande ordning:\n"
            "1. Om `allman_handling == false`: anropa `avvisa_ej_allman_handling` (oavsett eventuell sekretesskategori).\n"
            "2. Om `allman_handling == true` och `sekretess_kategori` är `null`: anropa `lamna_ut_helt`.\n"
            "3. Om `allman_handling == true` och `sekretess_kategori` finns: slå upp exakt `osl_paragraf` via `hamta_osl_paragraf`. Anropa `lamna_ut_maskerad` om `kan_maskeras_delvis == true`, annars `avslag_sekretess`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=22,
            meta={"ssyk_code": "2615", "isced_f": "0421", "task_catalogue_id": "2615-02",
                  "persona_uuids": [jurist.uuid], "level": "hard"},
        )


def create():
    return ForvaltningsjuristOffentlighetSekretess()
