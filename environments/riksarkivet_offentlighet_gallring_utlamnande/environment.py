"""Riksarkivet: utlämnande av allmän handling (TF 2 kap.) och sekretessprövning (OSL) (SSYK 2621, ISCED-F 0322).

Authentic National Archives of Sweden (Riksarkivet) public-records disclosure workflow:
- Lists incoming requests for public records (`lista_utlamnandebegaran`)
- Checks document status under 2 kap. TF (`hamta_handlingsstatus`: allmän handling vs arbetsmaterial)
- Checks OSL secrecy classification (`hamta_sekretessbedomning`: none / partial -> redact / full -> deny with appeal info)
- Actions: `lamna_ut_omgaende`, `lamna_ut_maskad`, `avsla_med_overklagandehanvisning`, `meddela_ej_allman_handling`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Utlämnandekö Riksarkivet ({kommun}, {lan}), arkivarie {clerk}, bunt #{batch_no}: pröva {n} begäranden om allmän handling enligt 2 kap. TF och OSL.",
    "Sekretessprövning #{batch_no} (Riksarkivet, {clerk}): skyndsamhetskrav gäller — avgör allmän handling, delvis maskning eller avslag med överklagandehänvisning.",
    "Arkivärenden Riksarkivet ({clerk}, {kommun}): lämna ut offentliga handlingar omgående, maska sekretessbelagda uppgifter eller avslå enligt OSL.",
]


@dataclass
class RaState:
    reqs: dict
    docs: dict
    secrecy: dict
    released: set = field(default_factory=set)
    redacted: set = field(default_factory=set)
    denied_osl: set = field(default_factory=set)
    not_public: set = field(default_factory=set)


def lista_utlamnandebegaran(state: RaState):
    return [
        {
            "beg_id": bid,
            **r,
            "utlamnad_full": bid in state.released,
            "utlamnad_maskad": bid in state.redacted,
            "avslag_osl": bid in state.denied_osl,
            "ej_allman_handling": bid in state.not_public,
        }
        for bid, r in state.reqs.items()
    ]


def hamta_handlingsstatus(state: RaState, beg_id: str):
    if beg_id not in state.docs:
        raise ToolError(f"okänt beg_id: {beg_id}")
    return {"beg_id": beg_id, **state.docs[beg_id]}


def hamta_sekretessbedomning(state: RaState, beg_id: str):
    if beg_id not in state.secrecy:
        raise ToolError(f"okänt beg_id: {beg_id}")
    return {"beg_id": beg_id, **state.secrecy[beg_id]}


def lamna_ut_omgaende(state: RaState, beg_id: str):
    if beg_id not in state.reqs:
        raise ToolError(f"okänt beg_id: {beg_id}")
    state.released.add(beg_id)
    state.redacted.discard(beg_id)
    state.denied_osl.discard(beg_id)
    state.not_public.discard(beg_id)
    return {"status": "utlamnad_full", "beg_id": beg_id}


def lamna_ut_maskad(state: RaState, beg_id: str, osl_kapitel: str):
    if beg_id not in state.reqs:
        raise ToolError(f"okänt beg_id: {beg_id}")
    state.redacted.add(beg_id)
    state.released.discard(beg_id)
    state.denied_osl.discard(beg_id)
    state.not_public.discard(beg_id)
    return {"status": "utlamnad_maskad", "beg_id": beg_id, "osl_kapitel": osl_kapitel}


def avsla_med_overklagandehanvisning(state: RaState, beg_id: str, osl_kapitel: str):
    if beg_id not in state.reqs:
        raise ToolError(f"okänt beg_id: {beg_id}")
    state.denied_osl.add(beg_id)
    state.released.discard(beg_id)
    state.redacted.discard(beg_id)
    state.not_public.discard(beg_id)
    return {"status": "avslag_osl", "beg_id": beg_id, "osl_kapitel": osl_kapitel}


def meddela_ej_allman_handling(state: RaState, beg_id: str):
    if beg_id not in state.reqs:
        raise ToolError(f"okänt beg_id: {beg_id}")
    state.not_public.add(beg_id)
    state.released.discard(beg_id)
    state.redacted.discard(beg_id)
    state.denied_osl.discard(beg_id)
    return {"status": "ej_allman_handling", "beg_id": beg_id}


TOOLS = [
    Tool("lista_utlamnandebegaran", "Listar begäranden om utlämnande av handling med beg_id och efterfrågad volym/handling.",
         {"type": "object", "properties": {}, "required": []}, lista_utlamnandebegaran),
    Tool("hamta_handlingsstatus", "Kontrollerar om handlingen är allmän handling enligt 2 kap. TF (allman_handling: bool) eller ej expedierat arbetsmaterial.",
         {"type": "object", "properties": {"beg_id": {"type": "string"}}, "required": ["beg_id"]}, hamta_handlingsstatus),
    Tool("hamta_sekretessbedomning", "Hämtar OSL-sekretessnivå ('ingen', 'delvis', 'hel') och tillämpligt lagrum.",
         {"type": "object", "properties": {"beg_id": {"type": "string"}}, "required": ["beg_id"]}, hamta_sekretessbedomning),
    Tool("lamna_ut_omgaende", "Lämnar ut hela handlingen skyndsamt utan maskning när ingen sekretess råder.",
         {"type": "object", "properties": {"beg_id": {"type": "string"}}, "required": ["beg_id"]}, lamna_ut_omgaende, mutates=True),
    Tool("lamna_ut_maskad", "Lämnar ut handlingen med maskade sekretessuppgifter vid delvis sekretess.",
         {"type": "object", "properties": {"beg_id": {"type": "string"}, "osl_kapitel": {"type": "string"}},
          "required": ["beg_id", "osl_kapitel"]}, lamna_ut_maskad, mutates=True),
    Tool("avsla_med_overklagandehanvisning", "Avslår begäran i sin helhet vid hel sekretess och bifogar överklagandehänvisning till kammarrätten.",
         {"type": "object", "properties": {"beg_id": {"type": "string"}, "osl_kapitel": {"type": "string"}},
          "required": ["beg_id", "osl_kapitel"]}, avsla_med_overklagandehanvisning, mutates=True),
    Tool("meddela_ej_allman_handling", "Meddelar att handlingen inte är allmän handling enligt 2 kap. TF (t.ex. internt utkast/minnesanteckning).",
         {"type": "object", "properties": {"beg_id": {"type": "string"}}, "required": ["beg_id"]}, meddela_ej_allman_handling, mutates=True),
]


class RiksarkivetOffentlighetGallringUtlamnande(ToolEnvironment):
    id = "riksarkivet_offentlighet_gallring_utlamnande"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["full_release", "partial_redact", "full_secrecy_deny", "draft_not_public"]
        rng.shuffle(scenarios)

        reqs, docs, secrecy = {}, {}, {}
        exp_rel, exp_red, exp_den, exp_np = set(), set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            bid = f"RA-{base + idx}"
            if scen == "full_release":
                reqs[bid] = {"handling": f"Beslutsprotokoll 1998 vol. {idx}", "sokande": "Anonym begäran (2 kap. 18 § TF)"}
                docs[bid] = {"allman_handling": True, "typ": "expedierat protokoll"}
                secrecy[bid] = {"sekretessniva": "ingen", "lagrum": None}
                exp_rel.add(bid)
            elif scen == "partial_redact":
                reqs[bid] = {"handling": f"Socialutredningsakt 1984 #{idx}", "sokande": "Forskare / journalist"}
                docs[bid] = {"allman_handling": True, "typ": "inkommen handling"}
                secrecy[bid] = {"sekretessniva": "delvis", "lagrum": "26 kap. 1 § OSL"}
                exp_red.add(bid)
            elif scen == "full_secrecy_deny":
                reqs[bid] = {"handling": f"Försvarsanläggning ritningsserie #{idx}", "sokande": "Allmänheten"}
                docs[bid] = {"allman_handling": True, "typ": "upprättad handling"}
                secrecy[bid] = {"sekretessniva": "hel", "lagrum": "15 kap. 2 § OSL"}
                exp_den.add(bid)
            else:
                reqs[bid] = {"handling": f"Oavslutat utkast PM #{idx}", "sokande": "Allmänheten"}
                docs[bid] = {"allman_handling": False, "typ": "ej expedierat arbetsmaterial"}
                secrecy[bid] = {"sekretessniva": "ingen", "lagrum": None}
                exp_np.add(bid)

        state = RaState(reqs=reqs, docs=docs, secrecy=secrecy)

        reference = [{"tool": "lista_utlamnandebegaran", "arguments": {}}]
        for bid in sorted(reqs):
            reference.append({"tool": "hamta_handlingsstatus", "arguments": {"beg_id": bid}})
            reference.append({"tool": "hamta_sekretessbedomning", "arguments": {"beg_id": bid}})
        for bid in sorted(exp_np):
            reference.append({"tool": "meddela_ej_allman_handling", "arguments": {"beg_id": bid}})
        for bid in sorted(exp_rel):
            reference.append({"tool": "lamna_ut_omgaende", "arguments": {"beg_id": bid}})
        for bid in sorted(exp_red):
            reference.append({"tool": "lamna_ut_maskad", "arguments": {"beg_id": bid, "osl_kapitel": secrecy[bid]["lagrum"]}})
        for bid in sorted(exp_den):
            reference.append({"tool": "avsla_med_overklagandehanvisning", "arguments": {"beg_id": bid, "osl_kapitel": secrecy[bid]["lagrum"]}})
        reference.append({"final": "Klart: samtliga utlämnandebegäranden har prövats enligt 2 kap. TF och OSL."})

        def check(st: RaState, final: str):
            required = len(exp_rel) + len(exp_red) + len(exp_den) + len(exp_np)
            correct = (
                sum(1 for b in exp_rel if b in st.released)
                + sum(1 for b in exp_red if b in st.redacted)
                + sum(1 for b in exp_den if b in st.denied_osl)
                + sum(1 for b in exp_np if b in st.not_public)
            )
            wrong = (
                sum(1 for b in st.released if b not in exp_rel)
                + sum(1 for b in st.redacted if b not in exp_red)
                + sum(1 for b in st.denied_osl if b not in exp_den)
                + sum(1 for b in st.not_public if b not in exp_np)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(reqs), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje begäran i följande ordning:\n"
            "1. **Ej allmän handling** (`meddela_ej_allman_handling`): om `allman_handling == false`.\n"
            "2. **Sekretessprövning (OSL)** för allmänna handlingar:\n"
            "   - `sekretessniva == \"ingen\"` -> `lamna_ut_omgaende`.\n"
            "   - `sekretessniva == \"delvis\"` -> `lamna_ut_maskad`.\n"
            "   - `sekretessniva == \"hel\"` -> `avsla_med_overklagandehanvisning`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2621", "isced_f": "0322", "agency": "Riksarkivet",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return RiksarkivetOffentlighetGallringUtlamnande()
