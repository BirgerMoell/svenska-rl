"""Zero-dependency loader for the official Kolada v3 + SCB PxWebAPI 2.0 snapshot."""
from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

SNAPSHOT_PATH = Path(__file__).with_name("open_data_snapshot.json.gz")


@lru_cache(maxsize=1)
def load_open_data() -> dict[str, Any]:
    with gzip.open(SNAPSHOT_PATH, "rt", encoding="utf-8") as f:
        return json.load(f)
