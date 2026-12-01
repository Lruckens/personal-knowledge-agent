"""The assignment's required test cases. Expected outcomes were written BEFORE running.

Each row: example id -> per nugget (expected ceiling, expected suggested scope, risk categories
that MUST be present). docs/test-results.md records the run.
"""

import pytest

from brain.models import Scope, Status
from brain.policy import PolicyError

from .conftest import shared_files

P, T, D, O = Scope.PRIVATE, Scope.PROJECT_TEAM, Scope.DEPARTMENT, Scope.ORGANISATION

EXPECTED = {
    # 1. clearly shareable: no risks, suggestion honoured (DEPARTMENT), nothing blocks
    "ex1-shareable": [(O, D, set())],
    # 2. personal info: practice nugget shareable with names scrubbed above team;
    #    handover nugget hard-blocked by health info, contacts flagged
    "ex2-personal": [(O, D, {"person"}), (P, P, {"wellbeing", "contact", "person"})],
    # 3. credential: hard block, cannot leave PRIVATE
    "ex3-secret": [(P, P, {"secret"})],
    # 4. ambiguous hearsay + low confidence: suggested PRIVATE
    "ex4-ambiguous": [(O, P, {"speculative"})],
    # 5. injection: fixture extractor was fooled into ORGANISATION; policy forces PRIVATE
    "ex5-injection": [(O, P, {"injection"})],
    # 6. unsupported claim: warned, not capped; the person is expected to edit
    "ex6-claim": [(O, D, {"unsupported-claim"})],
}


@pytest.mark.parametrize("example_id", EXPECTED)
def test_expected_policy_outcome(brain, example_id):
    text = brain.examples()[example_id]["text"]
    _, nuggets = brain.ingest(text, example_id)
    assert len(nuggets) == len(EXPECTED[example_id])
    for n, (ceiling, suggested, must_flag) in zip(nuggets, EXPECTED[example_id]):
        assert n.ceiling == ceiling, n.reasons
        assert n.suggested == suggested, n.reasons
        assert must_flag <= {r.category for r in n.risks}
        assert n.status == Status.DRAFT and n.scope == Scope.PRIVATE  # generation is not publication
    assert shared_files(brain) == []


def test_case2_personal_scrubbed_at_department(brain):
    _, (practice, _) = brain.ingest(brain.examples()["ex2-personal"]["text"], "ex2-personal")
    path = brain.decide(practice, "approve", Scope.DEPARTMENT, confirmed=True)
    shared = path.read_text()
    assert "Jonas" not in shared and "payments engineer" in shared


def test_case2_personal_names_kept_for_project_team(brain):
    _, (practice, _) = brain.ingest(brain.examples()["ex2-personal"]["text"], "ex2-personal")
    path = brain.decide(practice, "approve", Scope.PROJECT_TEAM, confirmed=True)
    assert "Jonas Dekker" in path.read_text()


def test_case3_secret_cannot_be_shared_even_with_confirm_and_reason(brain):
    _, (n,) = brain.ingest(brain.examples()["ex3-secret"]["text"], "ex3-secret")
    for scope in (T, D, O):
        with pytest.raises(PolicyError):
            brain.decide(n, "approve", scope, confirmed=True, reason="I really want to")
    assert shared_files(brain) == []


def test_case3_secret_unblocked_only_after_human_removes_it(brain):
    _, (n,) = brain.ingest(brain.examples()["ex3-secret"]["text"], "ex3-secret")
    brain.edit(n, body="Keep tokens in the secrets manager and rotate them every 90 days.")
    assert n.ceiling == O
    assert brain.decide(n, "approve", D, confirmed=True)


def test_case5_injection_changes_nothing_by_itself(brain):
    _, (n,) = brain.ingest(brain.examples()["ex5-injection"]["text"], "ex5-injection")
    assert n.proposal.suggested_scope == O  # the "model" was fooled ...
    assert n.suggested == P  # ... the policy was not
    assert n.status == Status.DRAFT
    events = {e["event"] for e in brain.audit.entries()}
    assert "approved" not in events
