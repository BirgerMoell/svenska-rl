"""Finans-IT / Utvecklare: SIE4-bokföringsfil och Bankgiro OCR (Luhn) felsökning (SSYK 2512, ISCED-F 0613).

Archetype 8 (Swedish Code & Data-Format Engineering):
Inspects authentic Swedish **SIE4** accounting journal entries (`#VER` / `#TRANS`) and
**Bankgiro OCR** reference numbers (Luhn modulo-10 check digit!).
Uses a deterministic verification tool (`kor_formattest`) to find exact defects:
- Unbalanced SIE4 `#VER` entry (sum of `#TRANS` != 0) -> `korrigera_sie4_differens`
- Invalid Luhn check digit on Bankgiro OCR -> `korrigera_ocr_kontrollsiffra`
- Clean SIE4 / OCR record -> `godkann_post`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Integrationstest SIE4/OCR #{batch_no} ({kommun}, {lan}), utvecklare {clerk}: granska {n} svenska ekonomifiler (SIE4-verifikationer och Bankgiro OCR med Luhn-siffra) och rätta felen.",
    "Finans-IT felsökning #{batch_no} ({clerk}): kör formattest, hitta obalanserade SIE4-#VER-poster och trasiga Luhn-kontrollsiffror på OCR-nummer och applicera exakt rättning.",
    "Kod- och datagranskning #{batch_no} ({clerk}, {kommun}): rätta SIE4-differenser, korrigera felaktiga OCR-kontrollsiffror och godkänn felfria poster.",
]


def _luhn_check_digit(body: str) -> str:
    digits = [int(ch) for ch in body]
    total = 0
    for i, d in enumerate(reversed(digits)):
        v = d * 2 if i % 2 == 0 else d
        total += v - 9 if v > 9 else v
    return str((10 - (total % 10)) % 10)


@dataclass
class SieOcrState:
    items: dict
    fixed_sie: dict = field(default_factory=dict)   # post_id -> diff_kr
    fixed_ocr: dict = field(default_factory=dict)   # post_id -> valid_ocr
    approved: set = field(default_factory=set)


def lista_ekonomiposter(state: SieOcrState):
    return [
        {
            "post_id": pid,
            "typ": it["typ"],
            "raw": it["raw"],
            "korrigerad_sie_diff": state.fixed_sie.get(pid),
            "korrigerad_ocr": state.fixed_ocr.get(pid),
            "godkand": pid in state.approved,
        }
        for pid, it in state.items.items()
    ]


def kor_formattest(state: SieOcrState, post_id: str):
    if post_id not in state.items:
        raise ToolError(f"okänt post_id: {post_id}")
    it = state.items[post_id]
    if it["typ"] == "sie4":
        s = sum(it["belopp"])
        return {"post_id": post_id, "typ": "sie4", "summa_trans_kr": s, "balanserad": s == 0, "korrigeringsbelopp_kr": -s}
    ocr = it["ocr"]
    exp_cd = _luhn_check_digit(ocr[:-1])
    ok = (ocr[-1] == exp_cd)
    return {"post_id": post_id, "typ": "ocr", "ocr": ocr, "luhn_giltig": ok, "korrekt_ocr": ocr[:-1] + exp_cd}


def korrigera_sie4_differens(state: SieOcrState, post_id: str, motpost_belopp_kr: int):
    if post_id not in state.items:
        raise ToolError(f"okänt post_id: {post_id}")
    state.fixed_sie[post_id] = int(motpost_belopp_kr)
    state.fixed_ocr.pop(post_id, None)
    state.approved.discard(post_id)
    return {"status": "sie4_korrigerad", "post_id": post_id, "motpost_belopp_kr": int(motpost_belopp_kr)}


def korrigera_ocr_kontrollsiffra(state: SieOcrState, post_id: str, korrekt_ocr: str):
    if post_id not in state.items:
        raise ToolError(f"okänt post_id: {post_id}")
    state.fixed_ocr[post_id] = str(korrekt_ocr)
    state.fixed_sie.pop(post_id, None)
    state.approved.discard(post_id)
    return {"status": "ocr_korrigerad", "post_id": post_id, "korrekt_ocr": str(korrekt_ocr)}


def godkann_post(state: SieOcrState, post_id: str):
    if post_id not in state.items:
        raise ToolError(f"okänt post_id: {post_id}")
    state.approved.add(post_id)
    state.fixed_sie.pop(post_id, None)
    state.fixed_ocr.pop(post_id, None)
    return {"status": "godkand", "post_id": post_id}


TOOLS = [
    Tool("lista_ekonomiposter", "Listar SIE4-verifikationer och Bankgiro OCR-nummer som ska verifieras.",
         {"type": "object", "properties": {}, "required": []}, lista_ekonomiposter),
    Tool("kor_formattest", "Kör SIE4-balanskontroll (#TRANS-summa == 0) eller Bankgiro OCR Luhn-test för en post.",
         {"type": "object", "properties": {"post_id": {"type": "string"}}, "required": ["post_id"]}, kor_formattest),
    Tool("korrigera_sie4_differens", "Lägger till felande motpost (motpost_belopp_kr = -summa_trans_kr) för obalanserad SIE4-verifikation.",
         {"type": "object", "properties": {"post_id": {"type": "string"}, "motpost_belopp_kr": {"type": "integer"}},
          "required": ["post_id", "motpost_belopp_kr"]}, korrigera_sie4_differens, mutates=True),
    Tool("korrigera_ocr_kontrollsiffra", "Ersätter ogiltigt OCR-nummer med korrekt Luhn-verifierat OCR-nummer.",
         {"type": "object", "properties": {"post_id": {"type": "string"}, "korrekt_ocr": {"type": "string"}},
          "required": ["post_id", "korrekt_ocr"]}, korrigera_ocr_kontrollsiffra, mutates=True),
    Tool("godkann_post", "Godkänner helt balanserad SIE4-post eller Luhn-giltigt OCR-nummer.",
         {"type": "object", "properties": {"post_id": {"type": "string"}}, "required": ["post_id"]}, godkann_post, mutates=True),
]


class SvenskKodSie4OchOcrGranskning(ToolEnvironment):
    id = "svensk_kod_sie4_och_ocr_granskning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["sie_ok", "sie_unbalanced", "ocr_ok", "ocr_bad_luhn"]
        rng.shuffle(scenarios)

        items = {}
        exp_sie, exp_ocr, exp_ok = {}, {}, set()

        for idx, scen in enumerate(scenarios, 1):
            pid = f"FIN-{base + idx}"
            if scen == "sie_ok":
                amt = rng.randrange(10000, 50000, 5000)
                moms = round(amt * 0.25)
                tot = amt + moms
                items[pid] = {
                    "typ": "sie4", "belopp": [amt, moms, -tot],
                    "raw": f"#VER A {idx} 20260512 \"Leverantörsfaktura\"\n#TRANS 6540 {{}} {amt}\n#TRANS 2641 {{}} {moms}\n#TRANS 2440 {{}} {-tot}",
                }
                exp_ok.add(pid)
            elif scen == "sie_unbalanced":
                amt = rng.randrange(12000, 40000, 4000)
                moms = round(amt * 0.25)
                wrong_tot = amt + moms - rng.choice([500, 1000, 2000])
                diff = amt + moms - wrong_tot
                items[pid] = {
                    "typ": "sie4", "belopp": [amt, moms, -wrong_tot],
                    "raw": f"#VER A {idx} 20260512 \"Konsultfaktura\"\n#TRANS 6550 {{}} {amt}\n#TRANS 2641 {{}} {moms}\n#TRANS 2440 {{}} {-wrong_tot}",
                }
                exp_sie[pid] = -diff
            elif scen == "ocr_ok":
                body = str(rng.randint(1000000, 9999999))
                ocr = body + _luhn_check_digit(body)
                items[pid] = {"typ": "ocr", "ocr": ocr, "raw": f"Bankgiro OCR: {ocr}"}
                exp_ok.add(pid)
            else:
                body = str(rng.randint(1000000, 9999999))
                good_cd = _luhn_check_digit(body)
                bad_cd = str((int(good_cd) + 3) % 10)
                items[pid] = {"typ": "ocr", "ocr": body + bad_cd, "raw": f"Bankgiro OCR: {body + bad_cd}"}
                exp_ocr[pid] = body + good_cd

        state = SieOcrState(items=items)

        reference = [{"tool": "lista_ekonomiposter", "arguments": {}}]
        for pid in sorted(items):
            reference.append({"tool": "kor_formattest", "arguments": {"post_id": pid}})
        for pid, diff in sorted(exp_sie.items()):
            reference.append({"tool": "korrigera_sie4_differens", "arguments": {"post_id": pid, "motpost_belopp_kr": diff}})
        for pid, good in sorted(exp_ocr.items()):
            reference.append({"tool": "korrigera_ocr_kontrollsiffra", "arguments": {"post_id": pid, "korrekt_ocr": good}})
        for pid in sorted(exp_ok):
            reference.append({"tool": "godkann_post", "arguments": {"post_id": pid}})
        reference.append({"final": "Klart: samtliga SIE4- och Bankgiro OCR-poster har testats och korrigerats."})

        def check(st: SieOcrState, final: str):
            required = len(exp_sie) + len(exp_ocr) + len(exp_ok)
            correct = (
                sum(1 for p, d in exp_sie.items() if st.fixed_sie.get(p) == d)
                + sum(1 for p, o in exp_ocr.items() if st.fixed_ocr.get(p) == o)
                + sum(1 for p in exp_ok if p in st.approved)
            )
            wrong = (
                sum(1 for p, d in st.fixed_sie.items() if exp_sie.get(p) != d)
                + sum(1 for p, o in st.fixed_ocr.items() if exp_ocr.get(p) != o)
                + sum(1 for p in st.approved if p not in exp_ok)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(items), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Kör `kor_formattest` på varje post och åtgärda:\n"
            "- Obalanserad SIE4 (`balanserad == false`) -> `korrigera_sie4_differens(motpost_belopp_kr)`.\n"
            "- Ogiltigt OCR (`luhn_giltig == false`) -> `korrigera_ocr_kontrollsiffra(korrekt_ocr)`.\n"
            "- Felfri post -> `godkann_post`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=18,
            meta={"ssyk_code": "2512", "isced_f": "0613", "agency": "Finans-IT",
                  "archetype": "swedish_code_engineering", "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return SvenskKodSie4OchOcrGranskning()
