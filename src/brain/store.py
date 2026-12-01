"""Markdown storage in the LLM-wiki layout.

brain-data/
  raw/<input_id>.md          original note, secrets masked, never overwritten
  drafts/<nugget_id>.md      AI suggestion + current edit, private, awaiting decision
  wiki/<scope>/<nugget>.md   human-decided nuggets; the folder IS the audience
  audit.jsonl
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .models import Nugget, Scope
from .scrub import mask_secrets


def _safe(text: str) -> str:
    return mask_secrets(text)[0]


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
        return path

    def publish(self, n: Nugget, shared_body: str, removed: dict) -> Path:
        meta = {
            "id": n.id, "title": n.title, "scope": n.scope.label, "status": n.status.value,
            "tags": n.tags, "source_input": n.input_id, "extractor": n.proposal.source,
            "human_edited": n.edited, "decided_by": "user",
            "decided_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "decision_reason": n.decision_reason,
            "removed": ", ".join(f"{k}={v}" for k, v in removed.items()) or "none",
        }
        path = self.home / "wiki" / n.scope.folder / f"{n.id}.md"
        path.write_text(f"{_yaml(meta)}\n\n# {_safe(n.title)}\n\n{_safe(shared_body)}\n", encoding="utf-8")
        (self.home / "drafts" / f"{n.id}.md").unlink(missing_ok=True)
        return path

    def discard_draft(self, n: Nugget) -> None:
        (self.home / "drafts" / f"{n.id}.md").unlink(missing_ok=True)

    def wiki_index(self) -> dict[Scope, list[Path]]:
        return {s: sorted((self.home / "wiki" / s.folder).glob("*.md")) for s in Scope}
