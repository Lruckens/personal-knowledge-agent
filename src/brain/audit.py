"""Append-only JSONL audit trail. Stores IDs, hashes, categories and decisions; never raw text."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class AuditLog:
    ALLOWED = {
        "input_id", "input_sha256", "nugget_id", "decision", "scope", "suggested",
        "ceiling", "reason", "risk_categories", "removed", "actor", "extractor", "error",
    }

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, event: str, **fields) -> dict:
        unknown = set(fields) - self.ALLOWED
        if unknown:  # guard against someone logging note text "just for debugging"
            raise ValueError(f"audit fields not allowed: {sorted(unknown)}")
        entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": event, **fields}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line]
