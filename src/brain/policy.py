"""The deterministic gate between AI suggestions and anything shared. No I/O.

Rules (agreed design):
- The extractor only suggests. Its scope is clamped: suggested = min(extractor, soft cap, ceiling).
- BLOCK hits (secrets, wellbeing) set a hard ceiling of PRIVATE.
- CAUTION hits (injection, confidential, speculative) and low confidence cap the
  suggestion at PRIVATE; the person may widen it only with confirmation and a typed reason.
- Any failure while assessing -> PRIVATE (fail safe).
- Every state change goes through `decide`, which refuses anything not explicitly approved.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .models import Nugget, Proposal, RiskHit, Scope, Severity, Status

LOW_CONFIDENCE = 0.6


class PolicyError(Exception):
    """A requested transition is not allowed. The nugget is left unchanged."""


@dataclass(frozen=True)
class Assessment:
    ceiling: Scope
    suggested: Scope
    reasons: list[str]


def assess(proposal: Proposal, risks: Iterable[RiskHit]) -> Assessment:
    try:
        return _assess(proposal, list(risks))
    except Exception as exc:  # fail safe: never let an error widen anything
        return Assessment(Scope.PRIVATE, Scope.PRIVATE, [f"Assessment failed ({exc!r}); kept private."])


def _assess(proposal: Proposal, risks: list[RiskHit]) -> Assessment:
    reasons: list[str] = []
    ceiling = Scope.ORGANISATION
    soft_cap = Scope.ORGANISATION

    if any(r.severity == Severity.BLOCK for r in risks):
        ceiling = Scope.PRIVATE
        cats = sorted({r.category for r in risks if r.severity == Severity.BLOCK})
        reasons.append(f"Blocked from sharing because of: {', '.join(cats)}. Edit the text to unblock.")

    caution = sorted({r.category for r in risks if r.severity == Severity.CAUTION})
    if caution:
        soft_cap = Scope.PRIVATE
        reasons.append(f"Suggested PRIVATE because of: {', '.join(caution)}.")

    if not 0.0 <= proposal.confidence <= 1.0 or proposal.confidence < LOW_CONFIDENCE:
        soft_cap = Scope.PRIVATE
        reasons.append(
            f"Extractor confidence {proposal.confidence:.2f} is below {LOW_CONFIDENCE}; uncertain means private."
        )

    suggested = min(proposal.suggested_scope, soft_cap, ceiling)
    if suggested < proposal.suggested_scope:
        reasons.append(
            f"Extractor suggested {proposal.suggested_scope.label}; policy lowered it to {suggested.label}."
        )
    else:
        reasons.append(f"Extractor rationale: {proposal.rationale}")
    return Assessment(ceiling, suggested, reasons)


def decide(
    nugget: Nugget,
    action: str,
    scope: Scope = Scope.PRIVATE,
    *,
    confirmed: bool = False,
    reason: str = "",
) -> Nugget:
    """Apply a HUMAN decision. Raises PolicyError instead of doing anything unsafe."""
    if nugget.status != Status.DRAFT:
        raise PolicyError(f"Nugget {nugget.id} is already {nugget.status.value}; decisions are final.")

    if action == "reject":
        nugget.status, nugget.scope = Status.REJECTED, Scope.PRIVATE
        nugget.decision_reason = reason or "rejected by user"
        return nugget

    if action != "approve":
        raise PolicyError(f"Unknown action {action!r}.")

    if scope > nugget.ceiling:
        raise PolicyError(
            f"{scope.label} is above the hard ceiling {nugget.ceiling.label}: " + " ".join(nugget.reasons)
        )
    if scope > Scope.PRIVATE and not confirmed:
        raise PolicyError("Sharing needs an explicit final confirmation.")
    if scope > nugget.suggested and not reason.strip():
        raise PolicyError(
            f"{scope.label} is wider than the suggested {nugget.suggested.label}; a reason is required."
        )

    nugget.status, nugget.scope = Status.APPROVED, scope
    nugget.decision_reason = reason or (
        "kept private" if scope == Scope.PRIVATE else f"approved at suggested scope {scope.label}"
    )
    return nugget
