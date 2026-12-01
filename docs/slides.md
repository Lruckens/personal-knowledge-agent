# brain: a trustworthy personal knowledge agent

---

## 1. Problem

- Useful know-how sits in personal notes. Sharing it is effort, and getting it wrong is costly
  (personal data, secrets, rumours, confidential plans).
- An "autonomous" agent that publishes for you moves the risk *and* the control away from the employee.
- The goal: **turn notes into reusable nuggets without taking the decision away from the person**.
  Private by default, need-to-know scopes, a trace of every decision.

---

## 2. Solution and safeguards

```
note → raw/ (secrets masked) → Extractor (suggests) → Detectors (explain) → Policy (limits) → YOU → wiki/<scope>/ + audit
```

- **The model suggests, the rules decide.** `suggested = min(model, soft cap, hard ceiling)`, which can only go down.
- **BLOCK** (secret, health): can't leave PRIVATE until *you* edit it.
  **CAUTION** (injection, confidential, speculation, low confidence): suggested PRIVATE, widening needs a reason.
  **SCRUB** (contacts, names): names kept for the team, roles for wider audiences.
- **Explicit approval:** scope plus a final `y/N` defaulting to No. `decide()` re-checks every rule on its own.
- **Fail safe:** bad model output or any error means no nugget, or PRIVATE.
- **Provenance:** original, AI suggestion and your edit stored separately. **Audit:** IDs, hashes, categories, never note text.
- Tested: 6 cases with expected outcomes, 41 guardrail tests, 5 known limitations tracked as strict xfails.

---

## 3. Trade-offs and the largest risk

| Choice | Gain | Cost |
|---|---|---|
| Deterministic rules, no live LLM | Explainable, repeatable, €0, works offline | Misses paraphrases, unknown names, other languages |
| Team directory for names | No over-scrubbing (a lesson from a previous tool) | Names outside the directory are missed |
| Standard-library CLI + markdown folders | Tiny, inspectable, easy to change live | No real identity or access control, no encryption |
| Decisions final, no withdrawal | Simple state machine | Mistakes need a manual fix |

**Largest remaining risk:** a detector misses something and the person trusts the silence.
Mitigations: the CLI says "rules only catch what they describe; still read it". Next steps: an
LLM classifier as a *second opinion that can only lower the scope*, withdrawal, encrypted local store.
