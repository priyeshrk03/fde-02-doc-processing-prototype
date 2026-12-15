"""Validation rules loaded from data (app/data/rules.json), per requirement NFR-06."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

RULES_PATH = Path(__file__).parent / "data" / "rules.json"


@lru_cache(maxsize=1)
def load_rules() -> dict:
    return json.loads(RULES_PATH.read_text(encoding="utf-8"))
