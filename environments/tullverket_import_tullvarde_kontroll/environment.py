"""Tullverket: importdeklaration, tullvärde (CIF), ursprungsintyg och importmoms (SSYK 3351, ISCED-F 0421).

Authentic Swedish government agency workflow (Tullverket):
Cross-references non-EU import declarations (`lista_deklarationer`) against:
- TARIC tariff & restriction table (`hamta_taric_sats`)
- Freight & insurance invoice (`hamta_fraktfaktura` -> CIF customs value = varuvärde + frakt + försäkring)
- Preferential origin certificate EUR.1 (`hamta_ursprungsintyg` -> 0 % duty when valid!)
Computes exact duty (`tull_kr`) and 25% Swedish import VAT (`moms_kr = round(0.25 * (cif + tull_kr))`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Importkontroll Tullverket ({kommun}, {lan}), tullinspektör {officer}, bunt #{batch_no}: granska {n} tredjelandsdeklarationer mot TARIC, fraktfaktura och ursprungsintyg.",
    "Tullklarering #{batch_no} (Tullverket, {officer}): fastställ tullvärde (CIF), tullavgift och 25 % importmoms, begär ursprungsintyg eller beslagta restriktionsvara.",
    "Kontrollista Tullverket ({officer}, {kommun}): verifiera EUR.1-preferens, restriktioner och korrekt tull- och momsberäkning.",
]


@dataclass
class TullState:
    decls: dict
    taric: dict
    freight: dict
    origin: dict
    assessed: dict = field(default_factory=dict)         # arende_id -> (tull_kr, moms_kr)
    cert_req: set = field(default_factory=set)
    seized: set = field(default_factory=set)


def lista_deklarationer(state: TullState):
    return [
        {
            "arende_id": aid,
            **d,
            "faststallt": state.assessed.get(aid),
            "intyg_begart": aid in state.cert_req,
            "beslagtagen": aid in state.seized,
        }
        for aid, d in state.decls.items()
    ]


def hamta_taric_sats(state: TullState, varukod: str):
    if varukod not in state.taric:
        raise ToolError(f"okänd varukod: {varukod}")
    return {"varukod": varukod, **state.taric[varukod]}


def hamta_fraktfaktura(state: TullState, arende_id: str):
    if arende_id not in state.freight:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.freight[arende_id]}


def hamta_ursprungsintyg(state: TullState, arende_id: str):
    if arende_id not in state.origin:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.origin[arende_id]}


def faststall_tull_och_moms(state: TullState, arende_id: str, tull_kr: int, moms_kr: int):
    if arende_id not in state.decls:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.assessed[arende_id] = (int(tull_kr), int(moms_kr))
    state.cert_req.discard(arende_id)
    state.seized.discard(arende_id)
    return {"status": "faststalld", "arende_id": arende_id, "tull_kr": int(tull_kr), "moms_kr": int(moms_kr)}


def begar_ursprungsintyg(state: TullState, arende_id: str):
    if arende_id not in state.decls:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.cert_req.add(arende_id)
    state.assessed.pop(arende_id, None)
    state.seized.discard(arende_id)
    return {"status": "intyg_begart", "arende_id": arende_id}


def beslagta_restriktionsvara(state: TullState, arende_id: str, orsak: str):
    if arende_id not in state.decls:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.seized.add(arende_id)
    state.assessed.pop(arende_id, None)
    state.cert_req.discard(arende_id)
    return {"status": "beslagtagen", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_deklarationer", "Listar inkomna importdeklarationer med varukod, varuvärde (kr) och om importören yrkar tullfrihet via frihandelsavtal.",
         {"type": "object", "properties": {}, "required": []}, lista_deklarationer),
    Tool("hamta_taric_sats", "Hämtar ordinarie tullsats (%) och om varukoden är importrestriktion/tillståndspliktig.",
         {"type": "object", "properties": {"varukod": {"type": "string"}}, "required": ["varukod"]}, hamta_taric_sats),
    Tool("hamta_fraktfaktura", "Hämtar frakt- och försäkringskostnad till EU:s gräns (kr) som ingår i tullvärdet (CIF).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_fraktfaktura),
    Tool("hamta_ursprungsintyg", "Kontrollerar om giltigt EUR.1-ursprungsintyg och ev. importtillstånd är bifogat.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_ursprungsintyg),
    Tool("faststall_tull_och_moms", "Fastställer tull (kr) och 25 % svensk importmoms (`round(0.25 * (cif + tull))`).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "tull_kr": {"type": "integer"}, "moms_kr": {"type": "integer"}},
          "required": ["arende_id", "tull_kr", "moms_kr"]}, faststall_tull_och_moms, mutates=True),
    Tool("begar_ursprungsintyg", "Pausar klareringen och begär giltigt EUR.1-intyg när importören yrkar tullfrihet men intyg saknas.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         begar_ursprungsintyg, mutates=True),
    Tool("beslagta_restriktionsvara", "Stoppar och beslagtar tillståndspliktig restriktionsvara som saknar importtillstånd.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, beslagta_restriktionsvara, mutates=True),
]


class TullverketImportTullvardeKontroll(ToolEnvironment):
    id = "tullverket_import_tullvarde_kontroll"

    def generate(self, rng):
        officer = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        taric = {
            "6203.42": {"tullsats_pct": 12.0, "restriktionsvara": False},
            "8517.13": {"tullsats_pct": 5.0, "restriktionsvara": False},
            "9303.20": {"tullsats_pct": 3.2, "restriktionsvara": True},
        }

        scenarios = ["normal_duty", "fta_zero_duty", "missing_eur1", "seize_restricted"]
        rng.shuffle(scenarios)

        decls, freight, origin = {}, {}, {}
        exp_ass, exp_cert, exp_seize = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"TV-{base + idx}"
            val = rng.randrange(40000, 120000, 5000)
            fr = rng.randrange(4000, 12000, 1000)
            ins = rng.randrange(500, 2000, 500)
            cif = val + fr + ins

            if scen == "normal_duty":
                decls[aid] = {"varukod": "6203.42", "varuvarde_kr": val, "yrkar_frihandel": False}
                freight[aid] = {"frakt_kr": fr, "forsakring_kr": ins}
                origin[aid] = {"eur1_giltigt": False, "importtillstand": False}
                tull = round(cif * 0.12)
                moms = round(0.25 * (cif + tull))
                exp_ass[aid] = (tull, moms)
            elif scen == "fta_zero_duty":
                decls[aid] = {"varukod": "8517.13", "varuvarde_kr": val, "yrkar_frihandel": True}
                freight[aid] = {"frakt_kr": fr, "forsakring_kr": ins}
                origin[aid] = {"eur1_giltigt": True, "importtillstand": False}
                tull = 0
                moms = round(0.25 * cif)
                exp_ass[aid] = (tull, moms)
            elif scen == "missing_eur1":
                decls[aid] = {"varukod": "6203.42", "varuvarde_kr": val, "yrkar_frihandel": True}
                freight[aid] = {"frakt_kr": fr, "forsakring_kr": ins}
                origin[aid] = {"eur1_giltigt": False, "importtillstand": False}
                exp_cert.add(aid)
            else:
                decls[aid] = {"varukod": "9303.20", "varuvarde_kr": val, "yrkar_frihandel": False}
                freight[aid] = {"frakt_kr": fr, "forsakring_kr": ins}
                origin[aid] = {"eur1_giltigt": False, "importtillstand": False}
                exp_seize.add(aid)

        state = TullState(decls=decls, taric=taric, freight=freight, origin=origin)

        reference = [{"tool": "lista_deklarationer", "arguments": {}}]
        for vk in sorted({d["varukod"] for d in decls.values()}):
            reference.append({"tool": "hamta_taric_sats", "arguments": {"varukod": vk}})
        for aid in sorted(decls):
            reference.append({"tool": "hamta_fraktfaktura", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_ursprungsintyg", "arguments": {"arende_id": aid}})
        for aid, (t, m) in sorted(exp_ass.items()):
            reference.append({"tool": "faststall_tull_och_moms", "arguments": {"arende_id": aid, "tull_kr": t, "moms_kr": m}})
        for aid in sorted(exp_cert):
            reference.append({"tool": "begar_ursprungsintyg", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_seize):
            reference.append({"tool": "beslagta_restriktionsvara", "arguments": {"arende_id": aid, "orsak": "saknar importtillstånd för restriktionsvara"}})
        reference.append({"final": "Klart: alla importdeklarationer har kontrollerats, tullberäknats eller stoppats."})

        def check(st: TullState, final: str):
            required = len(exp_ass) + len(exp_cert) + len(exp_seize)
            correct = (
                sum(1 for aid, v in exp_ass.items() if st.assessed.get(aid) == v)
                + sum(1 for aid in exp_cert if aid in st.cert_req)
                + sum(1 for aid in exp_seize if aid in st.seized)
            )
            wrong = (
                sum(1 for aid, v in st.assessed.items() if exp_ass.get(aid) != v)
                + sum(1 for aid in st.cert_req if aid not in exp_cert)
                + sum(1 for aid in st.seized if aid not in exp_seize)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=officer.kommun, lan=officer.lan, officer=officer.name, n=len(decls), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Kontrollera varje importdeklaration i följande prioritetsordning:\n"
            "1. **Beslag** (`beslagta_restriktionsvara`): om `restriktionsvara == true` OCH `importtillstand == false`.\n"
            "2. **Begär ursprungsintyg** (`begar_ursprungsintyg`): om `yrkar_frihandel == true` OCH `eur1_giltigt == false`.\n"
            "3. **Fastställ tull och moms** (`faststall_tull_och_moms`): `cif = varuvarde_kr + frakt_kr + forsakring_kr`. Om `yrkar_frihandel == true` och `eur1_giltigt == true` är `tull_kr = 0`, annars `round(cif × tullsats_pct / 100)`. Beräkna `moms_kr = round(0.25 × (cif + tull_kr))`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3351", "isced_f": "0421", "agency": "Tullverket",
                  "persona_uuids": [officer.uuid], "level": "hard"},
        )


def create():
    return TullverketImportTullvardeKontroll()
