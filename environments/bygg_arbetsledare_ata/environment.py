"""ÄTA-sammanställning enligt AB04/ABT06 i byggprojekt (SSYK 3121, ISCED-F 0721).

Grounded in `task_catalogue` blueprint `3121-06` (Arbetsledare inom bygg, anläggning och
gruva, 184 SCB personas: "Upprätta och uppdatera dokumentation kring utfört arbete och
avvikelser") + `naiss-se/swedish-personas-v3`.
Computes approved Swedish construction *ÄTA-arbete* (only `skriftligt_godkand == "ja"`
counts; adds contractor markup *entreprenörsarvode* % on each approved item's net cost)
and revised contract sum ex VAT.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

ATA_RULES = """Regler för ÄTA-reglering (AB04 / ABT06):
1. Endast ÄTA-poster med `status == "skriftligt_godkand"` får tas med i regleringen. Poster med `muntlig_ej_bekraftad` eller `avslagen` ger **0,00 kr**.
2. På varje godkänd ÄTA-posts självkostnad läggs angivet **entreprenörsarvode** i procent (avrundat per rad till hela ören, 0,5 öre uppåt).
3. `godkand_ata_total` = summan av alla godkända ÄTA-poster inklusive entreprenörsarvode.
4. `ny_kontraktssumma` = `ursprunglig_kontraktssumma + godkand_ata_total` (exkl. moms).
Returnera ett JSON-objekt med nycklarna `"godkand_ata_total"` och `"ny_kontraktssumma"` (belopp i kronor).
"""

ATA_ITEMS = [
    "ÄTA-01 Extra bergschakt vid grundläggning",
    "ÄTA-02 Ändrad fönstertyp mot innergård",
    "ÄTA-03 Tilläggsbeställning eluttag i förråd",
    "ÄTA-04 Förstärkning av bjälklag",
    "ÄTA-05 Ommålning trapphus i avvikande kulör",
]


class ByggArbetsledareAta(TypedEnvironment):
    id = "bygg_arbetsledare_ata"
    abstention = True

    def generate(self, rng):
        lead = sample_persona(rng, split=self._split, ssyk_prefix=("312", "311", "711"))
        base_contract = rng.randint(15, 65) * 10000000  # 1.5M - 6.5M kr in öre
        markup_pct = rng.choice([8, 10, 12, 15])
        chosen = rng.sample(ATA_ITEMS, k=rng.randint(3, 5))

        ata_total = 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        for i, desc in enumerate(chosen):
            cost = rng.randint(18, 140) * 100000
            st = rng.choices(["skriftligt_godkand", "muntlig_ej_bekraftad", "avslagen"], weights=[5, 3, 2])[0]
            if st == "skriftligt_godkand":
                ata_total += cost + round_half_up(cost * markup_pct, 100)
            c_str = "självkostnad saknas" if i == omitted else fmt.money(cost)
            rows.append(f"| {desc} | {c_str} | `{st}` |")

        new_sum = base_contract + ata_total
        prompt = (
            f"Du arbetar som arbetsledare inom bygg ({lead.name}) i {lead.kommun} ({lead.lan}) "
            "och sammanställer projektets ÄTA-lista exkl. moms.\n\n"
            f"- Ursprunglig kontraktssumma: {fmt.money(base_contract)}\n"
            f"- Avtalat entreprenörsarvode på godkända ÄTA: {markup_pct} %\n\n"
            "| ÄTA-post | Självkostnad exkl. moms | Status |\n|---|---:|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + ATA_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"godkand_ata_total": {"money": ata_total}, "ny_kontraktssumma": {"money": new_sum}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3121", "isced_f": "0721", "task_catalogue_id": "3121-06",
             "persona_uuids": [lead.uuid], "unanswerable": missing},
        )


def create():
    return ByggArbetsledareAta()
