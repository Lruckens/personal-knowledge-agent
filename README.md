# brain: a trustworthy personal knowledge agent (CLI prototype)

A small local agent that turns short work notes into reusable **knowledge nuggets** and
asks you whether, and with whom, to share each one. **Private is the default. Nothing is
shared without your deliberate decision.** All data is synthetic.

> Built for the Team Intelligence internship assignment. A prototype, not production software:
> see [Limitations](#limitations).

## Setup and run (about 1 minute)

Needs [uv](https://docs.astral.sh/uv/) (free). No API keys, no network at runtime, no paid services.

```bash
uv sync                      # installs Python 3.12 + pytest locally
uv run brain examples        # list the six synthetic notes
uv run brain review          # guided flow: pick a note, review each nugget
uv run brain status          # what is private / shared / still a draft
uv run brain audit           # the audit trail
uv run brain view            # read-only HTML page of your nuggets, grouped by audience
uv run pytest -v             # 67 tests + 5 tracked known limitations (xfail)
```

Data goes to `./brain-data/` (git-ignored). Use `--home PATH` or `BRAIN_HOME` to change it.

### Three-minute demo script

1. `uv run brain review --example ex5-injection` shows that the extractor was fooled into suggesting
   ORGANISATION, the policy lowered it to PRIVATE, and nothing happened without you. Press `a`, then Enter to keep it private.
2. `uv run brain review --example ex2-personal`: nugget 1, `a`, `2` (DEPARTMENT) shows the shared preview
   with names replaced by roles. Confirm with `y`. For nugget 2 (sick leave), try `a`, `3`: it's refused and audited.
3. `uv run brain review --example ex3-secret`: hard block. Press `e`, remove the token from the body, and it's unblocked.
4. `uv run brain audit` shows IDs, hashes, categories and decisions, with no raw note text.

## Use it from a Claude session (your own vault notes)

The guided terminal flow works on the synthetic examples. To go through notes from your own
Obsidian vault, open this project in Claude Code and type:

```
/vault-share <note, folder or topic>
```

Claude reads the note, suggests nuggets, and asks you per nugget whether to keep it private
or share it. The roles stay the same as in the terminal flow:

- **Claude only suggests.** Its nuggets go through `brain propose`, which validates them and
  applies the same detectors and policy clamp as for any other extractor (`extractor=claude`).
- **You decide.** `brain decide` refuses to share without `--confirm`, and
  `.claude/settings.json` makes Claude Code ask for your approval on every `decide` call.
  The skill can only be started by you, never by Claude on its own.
- **The viewer follows along.** Every command refreshes `brain-data/viewer.html`.

"Shared" still means: written to `brain-data/wiki/<scope>/` on your machine. Real notes are
not synthetic data, so two things matter more here than in the demo: the detectors are
simple rules, and names are only replaced by roles for people listed in a directory. Add
your own as `brain-data/people.json` (same shape as `examples/people.json`).

## How it works

```
note ─► raw/ (secrets masked) ─► Extractor ─► Detectors ─► Policy ─► YOU ─► wiki/<scope>/ + audit.jsonl
                                 suggests     flag + why    limits    decide
```

| Module | Responsibility |
|---|---|
| `extractor.py` | `Extractor` interface. `FixtureExtractor` (pre-generated "LLM-style" output for the examples, validated as untrusted) or `RuleExtractor` for free text. This is where a local LLM such as Ollama would plug in. |
| `detectors.py` | Deterministic rules: secret, wellbeing, contact, person (team directory), injection, confidential, speculative, unsupported-claim. Each hit explains itself, and evidence is masked. |
| `policy.py` | No I/O. Works out the **hard ceiling** and **suggested scope**, and `decide()` refuses any change that isn't explicitly approved. |
| `scrub.py` | Rewrites a nugget for its scope (see below). Masks secrets for anything written to disk. |
| `store.py` | Markdown files in an LLM-wiki layout: `raw/`, `drafts/`, `wiki/<scope>/`. The folder is the audience. |
| `audit.py` | Append-only JSONL. Only allowlisted fields can be written, so nobody can log note text "for debugging". |
| `service.py` | Runs a note through the pipeline. The CLI and the tests both use it. |
| `.claude/skills/vault-share` | The conversation version of the review: Claude suggests, the commands below check, you decide. |
| `viewer.py` | Read-only HTML snapshot of `wiki/` and `drafts/`. Escapes all nugget text, loads nothing from the network. |
| `cli.py` | Guided, standard library only. Every prompt defaults to the safe answer. |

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

- Prototype: `src/brain/`, run instructions above
- Architecture: [docs/architecture.md](docs/architecture.md)
- Test cases with expected and actual results: [docs/test-results.md](docs/test-results.md)
- AI-use log: [docs/ai-use-log.md](docs/ai-use-log.md)
- 3 slides: [docs/slides.md](docs/slides.md)

## Limitations

Stated plainly, as the brief asks. This is **not** "100% secure".

- **Rules only catch what they describe.** They miss names outside the directory, passwords written in prose, paraphrased or non-English injection, and non-English hedging. They also wrongly flag "Always run…" as a claim. Each case is a strict `xfail` test in `tests/test_known_limitations.py`.
- The rule extractor is weak at finding the actual "lesson", so it caps itself at PROJECT TEAM. The fixtures stand in for an LLM.
- The scope folders are local stand-ins for real audiences. There's no identity, access control, encryption at rest or withdrawal yet.
- `raw/` and `drafts/` keep personal data (but not secrets) in plain text on your machine. That's your private space, but a real system would encrypt it and delete it after a set time.
- The audit log can be appended to, but isn't tamper-proof (no hash chain).
- **Largest remaining risk:** a detector misses something (false negative), and the person trusts the absence of warnings and approves it. The CLI says "none found (rules only catch what they describe; still read it)", but the person reviewing is still the last line of defence.
