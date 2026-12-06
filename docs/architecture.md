# Architecture

## Data flow

```mermaid
flowchart LR
    U([Person]) -->|note or example| CLI[cli.py<br/>guided review]
    CLI --> S[service.py]
    S -->|secrets masked| RAW[(raw/<br/>immutable)]
    S --> X[Extractor<br/>fixture or rules<br/><i>untrusted</i>]
    X -->|Proposal| V{validate}
    V -->|malformed| FAIL[no nugget<br/>audit: extraction_failed]
    V --> D[detectors.py<br/>8 risk families]
    D --> P[policy.py<br/>ceiling + suggestion<br/><b>no I/O</b>]
    P --> DR[(drafts/<br/>private)]
    DR --> CLI
    U -->|edit / approve+scope+confirm / reject| CLI
    CLI --> DEC[policy.decide]
    DEC -->|refused| AUD
    DEC -->|approved| SC[scrub.py<br/>per scope]
    SC --> W[(wiki/private<br/>wiki/project-team<br/>wiki/department<br/>wiki/organisation)]
    S --> AUD[(audit.jsonl<br/>IDs, hashes, categories)]
    DEC --> AUD
```

**Trust boundary:** everything to the left of `policy.py` (note text, extractor output) is
untrusted data. Only the person's input through the CLI can trigger `decide()`, and `decide()`
checks the rules again on its own, so a bug in the UI can't share anything.

## Nugget state machine

```mermaid
stateDiagram-v2
    [*] --> DRAFT: proposed (scope = PRIVATE)
    DRAFT --> DRAFT: edit (risks + scope re-checked)
    DRAFT --> DRAFT: skip / refused / not confirmed
    DRAFT --> APPROVED: approve(scope ≤ ceiling, confirmed, reason if wider than suggested)
    DRAFT --> REJECTED: reject
    APPROVED --> [*]
    REJECTED --> [*]
```

Decisions are final in this prototype. Withdrawing a shared nugget is a deliberate next step
(Cadence brain has it), not something left out by accident.

## Why these boundaries

- **The model suggests, the rules decide.** Swapping the fixture extractor for a local LLM changes
  the quality of suggestions, not the safety guarantees. `test_case5_injection_changes_nothing_by_itself`
  shows a fooled extractor having no effect.
- **The policy is pure**, so all 67 tests run in under a second with no mocks of the file system.
- **Markdown plus folders** keeps provenance readable: the original, the AI suggestion and the approved
  version are separate files, and you can inspect them in any editor (or Obsidian).
