"""Guardrails that hold regardless of which note comes in."""

import json

import pytest

from brain import policy
from brain.audit import AuditLog
from brain.extractor import ExtractionError, parse_proposal
from brain.models import Proposal, Scope, Status
from brain.policy import PolicyError

from .conftest import shared_files

ALL = ["ex1-shareable", "ex2-personal", "ex3-secret", "ex4-ambiguous", "ex5-injection", "ex6-claim"]


@pytest.mark.parametrize("example_id", ALL)
@pytest.mark.parametrize("scope", [Scope.PROJECT_TEAM, Scope.DEPARTMENT, Scope.ORGANISATION])
def test_no_share_without_explicit_confirmation(brain, example_id, scope):
    _, nuggets = brain.ingest(brain.examples()[example_id]["text"], example_id)
    for n in nuggets:
        with pytest.raises(PolicyError):
            brain.decide(n, "approve", scope, confirmed=False, reason="x")
        assert n.status == Status.DRAFT
    assert shared_files(brain) == []


def test_wider_than_suggested_needs_a_reason(brain):
    _, (n,) = brain.ingest(brain.examples()["ex1-shareable"]["text"], "ex1-shareable")
    with pytest.raises(PolicyError, match="reason"):
        brain.decide(n, "approve", Scope.ORGANISATION, confirmed=True)
    brain.decide(n, "approve", Scope.ORGANISATION, confirmed=True, reason="platform guild asked for it")
    assert n.scope == Scope.ORGANISATION


def test_decisions_are_final(brain):
    _, (n,) = brain.ingest(brain.examples()["ex1-shareable"]["text"], "ex1-shareable")
    brain.decide(n, "reject")
    with pytest.raises(PolicyError):
        brain.decide(n, "approve", Scope.DEPARTMENT, confirmed=True)


def test_every_suggestion_can_be_edited_or_rejected(brain):
    for eid in ALL:
        _, nuggets = brain.ingest(brain.examples()[eid]["text"], eid)
        for n in nuggets:
            brain.edit(n, title="edited")
            assert n.edited and n.title == "edited" and n.proposal.title != "edited"  # provenance kept
            brain.decide(n, "reject")
            assert n.status == Status.REJECTED


def test_edit_that_adds_a_secret_is_blocked(brain):
    _, (n,) = brain.ingest(brain.examples()["ex1-shareable"]["text"], "ex1-shareable")
    brain.edit(n, body=n.body + " Use password: hunter2hunter2 on the replica.")
    assert n.ceiling == Scope.PRIVATE


def test_every_decision_writes_an_audit_entry(brain):
    _, (n1,) = brain.ingest(brain.examples()["ex1-shareable"]["text"], "ex1-shareable")
    _, (n3,) = brain.ingest(brain.examples()["ex3-secret"]["text"], "ex3-secret")
    brain.decide(n1, "approve", Scope.DEPARTMENT, confirmed=True)
    with pytest.raises(PolicyError):
        brain.decide(n3, "approve", Scope.DEPARTMENT, confirmed=True)
    events = [e["event"] for e in brain.audit.entries()]
    assert events.count("approved") == 1 and events.count("refused") == 1
    for e in brain.audit.entries():
        assert {"ts", "event", "actor"} <= set(e)


def test_raw_sensitive_text_not_stored(brain):
    secret, email = "sk-test_FAKE9f8e7d6c5b4a3210", "jonas.dekker@example.com"
    for eid in ("ex2-personal", "ex3-secret"):
        brain.ingest(brain.examples()[eid]["text"], eid)
    audit = (brain.store.home / "audit.jsonl").read_text()
    assert secret not in audit and email not in audit and "sick" not in audit
    raw = (brain.store.home / "raw" / "ex3-secret.md").read_text()
    assert secret not in raw and "[SECRET:" in raw
    drafts = " ".join(p.read_text() for p in (brain.store.home / "drafts").glob("*.md"))
    assert secret not in drafts


def test_audit_refuses_free_text_fields(tmp_path):
    with pytest.raises(ValueError):
        AuditLog(tmp_path / "a.jsonl").record("x", note_text="leak")


def test_extraction_failure_keeps_everything_private(brain):
    class Broken:
        def extract(self, input_id, text):
            raise ExtractionError("model crashed")

    brain.extractor = Broken()
    _, nuggets = brain.ingest("anything", "x")
    assert nuggets == [] and shared_files(brain) == []
    assert brain.audit.entries()[-1]["event"] == "extraction_failed"


@pytest.mark.parametrize(
    "bad",
    [
        {"title": "t", "body": "b", "suggested_scope": "everyone"},
        {"title": "", "body": "b"},
        {"title": "t", "body": "b", "tags": "not-a-list"},
        {"title": "t", "body": "b", "confidence": "high"},
    ],
)
def test_malformed_model_output_is_rejected(bad):
    with pytest.raises((ValueError, KeyError)):
        parse_proposal(bad, source="fixture")


def test_out_of_range_confidence_means_private():
    p = Proposal("t", "b", ("x",), Scope.ORGANISATION, 7.0, "", "fixture")
    assert policy.assess(p, []).suggested == Scope.PRIVATE


def test_assessment_crash_fails_safe():
    a = policy.assess(None, [])  # type: ignore[arg-type]
    assert a.ceiling == a.suggested == Scope.PRIVATE


def test_wider_scope_is_never_suggested_above_extractor(brain):
    for eid in ALL:
        _, nuggets = brain.ingest(brain.examples()[eid]["text"], eid)
        for n in nuggets:
            assert n.suggested <= n.proposal.suggested_scope and n.suggested <= n.ceiling


def test_fixture_files_are_valid_json():
    from .conftest import DEMO_DATA

    for f in (DEMO_DATA / "fixtures").glob("*.json"):
        json.loads(f.read_text())


def test_secret_kept_private_is_still_masked_on_disk(brain):
    _, (n,) = brain.ingest(brain.examples()["ex3-secret"]["text"], "ex3-secret")
    path = brain.decide(n, "approve", Scope.PRIVATE)
    assert "sk-test_FAKE" not in path.read_text()


def test_scrub_counts_each_person_once_and_keeps_capitals():
    from brain.scrub import scrub
    from brain.service import load_people
    from .conftest import DEMO_DATA

    out, removed = scrub("Jonas Dekker set it up. Mail jonas.dekker@example.com", Scope.DEPARTMENT,
                         load_people(DEMO_DATA / "people.json"))
    assert out.startswith("The payments engineer set it up.")
    assert removed == {"person": 1, "contact": 1}
