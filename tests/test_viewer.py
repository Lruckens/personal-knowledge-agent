"""The viewer is read-only and treats nugget text as untrusted data."""

from brain import viewer
from brain.cli import main
from brain.models import Scope


def _approve(brain, example_id, scope):
    _, nuggets = brain.ingest(brain.examples()[example_id]["text"], example_id)
    brain.decide(nuggets[0], "approve", scope, confirmed=True, reason="test")
    return nuggets


def test_groups_nuggets_by_audience_with_provenance(brain):
    (n,) = _approve(brain, "ex1-shareable", Scope.PROJECT_TEAM)
    groups = viewer.load(brain.store.home)
    assert [e.meta["id"] for e in groups["PROJECT TEAM"]] == [n.id]
    assert groups["DEPARTMENT"] == [] and groups["ORGANISATION"] == []
    entry = groups["PROJECT TEAM"][0]
    assert entry.title == n.title
    assert entry.meta["tags"] == n.tags
    assert entry.meta["decided_by"] == "user"
    html = viewer.render(brain.store.home)
    assert n.title in html and "Provenance" in html


def test_undecided_nuggets_show_as_private_drafts(brain):
    _, nuggets = brain.ingest(brain.examples()["ex2-personal"]["text"], "ex2-personal")
    groups = viewer.load(brain.store.home)
    assert len(groups[viewer.DRAFTS]) == len(nuggets)
    assert all(not groups[s.label] for s in Scope)
    assert groups[viewer.DRAFTS][0].ai_suggestion


def test_nugget_text_is_escaped(brain):
    _, nuggets = brain.ingest(brain.examples()["ex1-shareable"]["text"], "ex1-shareable")
    brain.edit(nuggets[0], '<script>alert(1)</script>', 'Body with <img src=x onerror=alert(1)> inside.', None)
    html = viewer.render(brain.store.home)
    assert "<script>alert(1)</script>" not in html and "<img src=x" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_secret_never_reaches_the_page(brain):
    text = brain.examples()["ex3-secret"]["text"]
    brain.ingest(text, "ex3-secret")
    html = viewer.render(brain.store.home)
    from brain.scrub import mask_secrets
    masked, found = mask_secrets(text)
    assert found, "example should contain a secret"
    for line in text.splitlines():
        if line not in masked:  # a line the masker changed holds the secret
            assert line not in html


def test_view_command_writes_page_and_changes_nothing_else(brain, capsys):
    _approve(brain, "ex1-shareable", Scope.PROJECT_TEAM)
    home = brain.store.home
    before = {p: p.read_bytes() for p in home.rglob("*") if p.is_file()}
    assert main(["--home", str(home), "view", "--no-open"]) == 0
    after = {p: p.read_bytes() for p in home.rglob("*") if p.is_file()}
    assert (home / "viewer.html").exists()
    after.pop(home / "viewer.html")
    assert after == before
