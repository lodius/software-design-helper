# Incident report: evaluation labels were not bound to the report they score

- Date: 2026-12-18
- Component: `evaluate.py` (offline evaluation harness)
- Severity: Medium (silently wrong quality metrics; no data loss or security impact)
- Status: Fixed

## Phenomenon

`python evaluate.py --report B.json --labels labels-for-A.json` succeeded and
printed plausible metrics, even though the labels had been written for a
different review run. Nothing in the output indicated the mismatch.

Reproduction (before the fix): report B contained finding `REV-001`
(FR-A01 / Clarity) with entirely different content from run A. Labels for run A
matched `REV-001` to expected finding `F-1` (same requirement and criterion).
Scoring returned `precision=1.0, recall=1.0, f1=1.0`.

## Root cause (verified)

1. Finding IDs (`REV-001`, `REV-002`, ...) are assigned sequentially per run in
   `review()`, so they repeat across every review.
2. `score_evaluation` linked labels to a report only through those IDs and the
   `requirement_id`/`criterion` pair. Those can coincide between unrelated runs
   (for example the same requirement reviewed twice with a different model).
3. The labels file carried no identity of the report (no hash, run ID or
   timestamp) and the CLI accepted any report/labels pair independently, so
   there was nothing to compare.

The code review that found this also showed the existing unit tests only
exercised internally consistent pairs, so no test would have failed.

Verification: the reproduction above was run before the change (perfect score
for the wrong report) and is now rejected with "fingerprint mismatch".

## Solution

- Added `report_fingerprint(report)`: SHA-256 of the canonical JSON of the
  report, excluding each finding's `status`, because dispositions are expected
  to change after labeling.
- Labels must now include `report_fingerprint`; `score_evaluation` rejects
  missing or non-matching values before any scoring.
- Added `python evaluate.py --report review.json --fingerprint` so reviewers
  can obtain the value to place in the labels file.
- Updated the README evaluation section.

## Recurrence prevention

- Tests in `tests/test_evaluate.py` cover: labels from a different run
  (changed `created_at`), same IDs with changed finding content, missing
  fingerprint, disposition edits not altering the fingerprint, and the CLI
  rejecting a mismatched pair.
- Design rule: any artifact that adjudicates, annotates or scores another
  artifact must carry a content-derived identity of its subject and verify it
  on use. Never rely on per-run counters such as `REV-001` as identifiers
  across runs.
- Review checklist item for new features that join two files: "What proves
  these two inputs belong together, and is there a test with a plausible but
  mismatched pair?"
- Limitation: the fingerprint proves the labels target this exact report, not
  that the labels are correct; label quality still depends on human
  adjudication.
