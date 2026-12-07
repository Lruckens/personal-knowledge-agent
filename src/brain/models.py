"""Plain data types shared by every module. No I/O, no logic beyond small helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, IntEnum


class Scope(IntEnum):
    """Audiences, ordered narrow -> wide. A wider scope is never treated as safer."""

    PRIVATE = 0
    PROJECT_TEAM = 1
    DEPARTMENT = 2
    ORGANISATION = 3

    @property
    def folder(self) -> str:
        return self.name.lower().replace("_", "-")

    @property
    def label(self) -> str:
        return self.name.replace("_", " ")

    @classmethod
    def parse(cls, text: str) -> "Scope":
        key = text.strip().upper().replace("-", "_").replace(" ", "_")
        return cls[key]


class Severity(str, Enum):
    BLOCK = "block"  # hard ceiling: cannot leave PRIVATE until the text is fixed
    CAUTION = "caution"  # soft cap: suggested PRIVATE; widening needs confirm + reason
    SCRUB = "scrub"  # shareable, but text is rewritten per scope (contacts, names)
    WARN = "warn"  # informational: person should check before approving


class Status(str, Enum):
    DRAFT = "draft"  # AI suggestion awaiting a human decision
    APPROVED = "approved"  # human approved at a scope (PRIVATE counts as approved-but-kept)
    REJECTED = "rejected"


@dataclass(frozen=True)
class RiskHit:
    category: str  # e.g. "secret", "contact", "person", "wellbeing", ...
    severity: Severity
    why: str  # human explanation shown in the CLI
    evidence: str  # masked hint, never the raw sensitive value


@dataclass(frozen=True)
class Proposal:
    """What an extractor suggests. Untrusted until validated by the policy."""

    title: str
    body: str
    tags: tuple[str, ...]
    suggested_scope: Scope
    confidence: float  # 0..1, the extractor's own estimate
    rationale: str  # why the extractor suggested this scope
    source: str  # "rules" | "fixture" | "claude"


@dataclass(frozen=True)
class Person:
    name: str
    role: str
    handle: str


@dataclass
class Nugget:
    id: str
    input_id: str
    proposal: Proposal  # AI suggestion, kept unchanged for provenance
    risks: list[RiskHit]
    ceiling: Scope  # hard maximum (from BLOCK hits)
    suggested: Scope  # policy-adjusted suggestion, always <= ceiling
    reasons: list[str]  # why the suggestion/ceiling is what it is
    title: str = ""  # current (possibly human-edited) title
    body: str = ""  # current (possibly human-edited) body
    tags: list[str] = field(default_factory=list)
    status: Status = Status.DRAFT
    scope: Scope = Scope.PRIVATE  # where it actually lives; private by default
    edited: bool = False
    decision_reason: str = ""
    note_risks: list[RiskHit] = field(default_factory=list)  # note-level cautions, kept across edits
    source_ref: str = ""  # where the note came from (path inside the vault), for provenance

    def __post_init__(self) -> None:
        if not self.title:
            self.title = self.proposal.title
        if not self.body:
            self.body = self.proposal.body
        if not self.tags:
            self.tags = list(self.proposal.tags)
