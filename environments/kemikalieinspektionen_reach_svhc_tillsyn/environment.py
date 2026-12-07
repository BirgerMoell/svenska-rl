"""Kemikalieinspektionen (KemI): REACH/RoHS kemikalietillsyn, SVHC-gränsvärden och säljförbud (SSYK 2113, ISCED-F 0531).

Authentic Swedish Chemicals Agency (Kemikalieinspektionen) product supervision workflow:
- Lists inspected consumer products (`lista_kemikalieprov`)
- Fetches lab chemical assay (`hamta_kemisk_analys`: restricted substance % vs legal limit, SVHC > 0.1%)
- Fetches CLP/SCIP & Swedish SDS compliance (`hamta_markning_scip`)
- Actions: `avsluta_godkand`, `saljforbud_och_atalsanmalan`, `forelaggande_scip_markning`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "KemI-tillsynsbunt #{batch_no}, Kemikalieinspektionen ({kommun}, {lan}), inspektör {clerk}: bedöm {n} labbanalyserade varor enligt REACH och RoHS.",
    "Produkttillsyn #{batch_no} (Kemikalieinspektionen, {clerk}): kontrollera begränsade ämnen (ftalater/bly/kadmium), SVHC > 0,1 % och SCIP-anmälan.",
    "Tillsynslista KemI ({clerk}, {kommun}): avsluta godkända varor, utfärda säljförbud + åtalsanmälan vid förbjudna halter eller förelägg om märkning/SCIP.",
]


@dataclass
class KemiState:
    samples: dict
    assays: dict
    labels: dict
    closed_ok: set = field(default_factory=set)
    sales_ban: set = field(default_factory=set)
    order_label: set = field(default_factory=set)


def lista_kemikalieprov(state: KemiState):
    return [
        {
            "prov_id": pid,
            **s,
            "avslutad_godkand": pid in state.closed_ok,
            "saljforbud": pid in state.sales_ban,
            "forelaggande_markning": pid in state.order_label,
        }
        for pid, s in state.samples.items()
    ]


def hamta_kemisk_analys(state: KemiState, prov_id: str):
    if prov_id not in state.assays:
        raise ToolError(f"okänt prov_id: {prov_id}")
    return {"prov_id": prov_id, **state.assays[prov_id]}


def hamta_markning_scip(state: KemiState, prov_id: str):
    if prov_id not in state.labels:
        raise ToolError(f"okänt prov_id: {prov_id}")
    return {"prov_id": prov_id, **state.labels[prov_id]}


def avsluta_godkand(state: KemiState, prov_id: str):
    if prov_id not in state.samples:
        raise ToolError(f"okänt prov_id: {prov_id}")
    state.closed_ok.add(prov_id)
    state.sales_ban.discard(prov_id)
    state.order_label.discard(prov_id)
    return {"status": "avslutad_godkand", "prov_id": prov_id}


def saljforbud_och_atalsanmalan(state: KemiState, prov_id: str, orsak: str):
    if prov_id not in state.samples:
        raise ToolError(f"okänt prov_id: {prov_id}")
    state.sales_ban.add(prov_id)
    state.closed_ok.discard(prov_id)
    state.order_label.discard(prov_id)
    return {"status": "saljforbud", "prov_id": prov_id, "orsak": orsak}


def forelaggande_scip_markning(state: KemiState, prov_id: str, orsak: str):
    if prov_id not in state.samples:
        raise ToolError(f"okänt prov_id: {prov_id}")
    state.order_label.add(prov_id)
    state.closed_ok.discard(prov_id)
    state.sales_ban.discard(prov_id)
    return {"status": "forelaggande_markning", "prov_id": prov_id, "orsak": orsak}


TOOLS = [
    Tool("lista_kemikalieprov", "Listar provtagna produkter med prov_id, produkt och importör.",
         {"type": "object", "properties": {}, "required": []}, lista_kemikalieprov),
    Tool("hamta_kemisk_analys", "Hämtar uppmätt halt av begränsat ämne (begransat_over_grans: bool) samt om SVHC-ämne > 0,1 viktprocent (svhc_over_01: bool).",
         {"type": "object", "properties": {"prov_id": {"type": "string"}}, "required": ["prov_id"]}, hamta_kemisk_analys),
    Tool("hamta_markning_scip", "Kontrollerar om SCIP-anmälan (scip_anmald: bool) och svensk CLP-märkning (svensk_markning_ok: bool) är i ordning.",
         {"type": "object", "properties": {"prov_id": {"type": "string"}}, "required": ["prov_id"]}, hamta_markning_scip),
    Tool("avsluta_godkand", "Avslutar tillsynsärendet utan åtgärd när inga gränsvärden överskrids och märkning/SCIP är korrekt.",
         {"type": "object", "properties": {"prov_id": {"type": "string"}}, "required": ["prov_id"]}, avsluta_godkand, mutates=True),
    Tool("saljforbud_och_atalsanmalan", "Utfärdar omedelbart säljförbud och åtalsanmälan (29 kap. MB) när begränsat ämne överskrider tillåtet gränsvärde.",
         {"type": "object", "properties": {"prov_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["prov_id", "orsak"]}, saljforbud_och_atalsanmalan, mutates=True),
    Tool("forelaggande_scip_markning", "Förelägger företaget att rätta saknad svensk CLP-märkning eller saknad SCIP-anmälan (vid SVHC > 0,1 %).",
         {"type": "object", "properties": {"prov_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["prov_id", "orsak"]}, forelaggande_scip_markning, mutates=True),
]


class KemikalieinspektionenReachSvhcTillsyn(ToolEnvironment):
    id = "kemikalieinspektionen_reach_svhc_tillsyn"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["clean_close", "restricted_ban", "svhc_missing_scip", "missing_clp_label"]
        rng.shuffle(scenarios)

        samples, assays, labels = {}, {}, {}
        exp_ok, exp_ban, exp_ord = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            pid = f"KEMI-{base + idx}"
            if scen == "clean_close":
                samples[pid] = {"produkt": "Laddkabel USB-C", "importor": f"NordImport {idx} AB"}
                assays[pid] = {"begransat_over_grans": False, "svhc_over_01": False, "amne": "Inget över gräns"}
                labels[pid] = {"scip_anmald": False, "svensk_markning_ok": True}
                exp_ok.add(pid)
            elif scen == "restricted_ban":
                samples[pid] = {"produkt": "Plastleksak mjuk PVC", "importor": f"SveaLek {idx} AB"}
                assays[pid] = {"begransat_over_grans": True, "svhc_over_01": True, "amne": "DEHP 14,2 % (gräns 0,1 %)"}
                labels[pid] = {"scip_anmald": False, "svensk_markning_ok": True}
                exp_ban.add(pid)
            elif scen == "svhc_missing_scip":
                samples[pid] = {"produkt": "Verktygshandtag gummi", "importor": f"KronoBygg {idx} AB"}
                assays[pid] = {"begransat_over_grans": False, "svhc_over_01": True, "amne": "Bly i mässingslegering (SVHC 0,3 %)"}
                labels[pid] = {"scip_anmald": False, "svensk_markning_ok": True}
                exp_ord.add(pid)
            else:
                samples[pid] = {"produkt": "Rengöringsspray badrum", "importor": f"SkandiKem {idx} AB"}
                assays[pid] = {"begransat_over_grans": False, "svhc_over_01": False, "amne": "Godkänd halt"}
                labels[pid] = {"scip_anmald": False, "svensk_markning_ok": False}
                exp_ord.add(pid)

        state = KemiState(samples=samples, assays=assays, labels=labels)

        reference = [{"tool": "lista_kemikalieprov", "arguments": {}}]
        for pid in sorted(samples):
            reference.append({"tool": "hamta_kemisk_analys", "arguments": {"prov_id": pid}})
            reference.append({"tool": "hamta_markning_scip", "arguments": {"prov_id": pid}})
        for pid in sorted(exp_ban):
            reference.append({"tool": "saljforbud_och_atalsanmalan", "arguments": {"prov_id": pid, "orsak": "begränsat ämne över tillåtet gränsvärde"}})
        for pid in sorted(exp_ord):
            reference.append({"tool": "forelaggande_scip_markning", "arguments": {"prov_id": pid, "orsak": "saknad SCIP-anmälan eller svensk CLP-märkning"}})
        for pid in sorted(exp_ok):
            reference.append({"tool": "avsluta_godkand", "arguments": {"prov_id": pid}})
        reference.append({"final": "Klart: samtliga kemikalietillsynsprov är bedömda enligt REACH/RoHS."})

        def check(st: KemiState, final: str):
            required = len(exp_ok) + len(exp_ban) + len(exp_ord)
            correct = (
                sum(1 for p in exp_ok if p in st.closed_ok)
                + sum(1 for p in exp_ban if p in st.sales_ban)
                + sum(1 for p in exp_ord if p in st.order_label)
            )
            wrong = (
                sum(1 for p in st.closed_ok if p not in exp_ok)
                + sum(1 for p in st.sales_ban if p not in exp_ban)
                + sum(1 for p in st.order_label if p not in exp_ord)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(samples), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje produktprov i prioritetsordning:\n"
            "1. **Säljförbud + åtalsanmälan** (`saljforbud_och_atalsanmalan`): om `begransat_over_grans == true`.\n"
            "2. **Föreläggande SCIP/märkning** (`forelaggande_scip_markning`): om (`svhc_over_01 == true` och `scip_anmald == false`) ELLER `svensk_markning_ok == false`.\n"
            "3. **Avsluta godkänd** (`avsluta_godkand`): för övriga produkter.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2113", "isced_f": "0531", "agency": "Kemikalieinspektionen",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return KemikalieinspektionenReachSvhcTillsyn()
