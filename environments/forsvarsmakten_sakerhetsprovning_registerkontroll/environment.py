"""Försvarsmakten / Säkerhetsskydd: säkerhetsprövning (Säkerhetsskyddslagen), säkerhetsklass och registerkontroll (SSYK 3359, ISCED-F 1032).

Authentic Swedish Armed Forces / Security-Protection (Säkerhetsskyddslagen 2018:585) vetting workflow:
- Lists security-clearance candidates (`lista_sakerhetsprovningar`)
- Fetches security-interview & loyalty assessment (`hamta_provningsintervju`: intervju_genomford, ekonomisk_sarbarhet)
- Fetches Säpo register-control result (`hamta_registerkontroll`: sapo_erinran: bool, svenskt_medborgarskap: bool — required for klass 1–2!)
- Actions: `godkann_sakerhetsprovning`, `komplettera_intervju`, `avsla_sakerhetsprovning`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Säkerhetsskyddsbunt #{batch_no}, Försvarsmakten ({kommun}, {lan}), säkerhetsskyddshandläggare {clerk}: pröva {n} säkerhetsprövningar enligt 3 kap. säkerhetsskyddslagen.",
    "Säkerhetsprövning #{batch_no} ({clerk}): kontrollera medborgarskapskrav för säkerhetsklass 1–2, säkerhetsprövningsintervju och Säpos registerkontroll.",
    "Prövningslista Säkerhetsskydd ({clerk}, {kommun}): godkänn pålitliga kandidater, begär kompletterande intervju eller avslå vid sårbarhet/erinran.",
]


@dataclass
class FmState:
    cands: dict
    interviews: dict
    sapo: dict
    approved: set = field(default_factory=set)
    comp_int: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_sakerhetsprovningar(state: FmState):
    return [
        {
            "sak_id": sid,
            **c,
            "godkand": sid in state.approved,
            "komplettera_intervju": sid in state.comp_int,
            "avslag": sid in state.denied,
        }
        for sid, c in state.cands.items()
    ]


def hamta_provningsintervju(state: FmState, sak_id: str):
    if sak_id not in state.interviews:
        raise ToolError(f"okänt sak_id: {sak_id}")
    return {"sak_id": sak_id, **state.interviews[sak_id]}


def hamta_registerkontroll(state: FmState, sak_id: str):
    if sak_id not in state.sapo:
        raise ToolError(f"okänt sak_id: {sak_id}")
    return {"sak_id": sak_id, **state.sapo[sak_id]}


def godkann_sakerhetsprovning(state: FmState, sak_id: str):
    if sak_id not in state.cands:
        raise ToolError(f"okänt sak_id: {sak_id}")
    state.approved.add(sak_id)
    state.comp_int.discard(sak_id)
    state.denied.discard(sak_id)
    return {"status": "godkand", "sak_id": sak_id}


def komplettera_intervju(state: FmState, sak_id: str):
    if sak_id not in state.cands:
        raise ToolError(f"okänt sak_id: {sak_id}")
    state.comp_int.add(sak_id)
    state.approved.discard(sak_id)
    state.denied.discard(sak_id)
    return {"status": "komplettera_intervju", "sak_id": sak_id}


def avsla_sakerhetsprovning(state: FmState, sak_id: str, orsak: str):
    if sak_id not in state.cands:
        raise ToolError(f"okänt sak_id: {sak_id}")
    state.denied.add(sak_id)
    state.approved.discard(sak_id)
    state.comp_int.discard(sak_id)
    return {"status": "avslag", "sak_id": sak_id, "orsak": orsak}


TOOLS = [
    Tool("lista_sakerhetsprovningar", "Listar säkerhetsprövningar med sak_id, kandidat och säkerhetsklass (1, 2 eller 3).",
         {"type": "object", "properties": {}, "required": []}, lista_sakerhetsprovningar),
    Tool("hamta_provningsintervju", "Hämtar intervju_genomford (bool) och om allvarlig påtrycknings-/ekonomisk sårbarhet framkommit (sarbarhet_bedomd: bool).",
         {"type": "object", "properties": {"sak_id": {"type": "string"}}, "required": ["sak_id"]}, hamta_provningsintervju),
    Tool("hamta_registerkontroll", "Hämtar Säpos registerkontroll (sapo_erinran: bool) och svenskt_medborgarskap (bool; krav för statlig säkerhetsklass 1–2).",
         {"type": "object", "properties": {"sak_id": {"type": "string"}}, "required": ["sak_id"]}, hamta_registerkontroll),
    Tool("godkann_sakerhetsprovning", "Godkänner säkerhetsprövningen för placering i säkerhetsklassad befattning.",
         {"type": "object", "properties": {"sak_id": {"type": "string"}}, "required": ["sak_id"]}, godkann_sakerhetsprovning, mutates=True),
    Tool("komplettera_intervju", "Pausar och bokar saknad säkerhetsprövningsintervju innan beslut.",
         {"type": "object", "properties": {"sak_id": {"type": "string"}}, "required": ["sak_id"]}, komplettera_intervju, mutates=True),
    Tool("avsla_sakerhetsprovning", "Avslår säkerhetsprövning vid Säpo-erinran, allvarlig sårbarhet eller saknat svenskt medborgarskap i klass 1–2.",
         {"type": "object", "properties": {"sak_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["sak_id", "orsak"]}, avsla_sakerhetsprovning, mutates=True),
]


class ForsvarsmaktenSakerhetsprovningRegisterkontroll(ToolEnvironment):
    id = "forsvarsmakten_sakerhetsprovning_registerkontroll"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["approve_klass2", "approve_klass3_non_citizen", "missing_interview", "deny_sapo_or_cit"]
        rng.shuffle(scenarios)

        cands, interviews, sapo = {}, {}, {}
        exp_app, exp_cmp, exp_den = set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            sid = f"SAK-{base + idx}"
            cand = sample_persona(rng, split=self._split)
            uuids.append(cand.uuid)

            if scen == "approve_klass2":
                cands[sid] = {"kandidat": cand.name, "sakerhetsklass": rng.choice([1, 2])}
                interviews[sid] = {"intervju_genomford": True, "sarbarhet_bedomd": False}
                sapo[sid] = {"sapo_erinran": False, "svenskt_medborgarskap": True}
                exp_app.add(sid)
            elif scen == "approve_klass3_non_citizen":
                # Klass 3 does NOT require Swedish citizenship!
                cands[sid] = {"kandidat": cand.name, "sakerhetsklass": 3}
                interviews[sid] = {"intervju_genomford": True, "sarbarhet_bedomd": False}
                sapo[sid] = {"sapo_erinran": False, "svenskt_medborgarskap": False}
                exp_app.add(sid)
            elif scen == "missing_interview":
                cands[sid] = {"kandidat": cand.name, "sakerhetsklass": 2}
                interviews[sid] = {"intervju_genomford": False, "sarbarhet_bedomd": False}
                sapo[sid] = {"sapo_erinran": False, "svenskt_medborgarskap": True}
                exp_cmp.add(sid)
            else:
                if rng.random() < 0.5:
                    cands[sid] = {"kandidat": cand.name, "sakerhetsklass": 2}
                    interviews[sid] = {"intervju_genomford": True, "sarbarhet_bedomd": False}
                    sapo[sid] = {"sapo_erinran": False, "svenskt_medborgarskap": False}
                else:
                    cands[sid] = {"kandidat": cand.name, "sakerhetsklass": 3}
                    interviews[sid] = {"intervju_genomford": True, "sarbarhet_bedomd": False}
                    sapo[sid] = {"sapo_erinran": True, "svenskt_medborgarskap": True}
                exp_den.add(sid)

        state = FmState(cands=cands, interviews=interviews, sapo=sapo)

        reference = [{"tool": "lista_sakerhetsprovningar", "arguments": {}}]
        for sid in sorted(cands):
            reference.append({"tool": "hamta_provningsintervju", "arguments": {"sak_id": sid}})
            reference.append({"tool": "hamta_registerkontroll", "arguments": {"sak_id": sid}})
        for sid in sorted(exp_den):
            reference.append({"tool": "avsla_sakerhetsprovning", "arguments": {"sak_id": sid, "orsak": "Säpo-erinran, sårbarhet eller medborgarskapskrav i klass 1–2"}})
        for sid in sorted(exp_cmp):
            reference.append({"tool": "komplettera_intervju", "arguments": {"sak_id": sid}})
        for sid in sorted(exp_app):
            reference.append({"tool": "godkann_sakerhetsprovning", "arguments": {"sak_id": sid}})
        reference.append({"final": "Klart: samtliga säkerhetsprövningar har handlagts enligt säkerhetsskyddslagen."})

        def check(st: FmState, final: str):
            required = len(exp_app) + len(exp_cmp) + len(exp_den)
            correct = (
                sum(1 for s in exp_app if s in st.approved)
                + sum(1 for s in exp_cmp if s in st.comp_int)
                + sum(1 for s in exp_den if s in st.denied)
            )
            wrong = (
                sum(1 for s in st.approved if s not in exp_app)
                + sum(1 for s in st.comp_int if s not in exp_cmp)
                + sum(1 for s in st.denied if s not in exp_den)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cands), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje säkerhetsprövning i strikt prioritetsordning:\n"
            "1. **Avslag** (`avsla_sakerhetsprovning`): om `sapo_erinran == true`, `sarbarhet_bedomd == true` ELLER (`sakerhetsklass` är 1 eller 2 och `svenskt_medborgarskap == false`).\n"
            "2. **Komplettera intervju** (`komplettera_intervju`): om `intervju_genomford == false`.\n"
            "3. **Godkänn** (`godkann_sakerhetsprovning`): för övriga kandidater (i klass 3 krävs ej svenskt medborgarskap).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3359", "isced_f": "1032", "agency": "Försvarsmakten",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return ForsvarsmaktenSakerhetsprovningRegisterkontroll()
