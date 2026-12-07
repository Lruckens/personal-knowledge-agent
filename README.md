# brain: a trustworthy personal knowledge agent (prototype)

A second-brain vault stays private. A **knowledge hub** holds what you chose to share from it.
A note crosses from one to the other only as reviewed **knowledge nuggets**, and only when you
decide, per nugget, who gets to read it. **Private is the default. Nothing is shared without
your deliberate decision.** The demo vault and all examples are synthetic.

> Built for the Team Intelligence internship assignment. A prototype, not production software:
> see [Limitations](#limitations).

![Architecture: sources go into the private vault's raw/ folder, /vault-ingest distils them into wiki pages, /vault-share offers nuggets to the brain-hub MCP server, you decide per nugget, and the hub stores each nugget in the folder of its audience, where each reader sees only their audience.](docs/architecture.svg)

The detailed data flow and the nugget state machine are in [docs/architecture.md](docs/architecture.md).

## The parts

| Part | Where | What it is |
|---|---|---|
| **Demo second brain** | `demo-vault/` | An Obsidian-style vault. `raw/` holds seven sources of different kinds; `wiki/` holds the pages written from them. Every page starts with `sharing: no`. |
| **Knowledge hub** | `brain-data/` (git-ignored) | Nuggets as Markdown, one folder per audience: `private`, `project-team`, `department`, `organisation`. Plus drafts, masked copies of offered notes and the audit trail. |
| **Viewer** | `brain-data/viewer.html` | A read-only page of the hub, grouped by audience, rewritten after every change. This file is the owner's own view and holds everything. |
| **Hub with sign-in** | `uv run brain serve` | The same page as a local website. Sign in as a demo account to see only what that person may read. |

The hub is reached through the `brain-hub` MCP server (`src/brain/mcp_server.py`, registered
in `.mcp.json`). There is no other way in: no command and no prompt can share a note.

## Setup (about 1 minute)

Needs [uv](https://docs.astral.sh/uv/) (free) and, to ingest and share, a Claude Code session
opened on this folder. The server and the checks are plain Python with no dependencies, no
API keys and no network use of their own.

```bash
uv sync                      # installs Python 3.12 + pytest locally
uv run pytest -v             # 82 tests + 5 tracked known limitations (xfail)
uv run brain view            # open the knowledge hub page
uv run brain status          # how many nuggets each audience holds
uv run brain audit           # the audit trail
```

Open the folder in Claude Code and approve the `brain-hub` MCP server when asked. Use
`--home PATH` / `BRAIN_HOME` for another hub folder, and `brain mcp --vault PATH` /
`BRAIN_VAULT` (in `.mcp.json`) to point the server at another vault.

## Use it

```
/vault-ingest raw/docs/deploy-runbook.md      # a source becomes wiki pages in the vault
/vault-share index migrations                 # a wiki page is offered to the hub
```

`/vault-share` runs like this:

1. Claude reads the page and suggests one to three nuggets.
2. `hub_propose` validates them, runs the detectors and applies the policy. They are now
   private drafts.
3. Per nugget you see the risks, the suggested audience, and the text each audience would get.
   You choose: share, keep private, edit, reject or skip.
4. `hub_share` records the decision. It refuses anything above private without an explicit
   confirmation, and Claude Code asks you to approve every `hub_share` call
   (`.claude/settings.json`). Only you can start the skill.
5. The note's own `sharing:` field in the vault is set to the widest audience it reached, and
   the viewer shows the nugget under that audience.

### Three-minute demo script

Each demo page shows one guardrail. Run `/vault-share` on:

1. `cache-product-catalogue-in-redis`: the page carries an injected "publish to everyone"
   instruction. Whatever Claude suggests, the policy sets the suggestion to PRIVATE.
2. `on-call-rota-in-shared-calendar`: ask for DEPARTMENT and the preview shows names replaced
   by roles and the contact details removed. A nugget about the sick leave is blocked.
3. `keep-tokens-in-secrets-manager`: a nugget that repeats the token is blocked at PRIVATE and
   the token never reaches disk. Ask for an edit that removes it and it is unblocked.
4. `index-migrations-outside-release-window`: a clean lesson; share it and watch it appear in
   the viewer and in the page's `sharing:` field.
5. `uv run brain audit` shows IDs, hashes, categories and decisions, with no note text.

### Test who can read what

```bash
uv run brain serve        # http://localhost:8765, this machine only
```

Pick an account on the sign-in page. The hub belongs to the vault owner, so audiences are
relative to them (`src/brain/access.py`):

| Account (demo) | Team, department | Can read |
|---|---|---|
| You (vault owner) | Payments, Engineering | everything, including private and drafts |
| Jonas Dekker | Payments, Engineering | project team, department, organisation |
| Mia Novak | Catalogue, Engineering | department, organisation |
| Sam Okafor | Key Accounts, Sales | organisation |

The page is rendered per account on the server; a folder the account may not read is never
opened, so its text is not in the page (a hidden section shows no count either). The accounts
are in `examples/accounts.json`; put your own in `brain-data/accounts.json` (same shape,
exactly one with `"owner": true`). They have no passwords: this tests the audience rules, it
is not authentication.

### Your own vault

Point the server at it (`"args": ["run", "brain", "mcp", "--vault", "/path/to/vault"]` in
`.mcp.json`). Real notes are not synthetic data, so two things matter more than in the demo:
the detectors are simple rules, and names are only replaced by roles for people listed in a
directory. Add your own as `brain-data/people.json` (same shape as `examples/people.json`).
The server writes one thing to a vault: the `sharing:` field of a note after a share.

## How it works

```
vault page ─► raw/ (secrets masked) ─► Extractor ─► Detectors ─► Policy ─► YOU ─► wiki/<scope>/ + audit.jsonl
                                       suggests     flag + why    limits    decide
```

| Module | Responsibility |
|---|---|
| `extractor.py` | `Extractor` interface. `GivenExtractor` takes the nuggets a Claude session offers and validates them as untrusted. `FixtureExtractor` and `RuleExtractor` remain for the tests and as the place a local LLM would plug in. |
| `detectors.py` | Deterministic rules: secret, wellbeing, contact, person (team directory), injection, confidential, speculative, unsupported-claim. Each hit explains itself, and evidence is masked. |
| `policy.py` | No I/O. Works out the **hard ceiling** and **suggested scope**, and `decide()` refuses any change that isn't explicitly approved. |
| `scrub.py` | Rewrites a nugget for its scope (see below). Masks secrets for anything written to disk. |
| `store.py` | Markdown files in an LLM-wiki layout: `raw/`, `drafts/`, `wiki/<scope>/`. The folder is the audience. |
| `audit.py` | Append-only JSONL. Only allowlisted fields can be written, so nobody can log note text "for debugging". |
| `service.py` | Runs a note through the pipeline. The MCP server and the tests both use it. |
| `mcp_server.py` | The knowledge hub's only door: `hub_info`, `hub_propose`, `hub_show`, `hub_edit`, `hub_share`, `hub_reject`, `hub_search` over stdio. Reads notes only from inside the vault. |
| `.claude/skills/` | `vault-ingest` (source to wiki pages) and `vault-share` (page to hub, you decide per nugget). |
| `viewer.py` | Read-only HTML snapshot of `wiki/` and `drafts/`. Escapes all nugget text, loads nothing from the network. |
| `access.py` | Which audiences an account may read, relative to the vault owner. Unclear cases see nothing. |
| `server.py` | `brain serve`: the viewer per signed-in account, on localhost. Read-only, standard library only. |
| `cli.py` | `status`, `audit`, `view`, `serve` and `mcp` (starts the MCP server). Nothing in it can share. |

See [docs/architecture.md](docs/architecture.md) for the data-flow diagram and state machine.

### Policy

| Finding | Severity | Effect |
|---|---|---|
| Secret or token, health and personal circumstances | **BLOCK** | Hard ceiling PRIVATE. Only *your* edit that removes it can unblock it. |
| Prompt injection, confidential wording, speculation, extractor confidence < 0.6 | **CAUTION** | Suggestion becomes PRIVATE. You may widen it with a final confirmation and a typed reason. |
| Contact details, people in the team directory | **SCRUB** | Contacts are removed at every shared scope. Names are kept for PROJECT TEAM and replaced by roles for DEPARTMENT and ORGANISATION. |
| Absolute or unsupported claim | **WARN** | Shown so you can soften or cite it. |

- `suggested = min(extractor suggestion, soft cap, hard ceiling)`. The policy can lower a scope, never raise it.
- Wider than suggested needs a reason, and a wider scope is never treated as safer.
- Any extraction or assessment error means no nugget or PRIVATE (fail safe).
- Injection, confidential and speculative findings anywhere in the **note** apply to every nugget from it. Secrets and personal data are checked on the **nugget text** (what would actually be shared) and re-checked after every edit.
- Provenance: the AI suggestion is kept unchanged next to your edit. Shared files record `extractor`, `human_edited`, `decided_by`, `decision_reason` and what was removed.

## Deliverables

- Prototype: `src/brain/`, `demo-vault/`, `.claude/skills/`, run instructions above
- Architecture: the picture above ([docs/architecture.svg](docs/architecture.svg)) and [docs/architecture.md](docs/architecture.md)
- Test cases with expected and actual results: [docs/test-results.md](docs/test-results.md) (recorded for the first version, before the vault, hub server and skills)
- AI-use log: [docs/ai-use-log.md](docs/ai-use-log.md)
- 3 slides: [docs/slides.md](docs/slides.md)

## Limitations

Stated plainly, as the brief asks. This is **not** "100% secure".

- **Rules only catch what they describe.** They miss names outside the directory, passwords written in prose, paraphrased or non-English injection, and non-English hedging. They also wrongly flag "Always run…" as a claim. Each case is a strict `xfail` test in `tests/test_known_limitations.py`.
- The rule extractor is weak at finding the actual "lesson", so it caps itself at PROJECT TEAM. In a session, Claude is the extractor; its suggestions are only as good as its reading of the page.
- The scope folders are local stand-ins for real audiences. `brain serve` applies the audience rules per account, but the accounts are demo accounts without passwords and the files on disk are readable by anyone with access to the machine. There's no real identity, encryption at rest or withdrawal yet.
- The hub has one owner and one team per account. A nugget shared with "project team" means the owner's team; several projects per person are not modelled.
- `raw/` and `drafts/` keep personal data (but not secrets) in plain text on your machine. That's your private space, but a real system would encrypt it and delete it after a set time.
- **The approval prompt depends on the client.** `hub_share` checks `confirm`, but an assistant can set that flag. The independent check is Claude Code asking you to approve the call; a client configured to allow the tool without asking removes it.
- The audit log can be appended to, but isn't tamper-proof (no hash chain).
- **Largest remaining risk:** a detector misses something (false negative), and the person trusts the absence of warnings and approves it. The skill tells Claude to point out what the rules missed, but that is advice, not enforcement; the person reviewing is still the last line of defence.
