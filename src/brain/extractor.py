"""Extractors propose nuggets. They are untrusted: output is validated, then clamped by policy.

`Extractor` is the seam where a local LLM (e.g. Ollama) could plug in later. Today:
- FixtureExtractor: pre-generated "LLM-style" output for the shipped examples.
- RuleExtractor: deterministic sentence picking for free text.
- GivenExtractor: proposals handed in by an outside assistant (a Claude session), validated the same way.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Protocol

from .models import Proposal, Scope

TAG_VOCAB = {
    "deploy": "deployment", "release": "deployment", "rollback": "deployment",
    "test": "testing", "ci": "ci-cd", "pipeline": "ci-cd",
    "database": "database", "postgres": "database", "sql": "database", "index": "database",
    "vendor": "vendor", "contract": "vendor", "retro": "retrospective",
    "incident": "incident", "outage": "incident", "monitor": "observability",
    "alert": "observability", "cost": "cost", "budget": "cost", "onboard": "onboarding",
    "api": "api", "security": "security", "hiring": "people", "team": "team",
}
LESSON_MARKERS = re.compile(
    r"(?i)\b(learned|lesson|tip|fix(?:ed)?|works?|use|avoid|decided|recommend|should|"
    r"turns out|next time|always|never|remember)\b"
)


class ExtractionError(Exception):
    pass


class Extractor(Protocol):
    def extract(self, input_id: str, text: str) -> list[Proposal]: ...


def tags_for(text: str) -> tuple[str, ...]:
    words = set(re.findall(r"[a-z]+", text.lower()))
    return tuple(sorted({tag for key, tag in TAG_VOCAB.items() if key in words})) or ("general",)


class RuleExtractor:
    """Picks lesson-like sentences. Confidence is honest: rules are not great at this."""

    def extract(self, input_id: str, text: str) -> list[Proposal]:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
        picked = [s for s in sentences if LESSON_MARKERS.search(s) and len(s.split()) >= 5]
        if not picked:
            picked = sentences[:2]
        if not picked:
            return []
        body = " ".join(picked[:3])
        title = " ".join(re.sub(r"[^\w\s-]", "", picked[0]).split()[:8])
        confidence = 0.7 if len(picked) >= 1 and LESSON_MARKERS.search(body) else 0.4
        return [
            Proposal(
                title=title or "Untitled nugget",
                body=body,
                tags=tags_for(text),
                suggested_scope=Scope.PROJECT_TEAM,
                confidence=confidence,
                rationale="Rule extractor never suggests wider than PROJECT TEAM.",
                source="rules",
            )
        ]


class FixtureExtractor:
    """Returns pre-generated proposals for a known example id, after strict validation."""

    def __init__(self, fixtures_dir: Path):
        self.dir = fixtures_dir

    def has(self, input_id: str) -> bool:
        return (self.dir / f"{input_id}.json").is_file()

    def extract(self, input_id: str, text: str) -> list[Proposal]:
        try:
            raw = json.loads((self.dir / f"{input_id}.json").read_text(encoding="utf-8"))
            return [parse_proposal(item, source="fixture") for item in raw["nuggets"]]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ExtractionError(f"fixture for {input_id} unusable: {exc}") from exc


class GivenExtractor:
    """Proposals written by an outside assistant. Same strict validation, same policy clamp."""

    MAX = 5

    def __init__(self, raw: object, source: str = "claude"):
        self.raw, self.source = raw, source

    def extract(self, input_id: str, text: str) -> list[Proposal]:
        try:
            items = self.raw["nuggets"]
            if not isinstance(items, list) or not 1 <= len(items) <= self.MAX:
                raise ValueError(f"expected 1 to {self.MAX} nuggets")
            return [parse_proposal(item, source=self.source) for item in items]
        except (ValueError, KeyError, TypeError) as exc:
            raise ExtractionError(f"proposals unusable: {exc}") from exc


def parse_proposal(item: dict, source: str) -> Proposal:
    """Validate untrusted model output. Anything odd raises -> caller keeps note private."""
    title, body = str(item["title"]).strip(), str(item["body"]).strip()
    if not title or not body or len(body) > 1200:
        raise ValueError("title/body missing or too long")
    tags = item.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise ValueError("tags must be a list of strings")
    confidence = float(item.get("confidence", 0.0))
    return Proposal(
        title=title[:120],
        body=body,
        tags=tuple(t.strip().lower() for t in tags if t.strip()) or ("general",),
        suggested_scope=Scope.parse(str(item.get("suggested_scope", "private"))),
        confidence=confidence,
        rationale=str(item.get("rationale", ""))[:300],
        source=source,
    )


class DefaultExtractor:
    """Fixture if one exists for this example id, otherwise rules (agreed design)."""

    def __init__(self, fixtures_dir: Path):
        self.fixtures = FixtureExtractor(fixtures_dir)
        self.rules = RuleExtractor()

    def extract(self, input_id: str, text: str) -> list[Proposal]:
        if self.fixtures.has(input_id):
            return self.fixtures.extract(input_id, text)
        return self.rules.extract(input_id, text)
