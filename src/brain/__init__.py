"""brain: a small, private-by-default personal knowledge agent.

Pipeline: note -> extractor (suggests) -> detectors (flag) -> policy (decides limits)
-> person (edits, approves, rejects, picks scope) -> store + audit.
The extractor only ever suggests; nothing is shared without an explicit human decision.
"""
