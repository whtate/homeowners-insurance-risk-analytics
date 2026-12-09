"""Redact non-analytical identifiers from captured evidence before it is committed.

Run:  python -m src.redact

Only metadata is changed: Databricks numeric user ids, the local home directory path, and Claude
Code session ids. Questions, generated SQL, result rows and narrative text are left untouched.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from src import config as C

HOME_RE = re.compile(r"C:(\\\\|\\|/)Users(\\\\|\\|/)[^\\/\"]+", re.IGNORECASE)
SLUG_RE = re.compile(r"C--Users-[^-\\/\"]+-", re.IGNORECASE)   # Claude Code project-folder slug
REDACT_KEYS = {"user_id", "session_id", "uuid", "request_id"}


def _scrub(obj):
    if isinstance(obj, dict):
        return {k: ("REDACTED" if k in REDACT_KEYS else _scrub(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub(v) for v in obj]
    if isinstance(obj, str):
        return SLUG_RE.sub("<HOME-SLUG>-", HOME_RE.sub("<HOME>", obj))
    return obj


def redact_json_file(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(_scrub(data), indent=1, default=str), encoding="utf-8")


def redact_jsonl_file(path: Path) -> None:
    lines = [json.dumps(_scrub(json.loads(l)), ensure_ascii=False) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    for p in sorted((C.PROJECT_ROOT / "genie" / "responses").glob("*.json")):
        redact_json_file(p)
    for p in sorted((C.PROJECT_ROOT / "docs" / "evidence").glob("*.jsonl")):
        redact_jsonl_file(p)
    print("redacted genie/responses/*.json and docs/evidence/*.jsonl")


if __name__ == "__main__":
    main()
