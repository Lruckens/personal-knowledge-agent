"""Scope-dependent rewriting of a nugget before it is shared.

PRIVATE        : unchanged
PROJECT TEAM   : contacts removed, names kept (the team knows each other)
DEPARTMENT+    : contacts removed, names replaced by roles
Secrets are never scrubbed into shareability: they block (see policy).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

from .detectors import find_contacts, find_people, find_secrets
from .models import Person, Scope


def _replace_spans(text: str, spans: list[tuple[int, int, str, str]]) -> tuple[str, Counter[str]]:
    """Apply (start, end, replacement, category) right-to-left, skipping overlaps.

    Counts only spans actually applied, so "Jonas Dekker" is one removal even though
    the full name and the first name both matched.
    """
    out, last_start, applied = text, len(text) + 1, Counter()
    # right-to-left; at equal starts the LONGER match goes first ("Jonas Dekker" beats "Jonas")
    for start, end, repl, cat in sorted(spans, key=lambda s: (s[0], s[1]), reverse=True):
        if end > last_start:
            continue
        if start == 0 or out[:start].rstrip().endswith((".", "!", "?", ":", "\n")):
            repl = repl[:1].upper() + repl[1:]  # keep sentence-initial capitals
        out = out[:start] + repl + out[end:]
        last_start = start
        applied[cat] += 1
    return out, applied


def mask_secrets(text: str) -> tuple[str, int]:
    """Used for raw/ storage: secrets never reach disk."""
    spans = [(m.start(), m.end(), f"[SECRET:{kind}]", "secret") for kind, m in find_secrets(text)]
    out, applied = _replace_spans(text, spans)
    return out, applied["secret"]


def scrub(text: str, scope: Scope, people: Iterable[Person] = ()) -> tuple[str, Counter[str]]:
    if scope == Scope.PRIVATE:
        return text, Counter()

    spans: list[tuple[int, int, str, str]] = []
    for kind, m in find_contacts(text):
        spans.append((m.start(), m.end(), f"[{kind} removed]", "contact"))

    if scope >= Scope.DEPARTMENT:
        for person, m in find_people(text, people):
            spans.append((m.start(), m.end(), f"the {person.role}", "person"))

    return _replace_spans(text, spans)
