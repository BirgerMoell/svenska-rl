"""Kommunal nyckeltalsanalys på officiell Kolada v3-statistik (SSYK 2422, ISCED-F 0413).

Grounded in live official Swedish municipal statistics from Kolada API v3
(`Källa: Kolada`) + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.open_data import load_open_data
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Kommunal jämförelseanalys ({kommun}, {lan}) — utredare {analyst}: analysera officiell statistik för nyckeltalet {kpi_title} ({kpi_id}).",
    "Underlag till kommunstyrelsen i {kommun} ({analyst}): beräkna trend och jämförelsetal ur Koladas tabell för {kpi_title} ({kpi_id}).",
    "Statistikuppdrag #{ref_no} ({analyst}, {kommun}): sammanställ toppkommun, förändring och genomsnitt för {kpi_title} ({kpi_id}).",
]


class KoladaKommunJamforelseAnalys(TypedEnvironment):
    id = "kolada_kommun_jamforelse_analys"
    abstention = True

    def generate(self, rng):
        data = load_open_data()
        analyst = sample_persona(rng, split=self._split, ssyk_prefix=("242", "241", "212"))
        ref_no = rng.randint(1000, 9999)

        kpi_id = rng.choice(["N00945", "N15428", "N00708", "N01951"])
        kpi_title = data["kolada_kpi_meta"][kpi_id]["title"]
        kpi_vals = data["kolada_values"][kpi_id]
        muni_names = data["municipalities"]

        # Pick 2 years that exist for at least 10 municipalities
        yr_pair = rng.choice([("2021", "2023"), ("2022", "2024"), ("2021", "2024"), ("2022", "2023")])
        y1, y2 = yr_pair
        eligible = [mid for mid, ym in kpi_vals.items() if y1 in ym and y2 in ym]
        if len(eligible) < 5:
            y1, y2 = "2021", "2023"
            eligible = [mid for mid, ym in kpi_vals.items() if y1 in ym and y2 in ym]

        chosen = rng.sample(eligible, 5)
        target_mid = rng.choice(chosen)
        target_name = muni_names[target_mid]

        missing = rng.random() < 0.12

        rows = []
        for mid in chosen:
            name = muni_names[mid]
            v1 = kpi_vals[mid][y1]
            v2 = kpi_vals[mid][y2]
            if missing and mid == target_mid:
                rows.append(f"| {name} | {v1} | — |")
            else:
                rows.append(f"| {name} | {v1} | {v2} |")

        top_mid = max(chosen, key=lambda m: (kpi_vals[m][y2], muni_names[m]))
        top_name = muni_names[top_mid]
        delta = round(kpi_vals[target_mid][y2] - kpi_vals[target_mid][y1], 2)
        mean_y2 = round(sum(kpi_vals[m][y2] for m in chosen) / len(chosen), 2)

        opening = rng.choice(OPENINGS).format(
            kommun=analyst.kommun, lan=analyst.lan, analyst=analyst.name,
            kpi_title=kpi_title, kpi_id=kpi_id, ref_no=ref_no,
        )
        prompt = (
            f"{opening}\n\n"
            f"| Kommun | {y1} | {y2} |\n"
            "| :--- | ---: | ---: |\n"
            + "\n".join(rows)
            + "\n*(Källa: Kolada)*\n\n"
            f"Beräkna följande utifrån tabellen (om något värde som krävs för beräkningen utelämnats med `—`, avstå från att besvara):\n"
            f"- `hogsta_kommun`: namnet på kommunen med högst värde år {y2}.\n"
            f"- `forandring_fokuskommun`: förändringen för **{target_name}** från {y1} till {y2} (`värde_{y2} - värde_{y1}`), avrundat till 2 decimaler.\n"
            f"- `medel_{y2}`: oviktat medelvärde över de 5 kommunerna år {y2}, avrundat till 2 decimaler.\n"
            f"Returnera ett JSON-objekt med nycklarna `\"hogsta_kommun\"`, `\"forandring_fokuskommun\"` och `\"medel_{y2}\"`."
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "hogsta_kommun": top_name,
                    "forandring_fokuskommun": delta,
                    f"medel_{y2}": mean_y2,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {
                "ssyk_code": "2422",
                "isced_f": "0413",
                "data_source": "Källa: Kolada",
                "kpi_id": kpi_id,
                "persona_uuids": [analyst.uuid],
                "unanswerable": missing,
            },
        )


def create():
    return KoladaKommunJamforelseAnalys()
