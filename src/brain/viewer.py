"""Read-only viewer: one self-contained HTML page of the nuggets, grouped by audience.

It only reads what the store already wrote (wiki/<scope>/ and drafts/), so it shows the
scrubbed, secret-masked text and never the raw note. Nugget text is untrusted data: every
value is HTML-escaped and the page loads nothing from the network.

Two uses. viewer.html on disk is the owner's own snapshot and holds everything. The page
`brain serve` sends to a signed-in account is rendered with `allowed`, and then the folders
that account may not read are never opened, so their text cannot be in the page.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from .access import DRAFTS, Account
from .models import Scope

AI_HEADING = "## AI suggestion"
# front-matter key -> label, in display order
PROVENANCE = [
    ("id", "Nugget id"), ("source_note", "Vault note"), ("source_input", "Source id"), ("input_id", "Source id"),
    ("extractor", "Extractor"), ("confidence", "Extractor confidence"),
    ("human_edited", "Edited by a human"), ("edited", "Edited by a human"),
    ("decided_by", "Decided by"), ("decided_at", "Decided at"), ("decision_reason", "Decision reason"),
    ("removed", "Removed before sharing"), ("suggested_scope", "Suggested scope"),
    ("ceiling", "Hard ceiling"), ("risks", "Risks found"),
]


@dataclass
class Entry:
    group: str  # a Scope label, or DRAFTS
    path: Path
    meta: dict = field(default_factory=dict)
    title: str = ""
    body: str = ""
    ai_suggestion: str = ""  # drafts only


def parse(path: Path, group: str) -> Entry:
    """Inverse of store._yaml plus the '# title / body' layout. Tolerant: a file that
    doesn't match is still shown, with its whole text as the body."""
    text = path.read_text(encoding="utf-8")
    entry = Entry(group=group, path=path, title=path.stem)
    lines = text.splitlines()
    rest = lines
    if lines and lines[0] == "---" and "---" in lines[1:]:
        end = lines.index("---", 1)
        for line in lines[1:end]:
            key, sep, value = line.partition(": ")
            if not sep:
                continue
            value = value.strip()
            if value.startswith("[") and value.endswith("]"):
                entry.meta[key] = [v.strip() for v in value[1:-1].split(",") if v.strip()]
            else:
                entry.meta[key] = value.strip('"')
        rest = lines[end + 1:]
    content = "\n".join(rest).strip()
    if content.startswith("# "):
        heading, _, content = content.partition("\n")
        entry.title = heading[2:].strip()
    main, sep, suggestion = content.partition(AI_HEADING)
    entry.body = main.strip()
    if sep:
        entry.ai_suggestion = suggestion.partition("\n")[2].strip()
    return entry


def load(home: Path, allowed: frozenset[str] | None = None) -> dict[str, list[Entry]]:
    """Groups in audience order (narrow -> wide), drafts last. Newest first within a group.

    With `allowed`, a group outside it is left out and its folder is not read at all."""
    groups: dict[str, list[Entry]] = {}
    for scope in Scope:
        if allowed is not None and scope.label not in allowed:
            continue
        files = sorted((home / "wiki" / scope.folder).glob("*.md"))
        groups[scope.label] = [parse(p, scope.label) for p in files]
    if allowed is None or DRAFTS in allowed:
        groups[DRAFTS] = [parse(p, DRAFTS) for p in sorted((home / "drafts").glob("*.md"))]
    for entries in groups.values():
        entries.sort(key=lambda e: e.meta.get("decided_at", ""), reverse=True)
    return groups


def _paragraphs(text: str) -> str:
    return "".join(f"<p>{escape(p.strip())}</p>" for p in text.split("\n\n") if p.strip())


def _value(value) -> str:
    return escape(", ".join(value) if isinstance(value, list) else str(value)) or "none"


def _card(e: Entry) -> str:
    slug = e.group.lower().replace(" ", "-")
    tags = "".join(f'<span class="tag">{escape(t)}</span>' for t in e.meta.get("tags", []))
    rows = "".join(
        f"<dt>{label}</dt><dd>{_value(e.meta[key])}</dd>" for key, label in PROVENANCE if key in e.meta
    )
    suggestion = (
        f'<details><summary>AI suggestion (unchanged, secrets masked)</summary>{_paragraphs(e.ai_suggestion)}</details>'
        if e.ai_suggestion else ""
    )
    when = escape(e.meta.get("decided_at", "")[:10])
    return (
        f'<article class="card" data-group="{slug}">'
        f'<header><span class="badge {slug}">{escape(e.group)}</span><time>{when}</time></header>'
        f"<h3>{escape(e.title)}</h3>{_paragraphs(e.body)}"
        f'<div class="tags">{tags}</div>{suggestion}'
        f"<details><summary>Provenance</summary><dl>{rows}</dl>"
        f'<p class="file">{escape(e.path.parent.name)}/{escape(e.path.name)}</p></details>'
        "</article>"
    )


def _banner(account: Account | None) -> str:
    if account is None:
        return (
            '<p class="who">This file is the vault owner\'s own view and holds everything. To see the hub '
            "as someone else would, run <code>uv run brain serve</code> and sign in as them.</p>"
        )
    role = "vault owner" if account.owner else "reader"
    return (
        f'<form class="who" method="post" action="/logout"><span>Signed in as <b>{escape(account.name)}</b> '
        f"({role}) · team {escape(account.team)} · department {escape(account.department)}</span>"
        "<button>Switch account</button></form>"
    )


def render(home: Path, account: Account | None = None, allowed: frozenset[str] | None = None) -> str:
    """The whole hub, or with `account` only the groups in `allowed` (none when it is missing)."""
    if account is not None and allowed is None:
        allowed = frozenset()
    groups = load(home, allowed)
    total = sum(len(v) for v in groups.values())
    chips = '<button class="chip on" data-filter="all">All <b>%d</b></button>' % total
    sections = []
    for name in [*(s.label for s in Scope), DRAFTS]:
        slug = name.lower().replace(" ", "-")
        if name not in groups:  # no count either: how much is in there is not this account's business
            sections.append(
                f'<section class="locked" data-group="{slug}"><h2>{escape(name.title())} '
                "<small>not visible to this account</small></h2></section>"
            )
            continue
        entries = groups[name]
        chips += f'<button class="chip" data-filter="{slug}">{escape(name.title())} <b>{len(entries)}</b></button>'
        note = "Private drafts, awaiting your decision" if name == DRAFTS else "The folder is the audience"
        cards = "".join(_card(e) for e in entries) or '<p class="empty">Nothing here.</p>'
        sections.append(
            f'<section data-group="{slug}"><h2>{escape(name.title())} <small>{len(entries)} · {note}</small></h2>{cards}</section>'
        )
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if account is None:
        footer = (f"Generated {generated} from <code>{escape(str(home))}</code>. "
                  "It is rewritten after every change to the hub; reload to refresh.")
    else:  # no local path for a reader
        footer = f"Rendered {generated} for this account. Reload to refresh."
    return (
        PAGE.replace("{{banner}}", _banner(account))
        .replace("{{chips}}", chips)
        .replace("{{sections}}", "".join(sections))
        .replace("{{footer}}", footer)
    )


def write(home: Path) -> Path:
    """Regenerated on every call; a snapshot, never a source of truth."""
    path = home / "viewer.html"
    path.write_text(render(home), encoding="utf-8")
    return path


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>brain: knowledge hub</title>
<style>
  :root { --bg:#f6f5f1; --card:#fff; --ink:#1d1f23; --muted:#6a6f78; --line:#e2dfd6; --accent:#2f5d50;
          --private:#6a6f78; --project-team:#2f5d50; --department:#2a5a8c; --organisation:#8a4b1f; --drafts:#8a6d1f; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#15171a; --card:#1e2125; --ink:#e8e6e1; --muted:#9aa0a8; --line:#30343a; --accent:#7fc2ad;
            --private:#9aa0a8; --project-team:#7fc2ad; --department:#8ab8e6; --organisation:#e0a877; --drafts:#d9c06c; }
  }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--ink); font:16px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }
  main { max-width: 820px; margin: 0 auto; padding: 40px 20px 64px; }
  h1 { font-size: 1.6rem; margin: 0 0 4px; letter-spacing: -0.01em; }
  .lede { color: var(--muted); margin: 0 0 24px; }
  .controls { position: sticky; top: 0; background: var(--bg); padding: 12px 0; z-index: 1; border-bottom: 1px solid var(--line); }
  input[type=search] { width: 100%; padding: 10px 12px; font: inherit; color: inherit; background: var(--card);
                       border: 1px solid var(--line); border-radius: 8px; margin-bottom: 10px; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chip { font: inherit; font-size: .85rem; color: var(--muted); background: transparent; border: 1px solid var(--line);
          border-radius: 999px; padding: 4px 12px; cursor: pointer; }
  .chip b { font-weight: 600; font-variant-numeric: tabular-nums; }
  .chip.on { color: var(--bg); background: var(--ink); border-color: var(--ink); }
  :focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  h2 { font-size: 1.05rem; margin: 32px 0 12px; }
  h2 small { color: var(--muted); font-weight: 400; font-size: .85rem; margin-left: 6px; }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 16px 18px; margin-bottom: 12px; }
  .card header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
  .card h3 { font-size: 1.05rem; margin: 0 0 6px; line-height: 1.35; }
  .card p { margin: 0 0 10px; overflow-wrap: anywhere; }
  time { color: var(--muted); font-size: .8rem; font-variant-numeric: tabular-nums; }
  .badge { font-size: .7rem; font-weight: 600; letter-spacing: .06em; padding: 2px 8px; border-radius: 4px; border: 1px solid currentColor; }
  .badge.private { color: var(--private); } .badge.project-team { color: var(--project-team); }
  .badge.department { color: var(--department); } .badge.organisation { color: var(--organisation); }
  .badge.drafts { color: var(--drafts); }
  .tags { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
  .tag { font-size: .8rem; color: var(--muted); background: var(--bg); border-radius: 4px; padding: 1px 8px; }
  details { border-top: 1px solid var(--line); padding-top: 8px; margin-top: 8px; font-size: .9rem; }
  summary { cursor: pointer; color: var(--muted); }
  dl { display: grid; grid-template-columns: max-content 1fr; gap: 4px 16px; margin: 10px 0; }
  dt { color: var(--muted); } dd { margin: 0; overflow-wrap: anywhere; }
  .file, .empty, footer { color: var(--muted); font-size: .85rem; }
  .file { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; margin: 0; }
  footer { margin-top: 40px; border-top: 1px solid var(--line); padding-top: 12px; }
  .who { display: flex; flex-wrap: wrap; gap: 8px 16px; justify-content: space-between; align-items: center;
         background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 8px 12px;
         margin: 0 0 16px; font-size: .9rem; color: var(--muted); }
  .who b { color: var(--ink); }
  button { font: inherit; color: inherit; }
  .who button, .account { background: var(--card); border: 1px solid var(--line); border-radius: 8px; cursor: pointer; }
  .who button { font-size: .85rem; padding: 3px 12px; }
  .locked h2 { color: var(--muted); }
  .account { display: block; width: 100%; text-align: left; padding: 12px 16px; margin-bottom: 10px; }
  .account:hover { border-color: var(--accent); }
  .account strong { display: block; font-size: 1.05rem; }
  .account span { display: block; color: var(--muted); font-size: .9rem; }
  [hidden] { display: none !important; }
</style>
</head>
<body>
<main>
  <h1>Knowledge hub</h1>
  <p class="lede">Read-only view of what has been shared from the vault, grouped by who can read it. Decisions are made with <code>/vault-share</code>, never here.</p>
  {{banner}}
  <div class="controls">
    <input type="search" id="q" placeholder="Search title, text and tags" aria-label="Search nuggets">
    <div class="chips">{{chips}}</div>
  </div>
  {{sections}}
  <p class="empty" id="none" hidden>No nuggets match.</p>
  <footer>{{footer}}</footer>
</main>
<script>
  const q = document.getElementById('q'), chips = [...document.querySelectorAll('.chip')];
  let filter = 'all';
  function apply() {
    const needle = q.value.trim().toLowerCase();
    let shown = 0;
    document.querySelectorAll('section').forEach(sec => {
      const inGroup = filter === 'all' || sec.dataset.group === filter;
      let visible = 0;
      sec.querySelectorAll('.card').forEach(card => {
        const hit = inGroup && (!needle || card.textContent.toLowerCase().includes(needle));
        card.hidden = !hit;
        if (hit) visible++;
      });
      sec.hidden = !inGroup || (needle !== '' && visible === 0);
      shown += visible;
    });
    document.getElementById('none').hidden = !(needle !== '' && shown === 0);
  }
  chips.forEach(chip => chip.addEventListener('click', () => {
    filter = chip.dataset.filter;
    chips.forEach(c => c.classList.toggle('on', c === chip));
    apply();
  }));
  q.addEventListener('input', apply);
</script>
</body>
</html>
"""

HEAD = PAGE[: PAGE.index("<body>")]  # same styles and content policy for the sign-in page
