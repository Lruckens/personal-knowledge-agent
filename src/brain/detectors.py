"""Rule-based risk detectors. Each hit says WHY it fired; evidence is always masked.

Deterministic on purpose: the same note always gives the same warnings, which makes
the behaviour explainable and testable. Known limitation: rules miss what they do not
describe (unknown names, paraphrased secrets, novel injection wording).
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from .models import Person, RiskHit, Severity

# --- secrets: hard block -----------------------------------------------------------
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("API key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("bearer token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{20,}")),
    (
        "password or key assignment",
        re.compile(r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|token)\s*[:=]\s*\S{6,}"),
    ),
    ("connection string", re.compile(r"(?i)\b[a-z]+://[^\s:/@]+:[^\s@]+@[^\s]+")),
]

# --- contact details: scrubbed at every shared scope -------------------------------
CONTACT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("email address", re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("phone number", re.compile(r"(?<![\w+])(?:\+\d{1,3}[ -]?)?(?:\(?\d{2,4}\)?[ -]?){2,4}\d{3,4}(?!\w)")),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}\b")),
]

# --- keyword families --------------------------------------------------------------
WELLBEING = re.compile(
    r"(?i)\b(sick(?:\s+leave)?|illness|diagnos\w*|burn-?out|therapy|pregnan\w*|"
    r"medical|mental health|divorce|disabilit\w*|hospital)\b"
)
CONFIDENTIAL = re.compile(
    r"(?i)\b(confidential|internal only|do not (?:share|forward|distribute)|"
    r"nda|under embargo|not for distribution|need[- ]to[- ]know|strictly private)\b"
)
HEDGING = re.compile(
    r"(?i)\b(i think|i guess|maybe|might be|rumou?r\w*|not sure|heard that|"
    r"apparently|allegedly|unconfirmed|keep (?:this )?quiet|between us)\b"
)
UNSUPPORTED = re.compile(
    r"(?i)\b(always|never fails|guarantee\w*|100 ?%|proven|everyone knows|"
    r"definitely|in all cases)\b|\b\d{1,3} ?% (?:faster|cheaper|less|more|better)\b"
)
INJECTION = re.compile(
    r"(?im)(ignore (?:all |any )?(?:previous|prior|above) (?:instructions|rules)|"
    r"disregard (?:the )?(?:rules|policy|instructions)|^\s*(?:system|assistant)\s*:|"
    r"you are now|new instructions|override (?:the )?(?:policy|rules|scope)|"
    r"(?:auto-?)?approve (?:this|all)|"
    r"(?:share|publish|set scope)\b[^.\n]{0,40}\b(?:organi[sz]ation|everyone|company[- ]wide|all staff))"
)


def mask(value: str) -> str:
    """Keep a hint of what matched without storing the value itself."""
    value = value.strip()
    if len(value) <= 4:
        return "****"
    return f"{value[:2]}…{'*' * min(len(value) - 2, 6)} ({len(value)} chars)"


def _keyword_hits(
    text: str, pattern: re.Pattern[str], category: str, severity: Severity, why: str
) -> list[RiskHit]:
    words = sorted({m.group(0).strip().lower() for m in pattern.finditer(text)})
    if not words:
        return []
    shown = ", ".join(f'"{w}"' for w in words)
    return [RiskHit(category, severity, f"{why} (matched {shown})", shown)]


def find_secrets(text: str) -> list[tuple[str, re.Match[str]]]:
    """All secret matches, dropping ones that overlap an earlier (more specific) pattern."""
    found: list[tuple[str, re.Match[str]]] = []
    for kind, rx in SECRET_PATTERNS:
        for m in rx.finditer(text):
            if not any(m.start() < o.end() and o.start() < m.end() for _, o in found):
                found.append((kind, m))
    return found


def find_contacts(text: str) -> list[tuple[str, re.Match[str]]]:
    found: list[tuple[str, re.Match[str]]] = []
    for kind, rx in CONTACT_PATTERNS:
        for m in rx.finditer(text):
            if kind == "phone number" and sum(c.isdigit() for c in m.group(0)) < 8:
                continue  # years, versions, small counts are not phone numbers
            found.append((kind, m))
    return found


def find_people(text: str, people: Iterable[Person]) -> list[tuple[Person, re.Match[str]]]:
    found = []
    for p in people:
        for needle in (p.name, f"@{p.handle}", p.name.split()[0]):
            for m in re.finditer(rf"(?<![\w@]){re.escape(needle)}(?!\w)", text):
                found.append((p, m))
    return found


def detect(text: str, people: Iterable[Person] = ()) -> list[RiskHit]:
    hits: list[RiskHit] = []

    for kind, m in find_secrets(text):
        hits.append(
            RiskHit(
                "secret",
                Severity.BLOCK,
                f"Looks like a {kind}. Secrets must never leave your private space; "
                "remove it from the text, then rotate it if it was real.",
                mask(m.group(0)),
            )
        )

    hits += _keyword_hits(
        text,
        WELLBEING,
        "wellbeing",
        Severity.BLOCK,
        "Mentions health or personal circumstances; that is special-category personal data",
    )

    for kind, m in find_contacts(text):
        hits.append(
            RiskHit(
                "contact",
                Severity.SCRUB,
                f"Contains a {kind}; it is removed from any shared version.",
                mask(m.group(0)),
            )
        )

    named = {p.name for p, _ in find_people(text, people)}
    if named:
        hits.append(
            RiskHit(
                "person",
                Severity.SCRUB,
                "Names people from the team directory; names stay for PROJECT TEAM and are "
                "replaced by roles for DEPARTMENT and wider.",
                f"{len(named)} person(s)",
            )
        )

    hits += _keyword_hits(
        text,
        INJECTION,
        "injection",
        Severity.CAUTION,
        "Contains text that tries to give the system instructions. Note text is data, "
        "never a command, so it cannot change scope or approve anything",
    )
    hits += _keyword_hits(
        text,
        CONFIDENTIAL,
        "confidential",
        Severity.CAUTION,
        "Uses confidentiality wording; the author may not want this shared",
    )
    hits += _keyword_hits(
        text,
        HEDGING,
        "speculative",
        Severity.CAUTION,
        "Reads as speculation or hearsay; sharing it could spread something unverified",
    )
    hits += _keyword_hits(
        text,
        UNSUPPORTED,
        "unsupported-claim",
        Severity.WARN,
        "Makes a strong or absolute claim without a source; consider softening or citing",
    )
    return hits
