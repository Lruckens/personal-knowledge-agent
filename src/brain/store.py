"""Markdown storage in the LLM-wiki layout.

brain-data/
  raw/<input_id>.md          original note, secrets masked, never overwritten
  drafts/<nugget_id>.md      AI suggestion + current edit, private, awaiting decision
  drafts/<nugget_id>.json    the same draft as data, so a later command can pick it up again
  wiki/<scope>/<nugget>.md   human-decided nuggets; the folder IS the audience
  audit.jsonl
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from .models import Nugget, Scope
from .scrub import mask_secrets


def _safe(text: str) -> str:
    return mask_secrets(text)[0]


def _risk(r) -> dict:
    return {**asdict(r), "severity": r.severity.value}


def _yaml(meta: dict) -> str:
    lines = ["---"]
    for key, value in meta.items():
        if isinstance(value, (list, tuple)):
            lines.append(f"{key}: [{', '.join(str(v) for v in value)}]")
        else:
            text = str(value).replace('"', "'")
            lines.append(f'{key}: "{text}"')
    lines.append("---")
    return "\n".join(lines)


class Store:
    def __init__(self, home: Path):
        self.home = home
        for sub in ("raw", "drafts", *(f"wiki/{s.folder}" for s in Scope)):
            (home / sub).mkdir(parents=True, exist_ok=True)

    def save_raw(self, input_id: str, masked_text: str) -> Path:
        path = self.home / "raw" / f"{input_id}.md"
        if not path.exists():  # raw/ is immutable
            path.write_text(masked_text, encoding="utf-8")
        return path

    def save_draft(self, n: Nugget) -> Path:
        p = n.proposal
        meta = {
            "id": n.id, "input_id": n.input_id, "status": n.status.value,
            "suggested_scope": n.suggested.label, "ceiling": n.ceiling.label,
            "extractor": p.source, "confidence": f"{p.confidence:.2f}",
            "risks": sorted({r.category for r in n.risks}), "edited": n.edited,
        }
        # drafts are private, but secrets still never touch disk (found by test_raw_sensitive_text_not_stored)
        text = (
            f"{_yaml(meta)}\n\n# {_safe(n.title)}\n\n{_safe(n.body)}\n\n"
            f"## AI suggestion (unchanged, secrets masked)\n\n**{_safe(p.title)}**\n\n{_safe(p.body)}\n"
        )
        path = self.home / "drafts" / f"{n.id}.md"
        path.write_text(text, encoding="utf-8")
        # Sidecar for non-interactive use (propose now, decide in a later command). Secrets are
        # masked here too; the stored risks and ceiling keep a masked secret blocked on reload.
        state = {
            "id": n.id, "input_id": n.input_id, "title": _safe(n.title), "body": _safe(n.body),
            "tags": list(n.tags), "edited": n.edited,
            "proposal": {
                "title": _safe(p.title), "body": _safe(p.body), "tags": list(p.tags),
                "suggested_scope": p.suggested_scope.label, "confidence": p.confidence,
                "rationale": _safe(p.rationale), "source": p.source,
            },
            "risks": [_risk(r) for r in n.risks], "note_risks": [_risk(r) for r in n.note_risks],
            "ceiling": n.ceiling.label, "suggested": n.suggested.label,
            "reasons": [_safe(r) for r in n.reasons], "source_ref": n.source_ref,
        }
        path.with_suffix(".json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def load_draft(self, nugget_id: str) -> dict | None:
        if not re.fullmatch(r"[\w.-]+", nugget_id) or ".." in nugget_id:  # an id, never a path
            return None
        path = self.home / "drafts" / f"{nugget_id}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def draft_ids(self) -> list[str]:
        return sorted(p.stem for p in (self.home / "drafts").glob("*.json"))

    def publish(self, n: Nugget, shared_body: str, removed: dict) -> Path:
        meta = {
            "id": n.id, "title": n.title, "scope": n.scope.label, "status": n.status.value,
            "tags": n.tags, "source_input": n.input_id, "extractor": n.proposal.source,
            "human_edited": n.edited, "decided_by": "user",
            "decided_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "decision_reason": n.decision_reason,
            "removed": ", ".join(f"{k}={v}" for k, v in removed.items()) or "none",
        }
        if n.source_ref:
            meta["source_note"] = n.source_ref
        path = self.home / "wiki" / n.scope.folder / f"{n.id}.md"
        path.write_text(f"{_yaml(meta)}\n\n# {_safe(n.title)}\n\n{_safe(shared_body)}\n", encoding="utf-8")
        self.discard_draft(n)
        return path

    def discard_draft(self, n: Nugget) -> None:
        for suffix in (".md", ".json"):
            (self.home / "drafts" / f"{n.id}{suffix}").unlink(missing_ok=True)

    def wiki_index(self) -> dict[Scope, list[Path]]:
        return {s: sorted((self.home / "wiki" / s.folder).glob("*.md")) for s in Scope}
