"""Demografisk befolkningsanalys på officiell SCB-statistik (SSYK 2121, ISCED-F 0542).

Grounded in live official Swedish municipal population statistics from SCB
PxWebAPI 2.0 (`TAB638`, CC0 1.0, `Källa: SCB`) + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.open_data import load_open_data
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Demografirapport #{ref_no} ({kommun}, {lan}), statistiker {stat}: analysera officiell befolkningsutveckling 2022–2024 ur SCB:s tabell TAB638.",
    "Befolkningsunderlag för {kommun} ({stat}): jämför total folkmängd, nettoförändring och procentuell tillväxt mellan 4 svenska kommuner.",
    "Regional statistikpromemoria #{ref_no} ({stat}, {kommun}): beräkna nyckeltal ur SCB:s folkmängdsdata (CC0).",
]


class ScbBefolkningDemografiPrognos(TypedEnvironment):
    id = "scb_befolkning_demografi_prognos"
    abstention = True

    def generate(self, rng):
        data = load_open_data()
        stat = sample_persona(rng, split=self._split, ssyk_prefix=("212", "242", "241"))
        ref_no = rng.randint(1000, 9999)
        muni_names = data["municipalities"]
        pop = data["scb_population"]

        eligible = [mid for mid, ym in pop.items() if "2022" in ym and "2024" in ym]
        chosen = rng.sample(eligible, 4)
        focus = rng.choice(chosen)
        focus_name = muni_names[focus]

        missing = rng.random() < 0.12

        rows = []
        growth_pcts = {}
        for mid in chosen:
            name = muni_names[mid]
            p22 = pop[mid]["2022"]["totalt"]
            m24 = pop[mid]["2024"]["man"]
            k24 = pop[mid]["2024"]["kvinnor"]
            p24 = pop[mid]["2024"]["totalt"]
            growth_pcts[mid] = round(100.0 * (p24 - p22) / p22, 2)
            if missing and mid == focus:
                rows.append(f"| {name} | {p22} | {m24} | — |")
            else:
                rows.append(f"| {name} | {p22} | {m24} | {k24} |")

        f_p22 = pop[focus]["2022"]["totalt"]
        f_p24 = pop[focus]["2024"]["totalt"]
        f_net = f_p24 - f_p22
        f_pct = growth_pcts[focus]
        fastest_mid = max(chosen, key=lambda m: (growth_pcts[m], muni_names[m]))
        fastest_name = muni_names[fastest_mid]

        opening = rng.choice(OPENINGS).format(ref_no=ref_no, kommun=stat.kommun, lan=stat.lan, stat=stat.name)
        prompt = (
            f"{opening}\n\n"
            "| Kommun | Folkmängd 2022 | Män 2024 | Kvinnor 2024 |\n"
            "| :--- | ---: | ---: | ---: |\n"
            + "\n".join(rows)
            + "\n*(Källa: SCB, TAB638, CC0)*\n\n"
            f"Beräkna följande utifrån tabellen (om nödvändig uppgift är utelämnad med `—`, avstå från att besvara):\n"
            f"- `folkmangd_2024`: total folkmängd 2024 (`Män + Kvinnor`) för **{focus_name}** (heltal).\n"
            f"- `nettoforandring`: `folkmangd_2024 - folkmangd_2022` för **{focus_name}** (heltal).\n"
            f"- `tillvaxt_pct`: procentuell förändring 2022–2024 för **{focus_name}**, avrundat till 2 decimaler.\n"
            f"- `snabbast_vaxande_kommun`: kommunen med högst procentuell tillväxt 2022–2024.\n"
            "Returnera ett JSON-objekt med nycklarna `\"folkmangd_2024\"`, `\"nettoforandring\"`, `\"tillvaxt_pct\"` och `\"snabbast_vaxande_kommun\"`."
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "folkmangd_2024": f_p24,
                    "nettoforandring": f_net,
                    "tillvaxt_pct": f_pct,
                    "snabbast_vaxande_kommun": fastest_name,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {
                "ssyk_code": "2121",
                "isced_f": "0542",
                "data_source": "Källa: SCB",
                "scb_table": "TAB638",
                "persona_uuids": [stat.uuid],
                "unanswerable": missing,
            },
        )


def create():
    return ScbBefolkningDemografiPrognos()
