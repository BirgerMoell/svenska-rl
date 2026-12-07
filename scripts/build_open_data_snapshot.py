#!/usr/bin/env python3
"""Build zero-dependency official Swedish open-data snapshot from Kolada v3 + SCB PxWebAPI 2.0.

Uses `.agents/skills/sv-open-data/scripts/{kolada_client,scb_client}.py` to fetch
verified official 2021-2024 statistics for 40 Swedish municipalities and writes
`svrl/kontoret/open_data_snapshot.json.gz` with full provenance and attribution.
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

SKILL_SCRIPTS = Path("/Users/birger/NAISS/.agents/skills/sv-open-data/scripts")
sys.path.insert(0, str(SKILL_SCRIPTS))

import kolada_client as kc  # noqa: E402
import scb_client as sc  # noqa: E402

MUNICIPALITIES = [
    ("0180", "Stockholm"), ("1480", "Göteborg"), ("1280", "Malmö"), ("0380", "Uppsala"),
    ("0580", "Linköping"), ("1880", "Örebro"), ("1980", "Västerås"), ("1283", "Helsingborg"),
    ("0581", "Norrköping"), ("0680", "Jönköping"), ("2480", "Umeå"), ("1281", "Lund"),
    ("1490", "Borås"), ("0126", "Huddinge"), ("0484", "Eskilstuna"), ("0182", "Nacka"),
    ("1380", "Halmstad"), ("2180", "Gävle"), ("2281", "Sundsvall"), ("0181", "Södertälje"),
    ("1780", "Karlstad"), ("0780", "Växjö"), ("2580", "Luleå"), ("1488", "Trollhättan"),
    ("2380", "Östersund"), ("0880", "Kalmar"), ("2080", "Falun"), ("2482", "Skellefteå"),
    ("1290", "Kristianstad"), ("1496", "Skövde"), ("0980", "Gotland"), ("2584", "Kiruna"),
    ("2321", "Åre"), ("1286", "Ystad"), ("1383", "Varberg"), ("1481", "Mölndal"),
    ("0184", "Solna"), ("0160", "Täby"), ("1384", "Kungsbacka"), ("2081", "Borlänge"),
]

KOLADA_KPIS = ["N01951", "N00945", "N15428", "N00708"]
YEARS = ["2021", "2022", "2023", "2024"]


def main():
    muni_ids = [m[0] for m in MUNICIPALITIES]
    muni_map = dict(MUNICIPALITIES)

    kclient = kc.KoladaClient()
    sclient = sc.SCBClient()

    # 1. Fetch Kolada KPI metadata + values
    kpi_meta = {}
    kolada_values: dict[str, dict[str, dict[str, float]]] = {}
    for kpi in KOLADA_KPIS:
        info = kclient.get_kpi(kpi)
        if info:
            kpi_meta[kpi] = {
                "id": kpi,
                "title": info.get("title", kpi),
                "description": info.get("description", ""),
                "operating_area": info.get("operating_area", ""),
            }
        data = []
        for i in range(0, len(muni_ids), 10):
            data.extend(kclient.fetch_data([kpi], muni_ids[i : i + 10], YEARS))
        by_muni: dict[str, dict[str, float]] = {}
        for row in data:
            mid = str(row.get("municipality_id", ""))
            yr = str(row.get("year", ""))
            val = row.get("value")
            if mid not in muni_map or row.get("gender") != "T" or val is None:
                continue
            by_muni.setdefault(mid, {})[yr] = round(float(val), 2)
        kolada_values[kpi] = by_muni
        print(f"Kolada {kpi} ({kpi_meta.get(kpi, {}).get('title', '')[:50]}): {len(by_muni)} municipalities")

    # 2. Fetch SCB TAB638 municipal population (total + men/women, 2022-2024)
    raw_scb = sclient.fetch_table(
        "TAB638",
        {
            "Region": muni_ids,
            "Civilstand": ["OG", "G", "SK", "ÄNKL"],
            "Alder": ["tot"],
            "Kon": ["1", "2"],
            "ContentsCode": ["BE0101N1"],
            "Tid": ["2022", "2023", "2024"],
        },
    )
    scb_rows = sc.unpack_jsonstat2(raw_scb) if isinstance(raw_scb, dict) else raw_scb
    scb_pop: dict[str, dict[str, dict[str, int]]] = {}
    for row in scb_rows:
        mid = str(row.get("Region_code", row.get("Region", "")))
        yr = str(row.get("Tid_code", row.get("Tid", "")))
        kon = str(row.get("Kon_code", row.get("Kon", "")))
        val = row.get("value")
        if mid not in muni_map or val is None:
            continue
        rec = scb_pop.setdefault(mid, {}).setdefault(yr, {"man": 0, "kvinnor": 0, "totalt": 0})
        if kon == "1":
            rec["man"] += int(round(float(val)))
        elif kon == "2":
            rec["kvinnor"] += int(round(float(val)))
        rec["totalt"] = rec["man"] + rec["kvinnor"]

    print(f"SCB TAB638: {len(scb_pop)} municipalities")

    snapshot = {
        "provenance": {
            "kolada": {"endpoint": "https://api.kolada.se/v3/", "attribution": "Källa: Kolada"},
            "scb": {"endpoint": "https://statistikdatabasen.scb.se/api/v2/tables/TAB638", "license": "CC0 1.0", "attribution": "Källa: SCB"},
        },
        "municipalities": muni_map,
        "kolada_kpi_meta": kpi_meta,
        "kolada_values": kolada_values,
        "scb_population": scb_pop,
    }
    out_path = Path("/Users/birger/NAISS/svenska-rl/svrl/kontoret/open_data_snapshot.json.gz")
    with gzip.open(out_path, "wt", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {out_path} ({out_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
