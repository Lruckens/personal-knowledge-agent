"""Orchestrates one note through the pipeline. The CLI and tests both go through here."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from . import policy
from .audit import AuditLog, sha256
from .detectors import detect
from .extractor import DefaultExtractor, Extractor
from .models import Nugget, Person, Proposal, RiskHit, Scope, Severity, Status
from .scrub import mask_secrets, scrub
from .store import Store

NOTE_LEVEL = {"injection", "confidential", "speculative"}  # taint every nugget of the note


def load_people(path: Path) -> list[Person]:
    if not path.is_file():
        return []
    return [Person(**p) for p in json.loads(path.read_text(encoding="utf-8"))]


class Brain:
    def __init__(self, home: Path, examples_dir: Path, extractor: Extractor | None = None):
        self.store = Store(home)
        self.audit = AuditLog(home / "audit.jsonl")
        self.examples_dir = examples_dir
        # the synthetic directory, plus your own (<home>/people.json) so real names get scrubbed too
        self.people = load_people(examples_dir / "people.json") + load_people(home / "people.json")
        self.extractor = extractor or DefaultExtractor(examples_dir / "fixtures")

    # --- capture + extract -----------------------------------------------------------
    def ingest(self, text: str, input_id: str | None = None, extractor: Extractor | None = None,
               source_ref: str = "") -> tuple[str, list[Nugget]]:
        input_id = input_id or f"note-{sha256(text)[:8]}"
        masked, n_secrets = mask_secrets(text)
        self.store.save_raw(input_id, masked)
        self.audit.record("captured", input_id=input_id, input_sha256=sha256(text), actor="user")

        note_risks = [r for r in detect(text, self.people) if r.category in NOTE_LEVEL]
        try:
            proposals = (extractor or self.extractor).extract(input_id, text)
        except Exception as exc:  # fail safe: nothing proposed, nothing shared
            self.audit.record("extraction_failed", input_id=input_id, error=type(exc).__name__, actor="system")
            return input_id, []

        stamp = datetime.now(timezone.utc).strftime("%H%M%S")
        nuggets = [self._build(f"{input_id}-{stamp}-{i + 1}", input_id, p, note_risks, source_ref)
                   for i, p in enumerate(proposals)]
        return input_id, nuggets

    def _risks_for(self, body: str, note_risks: list[RiskHit]) -> list[RiskHit]:
        own = detect(body, self.people)
        have = {r.category for r in own}
        return own + [r for r in note_risks if r.category not in have]

    def _build(self, nid: str, input_id: str, proposal: Proposal, note_risks: list[RiskHit], source_ref: str = "") -> Nugget:
        risks = self._risks_for(proposal.body + "\n" + proposal.title, note_risks)
        a = policy.assess(proposal, risks)
        n = Nugget(nid, input_id, proposal, risks, a.ceiling, a.suggested, a.reasons, note_risks=note_risks,
                   source_ref=source_ref)
        self.store.save_draft(n)
        self.audit.record(
            "proposed", input_id=input_id, nugget_id=nid, suggested=a.suggested.label,
            ceiling=a.ceiling.label, risk_categories=sorted({r.category for r in risks}),
            extractor=proposal.source, actor="system",
        )
        return n

    def load(self, nugget_id: str) -> Nugget:
        """Pick a draft up again in a later command. Only drafts exist on disk as data;
        decided nuggets are final, so there is nothing to reload."""
        d = self.store.load_draft(nugget_id)
        if d is None:
            raise KeyError(f"no draft with id {nugget_id!r} (already decided, or never proposed)")
        hit = lambda r: RiskHit(r["category"], Severity(r["severity"]), r["why"], r["evidence"])  # noqa: E731
        p = d["proposal"]
        proposal = Proposal(p["title"], p["body"], tuple(p["tags"]), Scope.parse(p["suggested_scope"]),
                            float(p["confidence"]), p["rationale"], p["source"])
        return Nugget(
            d["id"], d["input_id"], proposal, [hit(r) for r in d["risks"]], Scope.parse(d["ceiling"]),
            Scope.parse(d["suggested"]), list(d["reasons"]), title=d["title"], body=d["body"],
            tags=list(d["tags"]), status=Status.DRAFT, edited=bool(d["edited"]),
            note_risks=[hit(r) for r in d["note_risks"]], source_ref=d.get("source_ref", ""),
        )

    # --- human actions ---------------------------------------------------------------
    def edit(self, n: Nugget, title: str | None = None, body: str | None = None, tags: list[str] | None = None) -> Nugget:
        n.title = title if title is not None else n.title
        n.body = body if body is not None else n.body
        n.tags = tags if tags is not None else n.tags
        n.edited = True
        # every edit is re-checked: a human edit can add risk as well as remove it
        n.risks = self._risks_for(n.body + "\n" + n.title, n.note_risks)
        edited = Proposal(n.title, n.body, tuple(n.tags), n.proposal.suggested_scope,
                          n.proposal.confidence, n.proposal.rationale, n.proposal.source)
        a = policy.assess(edited, n.risks)
        n.ceiling, n.suggested, n.reasons = a.ceiling, a.suggested, a.reasons
        self.store.save_draft(n)
        self.audit.record("edited", input_id=n.input_id, nugget_id=n.id, suggested=a.suggested.label,
                          ceiling=a.ceiling.label, risk_categories=sorted({r.category for r in n.risks}), actor="user")
        return n

    def decide(self, n: Nugget, action: str, scope: Scope = Scope.PRIVATE, *, confirmed: bool = False, reason: str = "") -> Path | None:
        try:
            policy.decide(n, action, scope, confirmed=confirmed, reason=reason)
        except policy.PolicyError as exc:
            self.audit.record("refused", input_id=n.input_id, nugget_id=n.id, decision=action,
                              scope=scope.label, reason=str(exc)[:200], actor="system")
            raise

        if action == "reject":
            self.store.discard_draft(n)
            self.audit.record("rejected", input_id=n.input_id, nugget_id=n.id, decision="reject",
                              scope=Scope.PRIVATE.label, reason=n.decision_reason, actor="user")
            return None

        shared_body, removed = scrub(n.body, n.scope, self.people)
        path = self.store.publish(n, shared_body, dict(removed))
        self.audit.record(
            "approved", input_id=n.input_id, nugget_id=n.id, decision="approve", scope=n.scope.label,
            suggested=n.suggested.label, ceiling=n.ceiling.label, reason=n.decision_reason,
            risk_categories=sorted({r.category for r in n.risks}), removed=dict(removed), actor="user",
        )
        return path

    # --- helpers ---------------------------------------------------------------------
    def examples(self) -> dict[str, dict]:
        data = json.loads((self.examples_dir / "notes.json").read_text(encoding="utf-8"))
        return {e["id"]: e for e in data}


def has_block(n: Nugget) -> bool:
    return any(r.severity == Severity.BLOCK for r in n.risks)
