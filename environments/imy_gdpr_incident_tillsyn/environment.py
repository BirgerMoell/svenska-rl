"""IMY: tillsyn av personuppgiftsincidenter enligt art. 33–34 GDPR (SSYK 2615, ISCED-F 0421).

Authentic Swedish government agency workflow (Integritetsskyddsmyndigheten, IMY):
Cross-references incoming 72h GDPR breach notifications (`lista_anmalningar`) against:
- Technical & data-sensitivity assessment (`hamta_incidentdetaljer`: art. 9 sensitive data, encryption, affected count, data subjects notified)
- Statutory timeliness check (`hamta_tidslogg`: hours from discovery to IMY notification vs 72h cap)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Incidenttriage IMY (Integritetsskyddsmyndigheten), jurist {jurist}, bunt #{batch_no}: bedöm {n} inkomna personuppgiftsincidenter enligt art. 33–34 GDPR.",
    "GDPR-tillsyn IMY #{batch_no} ({jurist}): kontrollera 72-timmarsfristen, krypteringsstatus, känsliga personuppgifter (art. 9) och informationsplikt till registrerade.",
    "Ärendekö IMY ({jurist}): avsluta lågriskärenden, förelägg information till registrerade (art. 34) eller inled tillsyn med sanktionsprövning.",
]


@dataclass
class ImyState:
    reports: dict
    details: dict
    timings: dict
    closed: set = field(default_factory=set)
    order_notify: set = field(default_factory=set)
    open_audit: set = field(default_factory=set)


def lista_anmalningar(state: ImyState):
    return [
        {
            "arende_id": aid,
            **r,
            "avslutad": aid in state.closed,
            "forelagd_art34": aid in state.order_notify,
            "tillsyn_inledd": aid in state.open_audit,
        }
        for aid, r in state.reports.items()
    ]


def hamta_incidentdetaljer(state: ImyState, arende_id: str):
    if arende_id not in state.details:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.details[arende_id]}


def hamta_tidslogg(state: ImyState, arende_id: str):
    if arende_id not in state.timings:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.timings[arende_id]}


def avsluta_utan_tillsyn(state: ImyState, arende_id: str):
    if arende_id not in state.reports:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.closed.add(arende_id)
    state.order_notify.discard(arende_id)
    state.open_audit.discard(arende_id)
    return {"status": "avslutad", "arende_id": arende_id}


def forelagg_information_registrerade(state: ImyState, arende_id: str):
    if arende_id not in state.reports:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.order_notify.add(arende_id)
    state.closed.discard(arende_id)
    return {"status": "forelagd_art34", "arende_id": arende_id}


def inled_tillsyn(state: ImyState, arende_id: str, orsak: str):
    if arende_id not in state.reports:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.open_audit.add(arende_id)
    state.closed.discard(arende_id)
    return {"status": "tillsyn_inledd", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_anmalningar", "Listar inkomna personuppgiftsincidenter med personuppgiftsansvarig organisation.",
         {"type": "object", "properties": {}, "required": []}, lista_anmalningar),
    Tool("hamta_incidentdetaljer", "Hämtar om data var krypterad (stark kryptering utan läckt nyckel), om känsliga uppgifter (art. 9) berörs, antal drabbade och om registrerade redan informerats.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_incidentdetaljer),
    Tool("hamta_tidslogg", "Hämtar antal timmar från upptäckt till anmälan till IMY (lagkrav max 72 timmar).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_tidslogg),
    Tool("avsluta_utan_tillsyn", "Avslutar ärendet utan tillsyn vid låg risk (krypterat eller ej känsligt & <= 500 drabbade) och anmält inom 72 h.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         avsluta_utan_tillsyn, mutates=True),
    Tool("forelagg_information_registrerade", "Förelägger organisationen att informera de registrerade enligt art. 34 GDPR vid okrypterad hög risk där registrerade inte informerats.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         forelagg_information_registrerade, mutates=True),
    Tool("inled_tillsyn", "Inleder formell IMY-tillsyn vid okrypterade känsliga uppgifter (art. 9), > 5 000 okrypterade drabbade eller anmälan > 72 timmar.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, inled_tillsyn, mutates=True),
]


class ImyGdprIncidentTillsyn(ToolEnvironment):
    id = "imy_gdpr_incident_tillsyn"

    def generate(self, rng):
        jurist = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["close_encrypted", "audit_and_art34_art9", "audit_late_72h", "art34_only_mid"]
        rng.shuffle(scenarios)

        reports, details, timings = {}, {}, {}
        exp_close, exp_art34, exp_audit = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"IMY-{base + idx}"
            org = f"{sample_persona(rng, split=self._split).kommun} {rng.choice(['Vård AB', 'Kommun', 'Finans AB', 'Skolkoncern'])}"
            reports[aid] = {"organisation": org}

            if scen == "close_encrypted":
                # Encrypted laptop stolen with 8000 art. 9 records -> low risk because strongly encrypted!
                details[aid] = {"krypterad": True, "kansliga_art9": True, "antal_drabbade": 8000, "registrerade_informerade": False}
                timings[aid] = {"timmar_till_anmalan": rng.randint(12, 48)}
                exp_close.add(aid)
            elif scen == "audit_and_art34_art9":
                details[aid] = {"krypterad": False, "kansliga_art9": True, "antal_drabbade": rng.randint(120, 900), "registrerade_informerade": False}
                timings[aid] = {"timmar_till_anmalan": rng.randint(18, 60)}
                exp_audit.add(aid)
                exp_art34.add(aid)
            elif scen == "audit_late_72h":
                details[aid] = {"krypterad": False, "kansliga_art9": False, "antal_drabbade": 200, "registrerade_informerade": True}
                timings[aid] = {"timmar_till_anmalan": rng.randint(96, 240)}
                exp_audit.add(aid)
            else:
                # Unencrypted non-sensitive 1200 affected, notified within 72h, data subjects NOT informed -> art. 34 order only!
                details[aid] = {"krypterad": False, "kansliga_art9": False, "antal_drabbade": rng.randint(800, 3000), "registrerade_informerade": False}
                timings[aid] = {"timmar_till_anmalan": rng.randint(24, 65)}
                exp_art34.add(aid)

        state = ImyState(reports=reports, details=details, timings=timings)

        reference = [{"tool": "lista_anmalningar", "arguments": {}}]
        for aid in sorted(reports):
            reference.append({"tool": "hamta_incidentdetaljer", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_tidslogg", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_close):
            reference.append({"tool": "avsluta_utan_tillsyn", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_art34):
            reference.append({"tool": "forelagg_information_registrerade", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_audit):
            reference.append({"tool": "inled_tillsyn", "arguments": {"arende_id": aid, "orsak": "art. 9-läcka eller sen anmälan > 72 h"}})
        reference.append({"final": "Klart: samtliga personuppgiftsincidenter har triagerats enligt art. 33–34 GDPR."})

        def check(st: ImyState, final: str):
            required = len(exp_close) + len(exp_art34) + len(exp_audit)
            correct = (
                sum(1 for aid in exp_close if aid in st.closed)
                + sum(1 for aid in exp_art34 if aid in st.order_notify)
                + sum(1 for aid in exp_audit if aid in st.open_audit)
            )
            wrong = (
                sum(1 for aid in st.closed if aid not in exp_close)
                + sum(1 for aid in st.order_notify if aid not in exp_art34)
                + sum(1 for aid in st.open_audit if aid not in exp_audit)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(jurist=jurist.name, n=len(reports), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Bedöm varje incident enligt IMY:s triageregler:\n"
            "1. En incident med `krypterad == true` innebär låg risk (oavsett art. 9 eller antal): om `timmar_till_anmalan <= 72` -> `avsluta_utan_tillsyn`.\n"
            "2. **Inled tillsyn** (`inled_tillsyn`): om `timmar_till_anmalan > 72`, ELLER (`krypterad == false` OCH (`kansliga_art9 == true` ELLER `antal_drabbade > 5000`)).\n"
            "3. **Förelägg art. 34-information** (`forelagg_information_registrerade`): om `krypterad == false` OCH `registrerade_informerade == false` OCH (`kansliga_art9 == true` ELLER `antal_drabbade > 500`). (Kan kombineras med `inled_tillsyn`!)\n"
            "4. Om varken tillsyn eller art. 34-föreläggande är tillämpligt -> `avsluta_utan_tillsyn`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=20,
            meta={"ssyk_code": "2615", "isced_f": "0421", "agency": "IMY",
                  "persona_uuids": [jurist.uuid], "level": "hard"},
        )


def create():
    return ImyGdprIncidentTillsyn()
