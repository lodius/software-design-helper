# Local requirements review pilot

A single-user, local web application for reviewing identified requirements
against supplied guidelines using a self-hosted Ollama model. It generates
human-reviewable Markdown and structured JSON. No third-party Python packages
are required.

## Run

Requires Python 3.9 or later and access to an Ollama server:

```sh
python3 app.py
```

Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/) on the same machine.
Stop the server with Ctrl+C. The app binds to loopback only. Review inputs and
reports are not saved automatically. Use **Save review locally** to explicitly
store a report and its provenance; source file contents are not saved with it.
Saved reports and files explicitly added to a project knowledge base are stored
in `data/knowledge.sqlite3` on this machine. Review history can be loaded or
deleted from the page. Download the Markdown and JSON to retain a portable copy.
Changes to finding dispositions are included when downloading or saving.

The default endpoint targets Ollama on the same machine; enter your Ollama
server's private address in the form if it runs elsewhere. The model is also
prefilled and can be changed. Confirm independently that the selected model runs locally and
that the Ollama server does not forward requests to a cloud provider.
The app rejects Ollama responses that report a remote model, but cannot prove
the server's network behavior. It sends full selected guideline and supporting
file text plus requirement batches to Ollama over HTTP. Restrict network access,
use a trusted network, remove secrets, and follow your data-handling policy.
The local address check and proxy/redirect restrictions are safeguards, not
authentication, encryption, or proof of local inference.

Use **Check Ollama connection** to check the entered server and model without
uploading files or running inference. A successful check confirms the server
responded and did not report the model as remote; it does not prove that the
model can generate responses or that the server keeps data local. Editing the
server URL or model clears the check result. A review performs its own check.
After updating the pilot, stop its existing server with Ctrl+C, start
`python3 app.py` again, and refresh the page. The Python server does not
automatically reload backend changes.

## First camera sample run

1. Select `camera-web/docs/camera-web-design.md` as requirements and
   `camera-web/docs/requirements-review-guidelines.md` as guidelines.
2. Select `FR-A01` and `FR-A02` in the detected requirements list for a
   small trial. By default all detected rows are selected; use **Clear all**
   to choose a subset. The application extracts requirement rows from
   Markdown tables with an ID in the first column:
   `FR-`, `REQ-`, `SR-`, `NFR-`, or `AC-` followed by an identifier.
   Input files must be UTF-8. Missing or duplicate IDs are reported.
3. Optionally select up to five small, relevant source or specification
   files. Use distinct filenames. Do **not** select `camera-web-review.md`:
   use it separately as a comparison after the run.
4. Optionally add supporting text files to a named local project, then select
   the versions to search. Do not include the reference review.
5. Confirm local execution, run the review, inspect every finding and citation,
   set dispositions, and download both outputs.

Each selected row gets a separate model judgment for singularity, clarity,
verifiability, and consistency. A criterion can be assessed from the wording
even when another criterion needs more evidence. `Unknown` identifies
insufficient evidence for that particular criterion; all judgments need
human verification. This is a fixed pilot subset, not the complete guideline.

The app processes one row per model call and sends the full guideline text,
selected evidence, the document introduction and relevant section (up to 5,000
UTF-8 bytes; otherwise only its heading), and matching knowledge excerpts in
each call. Other rows in the section are context, not review targets.
Invalid model output is retried up to twice;
the review fails explicitly if it still cannot be validated. Requirements
and guidelines are limited to 120,000 characters each;
evidence files to 30,000 each. These are input limits, not guarantees that
the content fits the model's configured context. Prompts are additionally
limited to 45,000 UTF-8 bytes per batch. Ollama may truncate long prompts;
use short, relevant guideline/evidence excerpts and review small
batches until context handling has been evaluated for your server. Files
larger than the limits are rejected, not deliberately truncated by the app.

## Set-level analysis

Tick **Also run set-level analysis** to add one model call after the per-row
reviews. It looks across the selected rows (at least two) for duplicates,
conflicts, gaps, inconsistently used terms and missing dependencies, and lists
them separately as `SET-` findings with their own dispositions. They are
included in the Markdown, JSON and saved reviews, and are not part of the
per-criterion coverage table. Only the selected rows are sent, so
relationships with unselected rows, the guidelines or the evidence files are
not assessed. The prompt is limited to 45,000 UTF-8 bytes; select fewer rows if
it is exceeded. Treat every set-level finding as a lead for human review.

## Prompt preview

**Preview prompts** builds the exact prompts for the current selection without
contacting Ollama and without needing the local-execution confirmation. It
shows the number of model calls, each prompt's size and sources, and the prompt
text for the first three requirements plus the set-level prompt. Retries
(up to two per call) are not included.

## Reviewing a revised requirements file

Optionally choose a **Previous requirements revision**. The app compares
identified rows by ID (case-insensitive) and whitespace-normalised row text,
labels each current row as added, changed or unchanged, lists removed IDs, and
offers **Select added/changed only** to focus a re-review. Only the row itself
is compared: edits to surrounding text, guidelines, evidence or knowledge files
are not detected, so unchanged rows can still be affected. Renumbered rows
appear as one removed and one added. Nothing is reviewed or approved
automatically, and the comparison is not saved with the report.

## Local knowledge base

Enter a project name, choose up to 20 UTF-8 text files and click **Add files**.
The files are stored locally as immutable text snapshots identified by a
SHA-256 hash; adding changed content under the same name creates another
version. Each file is numbered per name (v1, v2, ...) and the newest is marked
**(current)**; this is based on the order files were added, so re-adding old
content that is already stored does not make it current. **Load project** lists
its saved versions. Select only the versions
that should be searched for this review; none are selected automatically, but
**Tick current versions** selects the newest of each file in one click.
Files are limited to 250,000 characters each. Select at most 20 versions per
review. Each request is also limited to 1.5 MB total; add larger sets in
separate batches.

For each requirement the pilot ranks 15-line blocks by shared words and sends
up to four matching blocks to Ollama. The report lists the selected snapshot
hashes and the line ranges retrieved for each requirement. This simple lexical
search can miss synonyms, dependencies, and relevant evidence; no match is
not proof that evidence does not exist. Source citations are validated against
lines actually supplied, not whether they support the claim. Manually supplied
supporting files are still sent in full.

Knowledge snapshots persist until you delete them. **Delete ticked versions**
and **Delete all older versions** (everything not marked current) permanently
remove snapshots after a confirmation; saved reviews keep their own record of
hashes and are unaffected. Removing the database file removes **all** projects,
versions, and saved review history. There is no encryption, access control, or
automated secret detection. Saved review reports can be deleted individually in the UI.
Reports may contain sensitive model findings and project details, including
text quoted by the model, even though full source files are not retained.
Protect the local machine and its backups, and do not add confidential files
without the necessary authorization. Do not include credentials or the
reference review.

## Troubleshooting Ollama timeouts

The app first checks `/api/version` with a five-second timeout, then checks the
model with `/api/show` (30 seconds). Each `/api/chat` batch has a 600-second
socket timeout. The error identifies which request timed out; a chat timeout
does not necessarily mean the server is unreachable.

On the machine running this pilot, test the configured address directly:

```sh
curl --noproxy '*' --connect-timeout 5 --max-time 10 http://127.0.0.1:11434/api/version
```

Replace the loopback IP with the server's private IP if Ollama runs on another
machine. If that times out,
on the Windows Ollama machine:

1. Check that the machine is awake, connected to the expected network, and
   still has that address (`ipconfig` in PowerShell).
2. Check the service locally:
   `curl.exe --max-time 10 http://127.0.0.1:11434/api/version`.
   If it fails, check whether Ollama is running and consult its server logs.
3. If the local check succeeds but the Mac check fails, check Ollama's listen
   address (`netstat -ano | findstr :11434`), firewall rules, and network
   isolation. Ollama must listen on an interface reachable by the Mac; change
   its `OLLAMA_HOST` configuration and restart it if needed. Restrict any
   firewall access to trusted clients; the HTTP API is not authenticated or
   encrypted by this app.

If `/api/version` works but `/api/chat` times out, check Ollama logs, available
memory and model activity on the Windows machine, and try a smaller review
selection. Don't assume increasing the timeout will resolve an unreachable
server.

## Output and limitations

- Findings have provisional severity, confidence, recommendation, citations,
  and human-selected disposition. Citation source names and line ranges are
  checked, **not** whether a citation actually supports the finding.
- The report identifies input text by SHA-256, model and Ollama versions,
  engine version, date, settings and selected IDs. Hashes do not retain the
  source or make a mutable model tag reproducible. It is not proof of an
  approved baseline, deployed behavior, or standard compliance.
- Increment `REVIEW_ENGINE_VERSION` when changing the review prompt or
  pipeline so reports can distinguish materially different review behavior.
- No complete cross-batch analysis, design review, acceptance gate,
  automatic fix, approved requirement change, automatic repository indexing, or
  test execution is performed. The optional set-level analysis is a single
  model pass over the selected rows only; it can miss relationships and report
  spurious ones, and its citations are checked only against the lines supplied
  from the requirements file. Unnumbered requirements are not automatically
  inventoried. A `Pass` is model judgment, not approval.
- Failure in any batch fails the run; no partial report is presented as
  complete. The model may miss issues, cite irrelevant lines, or ignore
  instructions embedded in untrusted content imperfectly. The app has no
  filesystem or command-execution tools available to the model.
- Findings and dispositions are kept only in the open browser page until
  exported or explicitly saved locally. Saved history stores report JSON and
  provenance, not source text; hashes identify inputs but do not allow them to
  be reconstructed. Review JSON can be reloaded, but separate reviews cannot be
  merged.

## Evaluating review quality

The evaluation harness scores a report against human-adjudicated labels. It
does not call a model or provide ground truth; create labels from reviewer
consensus for each report being evaluated. Do not treat illustrative labels as
an evaluation dataset.

Save a review JSON and print its fingerprint, which binds your labels to that
exact report (dispositions are ignored; any other change alters it):

```sh
python3 evaluate.py --report review.json --fingerprint
```

Put the printed value in the labels file as `report_fingerprint`, then run:

```sh
python3 evaluate.py --report review.json --labels labels.json
```

Scoring fails if the labels were created for a different report, because
finding IDs such as `REV-001` repeat across runs. The labels file uses schema
version 1. Expected findings need stable IDs;
reviewers map each generated finding to one expected finding, mark it as a
false positive, or mark an expected finding as missed. Mapping is one-to-one
and every expected and generated finding must be adjudicated. Coverage scoring
is optional; include expected results to calculate exact-match accuracy:

```json
{
  "schema_version": 1,
  "report_fingerprint": "<output of --fingerprint>",
  "expected_findings": [
    {"id": "F-1", "requirement_id": "FR-A01", "criterion": "Clarity"}
  ],
  "expected_coverage": [
    {"requirement_id": "FR-A01", "criterion": "Clarity", "result": "Fail"}
  ],
  "matched": [
    {"finding_id": "REV-001", "expected_id": "F-1"}
  ],
  "false_positive_finding_ids": [],
  "missed_expected_ids": []
}
```

This example only documents the format; it is not a reviewed test case. The
tool prints precision, recall, F1, and (when coverage labels are provided)
coverage accuracy. These metrics reflect the supplied human labels and do not
establish general model quality.

Run automated tests with:

```sh
python3 -m unittest discover -s tests -v
```
