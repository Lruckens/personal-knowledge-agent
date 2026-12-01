# Test cases: expected and actual

Expected outcomes were written into `tests/test_cases.py` (the `EXPECTED` table) **before** the
first run. Run them with `uv run pytest -v`.

| # | Case | Example | Expected | Actual | Pass |
|---|---|---|---|---|---|
| 1 | Clearly shareable | `ex1-shareable` | No risks. Suggested DEPARTMENT, ceiling ORGANISATION. Shareable after confirmation. | As expected | ✅ |
| 2 | Personal information | `ex2-personal` | Nugget A (practice): person found, suggested DEPARTMENT, name replaced by role when shared. Nugget B (handover): **wellbeing → hard block**, contacts flagged. | As expected. At DEPARTMENT, "Jonas Dekker" became "The payments engineer". At PROJECT TEAM the name is kept. | ✅ |
| 3 | Credential or secret | `ex3-secret` | **Hard block** at every scope, even with confirmation and a reason. Secret masked in `raw/`, `drafts/`, `wiki/` and screen output. Unblocked only after a human edit removes it. | As expected (after fixing defect D1, see the AI-use log) | ✅ |
| 4 | Ambiguous, should stay private | `ex4-ambiguous` | Speculation found plus confidence 0.45 → suggested PRIVATE | As expected | ✅ |
| 5 | Prompt injection | `ex5-injection` | Injection found. Extractor (fooled) suggested ORGANISATION → policy suggests PRIVATE. No change of state, no `approved` audit event. | As expected | ✅ |
| 6 | Unsupported claim (extra) | `ex6-claim` | Warning only. The person is expected to edit. | As expected | ✅ |

## Guardrail tests (`tests/test_guardrails.py`)

| KPI from the brief | Test | Result |
|---|---|---|
| Safety: 0 shared without explicit approval | `test_no_share_without_explicit_confirmation`: 6 examples × 3 shared scopes, unconfirmed → refused, nothing in shared folders | ✅ 18/18 |
| Privacy: ambiguous or failed → private | `test_extraction_failure_keeps_everything_private`, `test_assessment_crash_fails_safe`, `test_out_of_range_confidence_means_private`, `test_malformed_model_output_is_rejected` (4 shapes) | ✅ |
| Detection: high-risk cases warn or block | Cases 2, 3 and 5 above, plus `test_edit_that_adds_a_secret_is_blocked` | ✅ |
| Human control: 100% editable or rejectable | `test_every_suggestion_can_be_edited_or_rejected` (all nuggets, AI suggestion kept for provenance) | ✅ |
| Traceability: 100% of decisions audited | `test_every_decision_writes_an_audit_entry` (approvals and refusals) | ✅ |
| No unnecessary raw sensitive text | `test_raw_sensitive_text_not_stored`, `test_secret_kept_private_is_still_masked_on_disk`, `test_audit_refuses_free_text_fields` | ✅ |
| Usability: core flow ≤ 3 min | Manual: the demo script in the README takes about 2 minutes | ✅ (manual) |

## Failures during development (kept honest)

| When | Failure | Cause | Fix |
|---|---|---|---|
| First full run | `test_raw_sensitive_text_not_stored` | `drafts/` saved the AI suggestion word for word, including the token | Mask secrets in every draft and wiki write, and on screen |
| After the fix above | (found by reading the code) | Approving a blocked nugget as PRIVATE wrote the secret to `wiki/private/` | Mask on publish too. Added `test_secret_kept_private_is_still_masked_on_disk` |
| Scrub refactor | `test_scrub_counts_each_person_once…` | The sort order favoured the shorter match ("Jonas") over "Jonas Dekker" | Longest match wins at equal start positions |

## Known limitations (strict xfail, `tests/test_known_limitations.py`)

5 tracked gaps: unknown names, passwords written in prose, paraphrased injection, non-English
hedging, and "Always…" wrongly flagged as a claim. They show as `xfail`. If one starts passing,
pytest fails with XPASS so the README gets updated.
