# Architecture

![Architecture overview](architecture.svg)

## Data flow

```mermaid
flowchart LR
    SRC([Sources<br/>meetings, tickets, chat, email, docs]) -->|/vault-ingest| VA[(vault<br/>raw/ + wiki/<br/>private)]
    VA -->|/vault-share<br/>Claude reads a page| CLI[mcp_server.py<br/>brain-hub tools]
    CLI --> S[service.py]
    S -->|secrets masked| RAW[(raw/<br/>immutable)]
    S --> X[Extractor<br/>Claude's nuggets<br/><i>untrusted</i>]
    X -->|Proposal| V{validate}
    V -->|malformed| FAIL[no nugget<br/>audit: extraction_failed]
    V --> D[detectors.py<br/>8 risk families]
    D --> P[policy.py<br/>ceiling + suggestion<br/><b>no I/O</b>]
    P --> DR[(drafts/<br/>private)]
    DR --> CLI
    U([Person]) -->|edit / share+scope+confirm / reject<br/>and approves each hub_share call| CLI
    CLI --> DEC[policy.decide]
    DEC -->|refused| AUD
    DEC -->|approved| SC[scrub.py<br/>per scope]
    SC --> W[(wiki/private<br/>wiki/project-team<br/>wiki/department<br/>wiki/organisation)]
    S --> AUD[(audit.jsonl<br/>IDs, hashes, categories)]
    DEC --> AUD
    W --> VW[viewer.html<br/>read-only, owner's view]
    W --> SRV[brain serve<br/>sign-in, access.py<br/>page per account]
    DEC -->|sets sharing: field| VA
```

**Trust boundary:** everything to the left of `policy.py` (note text, extractor output) is
untrusted data, and that includes the assistant offering the nuggets. Notes reach the hub only
through the `brain-hub` MCP tools; `decide()` checks the rules again on its own, and the client
app asks the person to approve every `hub_share` call, so neither a fooled assistant nor a bug
in the skill can share anything by itself.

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

- **The model suggests, the rules decide.** Swapping one extractor for another (fixture, Claude, a local LLM) changes
  the quality of suggestions, not the safety guarantees. `test_case5_injection_changes_nothing_by_itself`
  shows a fooled extractor having no effect.
- **The policy is pure**, so all 101 tests run in a few seconds with no mocks of the file system.
- **Markdown plus folders** keeps provenance readable: the original, the AI suggestion and the approved
  version are separate files, and you can inspect them in any editor (or Obsidian).
