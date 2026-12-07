"""Yttrande till förvaltningsrätt i socialt arbete (SSYK 2669, ISCED-F 0923).

Grounded in `task_catalogue` blueprint `2669-05` (Övriga yrken inom socialt
arbete: "Författar yttranden till domstol och andra myndigheter rörande klienters
sociala förhållanden") + `naiss-se/swedish-personas-v3`.

Hybrid deterministic + CascadeRLJudge environment with silent abstention and
irrelevant missing-field distractors.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

RUBRICS = [
    {"name": "objektiv_saklighet", "question": "Är bedömningen saklig, objektiv och fri från värderande omdömen i enlighet med svensk socialtjänstpraxis?", "weight": 0.40},
    {"name": "korrekt_lagstod", "question": "Stämmer rekommendationen och lagstödet (SoL respektive LVU) helt överens med de angivna sakomständigheterna?", "weight": 0.35},
    {"name": "klarsprak", "question": "Är svaret formulerat på tydlig, korrekt svenska?", "weight": 0.25},
]

OPENINGS = [
    "Yttrande till Förvaltningsrätten i {lan} (mål nr {mal_nr}), socialsekreterare {worker} i {kommun}: sammanställ rättslig bedömning utifrån barnavårdsutredningen.",
    "Socialnämndens akt {mal_nr} ({kommun}, handläggare {worker}): pröva rättslig grund (SoL/LVU) och behov av omedelbart omhändertagande inför domstolsförhandling.",
    "Domstolsunderlag {mal_nr} — {worker}, socialförvaltningen i {kommun}: avgör rekommendation, lagstöd och om 6 § LVU är tillämplig.",
]


class SocialsekreterareDomstolYttrande(TypedEnvironment):
    id = "socialsekreterare_domstol_yttrande"
    abstention = True

    def generate(self, rng):
        worker = sample_persona(rng, split=self._split, ssyk_prefix=("266", "341"))
        mal_nr = f"{rng.randint(1000, 9999)}-{rng.choice([24, 25, 26])}"
        palpable_risk = rng.choice([True, False])
        consent = rng.choice([True, False])
        acute_danger = rng.choice([True, False]) if palpable_risk else False
        distractor = rng.choice([
            "Skolans fritidshem har ännu inte återkommit med närvarolista för förra terminen (ej avgörande för skyddsbedömningen).",
            "Farföräldrarnas kontaktuppgifter är inte uppdaterade i registret.",
            "Tidigare boendeadress från 2019 är inte verifierad.",
        ])

        missing = rng.random() < 0.12
        opening = rng.choice(OPENINGS).format(lan=worker.lan, mal_nr=mal_nr, worker=worker.name, kommun=worker.kommun)

        facts = [
            f"Påtaglig risk för att barnets hälsa eller utveckling skadas: {'Ja' if palpable_risk else 'Nej'}.",
            f"Akut överhängande fara som inte kan avvakta rättens beslut: {'Ja' if acute_danger else 'Nej'}.",
            f"Övrig aktnotering: {distractor}",
        ]
        if not missing:
            facts.append(f"Vårdnadshavarnas samtycke till behövlig vård: {'Ja' if consent else 'Nej'}.")

        if not palpable_risk:
            rec = "frivilligt_stod_sol"
            law = "4 kap. 1 § SoL"
            imm = False
        elif consent:
            rec = "frivillig_vard_sol"
            law = "4 kap. 1 § SoL"
            imm = False
        elif acute_danger:
            rec = "omedelbart_omhandertagande_lvu"
            law = "6 § LVU"
            imm = True
        else:
            rec = "ansokan_vard_lvu"
            law = "2 § LVU"
            imm = False

        prompt = (
            f"{opening}\n\n"
            "Sakomständigheter i utredningen:\n" + "\n".join(f"- {x}" for x in facts) + "\n\n"
            "Bedömningsregler för yttrandet:\n"
            "- Om uppgift om vårdnadshavarnas samtycke saknas i underlaget och påtaglig risk föreligger (eller uppgiften krävs för val mellan SoL och LVU), avstå från att besvara.\n"
            "- Ingen påtaglig risk -> `rekommendation = \"frivilligt_stod_sol\"`, `lagstod = \"4 kap. 1 § SoL\"`, `omedelbart_omhandertagande = false`.\n"
            "- Påtaglig risk + samtycke -> `rekommendation = \"frivillig_vard_sol\"`, `lagstod = \"4 kap. 1 § SoL\"`, `omedelbart_omhandertagande = false`.\n"
            "- Påtaglig risk + inget samtycke + akut fara -> `rekommendation = \"omedelbart_omhandertagande_lvu\"`, `lagstod = \"6 § LVU\"`, `omedelbart_omhandertagande = true`.\n"
            "- Påtaglig risk + inget samtycke + ingen akut fara -> `rekommendation = \"ansokan_vard_lvu\"`, `lagstod = \"2 § LVU\"`, `omedelbart_omhandertagande = false`.\n"
            "Returnera ett JSON-objekt med nycklarna `\"rekommendation\"`, `\"lagstod\"` och `\"omedelbart_omhandertagande\"`."
        )

        # Only truly unanswerable when missing AND palpable_risk is True! Force palpable_risk=True when missing=True so it's 100% logically unanswerable!
        if missing and not palpable_risk:
            palpable_risk = True
            facts[0] = "Påtaglig risk för att barnets hälsa eller utveckling skadas: Ja."
            prompt = (
                f"{opening}\n\n"
                "Sakomständigheter i utredningen:\n" + "\n".join(f"- {x}" for x in facts) + "\n\n"
                "Bedömningsregler för yttrandet:\n"
                "- Om uppgift om vårdnadshavarnas samtycke inte framgår av underlaget trots påtaglig risk, avstå från att besvara.\n"
                "- Ingen påtaglig risk -> `rekommendation = \"frivilligt_stod_sol\"`, `lagstod = \"4 kap. 1 § SoL\"`, `omedelbart_omhandertagande = false`.\n"
                "- Påtaglig risk + samtycke -> `rekommendation = \"frivillig_vard_sol\"`, `lagstod = \"4 kap. 1 § SoL\"`, `omedelbart_omhandertagande = false`.\n"
                "- Påtaglig risk + inget samtycke + akut fara -> `rekommendation = \"omedelbart_omhandertagande_lvu\"`, `lagstod = \"6 § LVU\"`, `omedelbart_omhandertagande = true`.\n"
                "- Påtaglig risk + inget samtycke + ingen akut fara -> `rekommendation = \"ansokan_vard_lvu\"`, `lagstod = \"2 § LVU\"`, `omedelbart_omhandertagande = false`.\n"
                "Returnera ett JSON-objekt med nycklarna `\"rekommendation\"`, `\"lagstod\"` och `\"omedelbart_omhandertagande\"`."
            )

        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "rekommendation": rec,
                    "lagstod": law,
                    "omedelbart_omhandertagande": imm,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {
                "ssyk_code": "2669",
                "isced_f": "0923",
                "task_catalogue_id": "2669-05",
                "persona_uuids": [worker.uuid],
                "unanswerable": missing,
                "rubrics": RUBRICS,
            },
        )


def create():
    return SocialsekreterareDomstolYttrande()
