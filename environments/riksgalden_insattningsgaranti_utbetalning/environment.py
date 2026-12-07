"""Riksgälden: statlig insättningsgaranti (1 050 000 kr tak), kontotyp och utbetalning (SSYK 2413, ISCED-F 0412).

Authentic Swedish National Debt Office (Riksgälden) deposit-guarantee payout workflow:
- Lists depositor claims after bank failure (`lista_garantiarenden`)
- Fetches account breakdown (`hamta_kontosaldon`: inlaning_kr covered up to 1 050 000 kr; fonder_aktier_kr excluded!)
- Checks BankID / identity & AML hold (`hamta_kundkontroll`: id_verifierad: bool)
- Actions: `utbetala_garanti`, `begar_id_kontroll_rg`, `avsla_ej_omfattat`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Insättningsgaranti #{batch_no}, Riksgälden ({kommun}, {lan}), handläggare {clerk}: beräkna och besluta ersättning för {n} sparare (max 1 050 000 kr per person och institut).",
    "Garantigranskning #{batch_no} (Riksgälden, {clerk}): skilj på garanterad inlåning och icke-omfattade fonder/aktier, kontrollera ID och betala ut exakt belopp.",
    "Utbetalningslista Riksgälden ({clerk}, {kommun}): fastställ ersättning enligt lagen (1995:1571) om insättningsgaranti.",
]

CAP_KR = 1050000


@dataclass
class RgState:
    claims: dict
    accounts: dict
    kyc: dict
    paid: dict = field(default_factory=dict)       # rg_id -> kr
    need_id: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_garantiarenden(state: RgState):
    return [
        {
            "rg_id": rid,
            **c,
            "utbetalat_kr": state.paid.get(rid),
            "id_kontroll_begard": rid in state.need_id,
            "avslag_ej_omfattat": rid in state.denied,
        }
        for rid, c in state.claims.items()
    ]


def hamta_kontosaldon(state: RgState, rg_id: str):
    if rg_id not in state.accounts:
        raise ToolError(f"okänt rg_id: {rg_id}")
    return {"rg_id": rg_id, **state.accounts[rg_id]}


def hamta_kundkontroll(state: RgState, rg_id: str):
    if rg_id not in state.kyc:
        raise ToolError(f"okänt rg_id: {rg_id}")
    return {"rg_id": rg_id, **state.kyc[rg_id]}


def utbetala_garanti(state: RgState, rg_id: str, belopp_kr: int):
    if rg_id not in state.claims:
        raise ToolError(f"okänt rg_id: {rg_id}")
    if belopp_kr <= 0 or belopp_kr > CAP_KR:
        raise ToolError("belopp_kr måste ligga mellan 1 och 1 050 000 kr")
    state.paid[rg_id] = int(belopp_kr)
    state.need_id.discard(rg_id)
    state.denied.discard(rg_id)
    return {"status": "utbetalad", "rg_id": rg_id, "belopp_kr": int(belopp_kr)}


def begar_id_kontroll_rg(state: RgState, rg_id: str):
    if rg_id not in state.claims:
        raise ToolError(f"okänt rg_id: {rg_id}")
    state.need_id.add(rg_id)
    state.paid.pop(rg_id, None)
    state.denied.discard(rg_id)
    return {"status": "id_kontroll_begard", "rg_id": rg_id}


def avsla_ej_omfattat(state: RgState, rg_id: str, orsak: str):
    if rg_id not in state.claims:
        raise ToolError(f"okänt rg_id: {rg_id}")
    state.denied.add(rg_id)
    state.paid.pop(rg_id, None)
    state.need_id.discard(rg_id)
    return {"status": "avslag_ej_omfattat", "rg_id": rg_id, "orsak": orsak}


TOOLS = [
    Tool("lista_garantiarenden", "Listar sparare i konkurssatt institut med rg_id och namn.",
         {"type": "object", "properties": {}, "required": []}, lista_garantiarenden),
    Tool("hamta_kontosaldon", "Hämtar spararens totala garanterade inlåning + upplupen ränta (inlaning_kr) samt ej omfattade fonder/aktier (fonder_aktier_kr).",
         {"type": "object", "properties": {"rg_id": {"type": "string"}}, "required": ["rg_id"]}, hamta_kontosaldon),
    Tool("hamta_kundkontroll", "Kontrollerar om spararens identitet är verifierad (id_verifierad: bool).",
         {"type": "object", "properties": {"rg_id": {"type": "string"}}, "required": ["rg_id"]}, hamta_kundkontroll),
    Tool("utbetala_garanti", "Utbetalar garanterat belopp (`min(inlaning_kr, 1050000)` — fonder/aktier ingår EJ).",
         {"type": "object", "properties": {"rg_id": {"type": "string"}, "belopp_kr": {"type": "integer"}},
          "required": ["rg_id", "belopp_kr"]}, utbetala_garanti, mutates=True),
    Tool("begar_id_kontroll_rg", "Pausar utbetalning och begär ID-verifiering när `id_verifierad == false`.",
         {"type": "object", "properties": {"rg_id": {"type": "string"}}, "required": ["rg_id"]}, begar_id_kontroll_rg, mutates=True),
    Tool("avsla_ej_omfattat", "Avslår ersättning när spararen endast har fonder/aktier (`inlaning_kr == 0`).",
         {"type": "object", "properties": {"rg_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["rg_id", "orsak"]}, avsla_ej_omfattat, mutates=True),
]


class RiksgaldenInsattningsgarantiUtbetalning(ToolEnvironment):
    id = "riksgalden_insattningsgaranti_utbetalning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["pay_under_cap", "pay_capped_1050k", "need_id_verify", "deny_funds_only"]
        rng.shuffle(scenarios)

        claims, accounts, kyc = {}, {}, {}
        exp_pay, exp_id, exp_den = {}, set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            rid = f"RG-{base + idx}"
            saver = sample_persona(rng, split=self._split)
            uuids.append(saver.uuid)
            claims[rid] = {"sparare": saver.name}

            if scen == "pay_under_cap":
                inl = rng.randrange(150000, 850000, 50000)
                accounts[rid] = {"inlaning_kr": inl, "fonder_aktier_kr": rng.randrange(100000, 400000, 50000)}
                kyc[rid] = {"id_verifierad": True}
                exp_pay[rid] = inl
            elif scen == "pay_capped_1050k":
                inl = rng.randrange(1200000, 2400000, 100000)
                accounts[rid] = {"inlaning_kr": inl, "fonder_aktier_kr": 200000}
                kyc[rid] = {"id_verifierad": True}
                exp_pay[rid] = CAP_KR
            elif scen == "need_id_verify":
                accounts[rid] = {"inlaning_kr": 450000, "fonder_aktier_kr": 0}
                kyc[rid] = {"id_verifierad": False}
                exp_id.add(rid)
            else:
                accounts[rid] = {"inlaning_kr": 0, "fonder_aktier_kr": rng.randrange(300000, 900000, 100000)}
                kyc[rid] = {"id_verifierad": True}
                exp_den.add(rid)

        state = RgState(claims=claims, accounts=accounts, kyc=kyc)

        reference = [{"tool": "lista_garantiarenden", "arguments": {}}]
        for rid in sorted(claims):
            reference.append({"tool": "hamta_kontosaldon", "arguments": {"rg_id": rid}})
            reference.append({"tool": "hamta_kundkontroll", "arguments": {"rg_id": rid}})
        for rid in sorted(exp_den):
            reference.append({"tool": "avsla_ej_omfattat", "arguments": {"rg_id": rid, "orsak": "endast fonder/aktier (0 kr garanterad inlåning)"}})
        for rid in sorted(exp_id):
            reference.append({"tool": "begar_id_kontroll_rg", "arguments": {"rg_id": rid}})
        for rid, amt in sorted(exp_pay.items()):
            reference.append({"tool": "utbetala_garanti", "arguments": {"rg_id": rid, "belopp_kr": amt}})
        reference.append({"final": "Klart: samtliga insättningsgarantiärenden hos Riksgälden har handlagts."})

        def check(st: RgState, final: str):
            required = len(exp_pay) + len(exp_id) + len(exp_den)
            correct = (
                sum(1 for r, a in exp_pay.items() if st.paid.get(r) == a)
                + sum(1 for r in exp_id if r in st.need_id)
                + sum(1 for r in exp_den if r in st.denied)
            )
            wrong = (
                sum(1 for r, a in st.paid.items() if exp_pay.get(r) != a)
                + sum(1 for r in st.need_id if r not in exp_id)
                + sum(1 for r in st.denied if r not in exp_den)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(claims), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje sparare i strikt prioritetsordning:\n"
            "1. **Avslag ej omfattat** (`avsla_ej_omfattat`): om `inlaning_kr <= 0` (fonder/aktier omfattas inte av insättningsgarantin).\n"
            "2. **Begär ID-kontroll** (`begar_id_kontroll_rg`): om `id_verifierad == false`.\n"
            "3. **Utbetala garanti** (`utbetala_garanti`): `belopp_kr = min(inlaning_kr, 1050000)`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2413", "isced_f": "0412", "agency": "Riksgälden",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return RiksgaldenInsattningsgarantiUtbetalning()
