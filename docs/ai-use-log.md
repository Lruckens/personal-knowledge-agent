# AI-use log

**Tool:** Claude Code (Claude Opus 5.5) in the Claude desktop app. It generated nearly all the code,
tests and docs. **I** made every design and policy decision up front, in several rounds of
explicit choices, before any code was written. Then I reviewed the output.

## What the AI generated

All modules in `src/brain/`, the examples and fixtures, the test suite, and drafts of these docs.

## 1. A spec that materially improved the generated code

Before any code, I fixed the policy as a written spec: *secrets and wellbeing = hard block;
injection, confidential and speculation = soft cap at PRIVATE, widening needs a confirmation and a typed reason;
the extractor's scope is clamped, never trusted; approve plus scope then a final y/N defaulting to No; detectors run on
the nugget text, but note-level cautions taint every nugget.*
Result: `policy.py` came out as a pure function with a separate `decide()` gate that re-checks
everything. So a UI bug can't share anything, and the policy is tested without the file system.

## 2. Defects in AI-generated code that were found and fixed

| ID | Defect | How it was found | Fix |
|---|---|---|---|
| D1 | `drafts/` stored the AI suggestion word for word, **including the API token**, although `raw/` and the audit were clean | The test for "no raw sensitive text" I asked for failed on the first run | Mask secrets on every write and on screen |
| D2 | Approving a blocked nugget as PRIVATE wrote the secret to `wiki/private/` | Code review after D1 ("where else does text hit disk?") | Mask on publish. New regression test |
| D3 | Scrub counted one person twice and produced a sentence starting with lowercase "the payments engineer" | Reading the CLI output during the end-to-end run | Count only applied spans, keep sentence capitals |
| D4 | The AI's fix for D3 sorted spans the wrong way, so "Jonas" replaced the first name and left "Dekker" | The new test failed | Longest match wins at equal start |

## 3. Generated or proposed parts I simplified or rejected

- **Capitalised-words name detection: rejected.** In an earlier project (a second-brain to
  team-knowledge sharing tool) that heuristic caused most over-scrubbing bugs (merged headings,
  mangled titles). I chose a deterministic team directory plus @mentions instead, and documented
  the missed names as a known limitation.
- **Streamlit and FastAPI: rejected for a standard-library CLI.** No dependencies, and the core flow fits a guided prompt.
- **Live local LLM (Ollama): not used.** Not installed, and a risk on demo day. Kept the `Extractor`
  interface plus validated fixtures. One fixture is *deliberately fooled* by the injection to show the
  policy doesn't depend on the model behaving.
- **An untyped attribute hack** (`n._note_risks = …`) in the first version of the pipeline was replaced by a typed
  `Nugget.note_risks` field.

## 4. Guardrails added proactively, not suggested by the AI

- **The scaffolding leaked my work email** into `pyproject.toml` and git identity (`uv init` copies
  the global git config). For an external application I switched the repo to a private identity.
- **Allowlisted audit fields:** `AuditLog.record` refuses unknown fields, so nobody can add
  `note_text=` "just for debugging".
- **Secrets masked in `raw/`**, not only in the audit, so secrets never reach disk at all.
- **Strict-xfail known-limitation tests**, so the limitations list can't silently go out of date.

> Interview note: be ready to explain D1. It's the clearest example of why tests written from the spec
> matter more than reading generated code line by line.
