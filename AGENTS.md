# Repository guidance

Reviewed against the working tree on 2026-12-09. This describes the implementation
as inspected, including known defects; it does not certify current API behavior.

## Purpose and layout

This is a manual, notebook-based RudderStack Data Catalog loader for MAC website
tracking. It consumes CSV exports of Confluence databases, creates catalog
properties and events, and associates them in a tracking plan. It does not fetch
Confluence data itself. There is no packaged application, CLI, dependency manifest,
automated test suite, or CI configuration in the inspected repository.

- `RSDC_uploader.ipynb`: main import workflow, followed by destructive utilities.
- `dc_api.ipynb`: exploratory API examples, including create and delete requests
  with hardcoded IDs. It is not a test suite or an alternative production loader.
- `README.md`: currently only a project title and one-line description.
- `.env.example`: credential placeholder; see the variable-name mismatch below.
- `Required_properties.csv.example`: currently at the repository root; example
  rows for optional required-property overrides.
- `data/`: local input exports and investigation artifacts. `*.csv` is ignored
  globally; CSV exports may exist locally despite being absent from `rg --files`.
  Excel files are not covered by that ignore rule.
- `LICENSE`: existing license; preserve it.

Notebook code-cell references below use **zero-based indices in the JSON `cells`
array**, not Jupyter execution counts. Recheck indices after inserting cells.

## Runtime and configuration

Notebook metadata records Python 3.11.9. Imports require `pandas`, `requests`, and
`python-dotenv` (imported as `dotenv`), plus a Jupyter/IPython environment to run
interactively. `typing` is part of the standard library. There are no pinned
dependency versions. In a chosen virtual environment, a reasonable initial setup
is `python -m pip install pandas requests python-dotenv ipykernel`; use an editor's
notebook support or install Jupyter separately as needed.

Use the repository root as the notebook working directory. Cell 2 calls
`dotenv.load_dotenv()`, reads `RUDDERSTACK_API_KEY_DEV`, and constructs Bearer
authentication for `https://api.rudderstack.com`. A commented alternative reads
`RUDDERSTACK_API_KEY_PROD`. Never print or commit `.env`, tokens, or auth headers.
The example currently defines `RUDDERSTACK_API_KEY`, which the notebooks do not
read: configure `RUDDERSTACK_API_KEY_DEV` explicitly. Check that it is nonempty
before any API execution; the current code does not validate it.

Cell 2 configures input paths, event blocking, tracking-plan name, and category
settings. Inspected paths are:

- `data/mac_dd_2026-12-09/Data attributes.csv`
- `data/mac_dd_2026-12-09/Interaction events.csv`
- `data/Required_properties.csv` (optional; absent during review)

The dated exports exist locally but are ignored by Git. Do not assume they exist
in a fresh checkout. Copy the root example to the configured optional path if
required-property overrides are wanted. Paths and MAC names are environment
configuration, not general-purpose defaults.

## Input contracts and transformations

Required columns actually accessed by the loader:

| Input | Columns | Behavior |
| --- | --- | --- |
| Data attributes | `Data attribute`, `Description`, `Type`, `Associated with` | Drop missing attribute names; normalize type; split associations on newlines. |
| Interaction events | `Event name`, `Trigger`, `Parameters` | Drop missing/whitespace-only names, exclude exact blocked event names, and stop if no valid events remain; a missing `Parameters` value identifies an event with no properties. |
| Required properties | `event`, `required_property` | Match exact event/property names and set their `required` flag to true. |

Allowed types are `object`, `string`, `number`, `integer`, `array`, `boolean`, and
`null`; `list` is remapped to `array`. Invalid types are logged and removed.
Missing descriptions/triggers become the literal `blank`; control characters are
removed and surrounding whitespace is stripped. Association parsing splits lines,
strips surrounding whitespace and leading separator commas, skips empty entries,
and skips missing association values. Event/property names themselves are not
similarly normalized. Associations must match event
names exactly. Extra export columns, including `GA4 Required?`, are not used.
Absent optional overrides leave properties optional.

## Main workflow and state

Run selected cells deliberately in dependency order, using a fresh kernel when
switching datasets or credentials. **Do not use Run All on either notebook**:
later cells delete remote objects.

1. Cells 2-3 configure globals and define helpers.
2. Cell 4 reads and cleans CSV data locally. Inspect it before remote work.
3. Cell 5 lists existing catalog properties/events with pagination and constructs
   `df_event_index` from attribute associations plus events with no parameters.
4. Cell 6 applies optional required-property overrides.
5. Cell 7 creates or looks up a category.
6. Cells 8-9 create properties/events and save their remote IDs in the index.
   Cell 8 skips properties with no matching `(name, type)` in the event index,
   reports them as intentionally unassociated, and summarizes the skipped count.
   Properties shared with an included event still upload. Mocked validation on
   the local exports confirmed 86 uploads and eight page-only properties skipped;
   existing-property fallback was also checked without live requests.
7. Cell 10 creates or finds the tracking plan by name.
8. Cell 11 upserts each indexed event and its properties into the plan.

`df_event_index` columns are `event`, `property`, `type`, `required`, `event_id`,
and `property_id`. `df_existing_properties` and `df_existing_events` are snapshots
used for fallback lookups. Helpers depend on these global dataframes.

Requests target `/v2/catalog/{properties,events,categories,tracking-plans}`.
Tracking-plan associations use PUT to
`/v2/catalog/tracking-plans/{tracking_plan_id}/events`, with property IDs,
required flags, `additionalProperties: false`, empty metadata, and empty child
property lists. Object/array types therefore do not imply nested schema support.
Existing catalog definitions are reused rather than updated. A rerun is not a
full reconciliation: it does not explicitly remove stale plan events or refresh
existing descriptions, types, or categories.

## Destructive operations

The uploader's utilities begin after cell 11. Cells 15 and 17 find a plan and
build a remote event/property index. Cell 19 deletes the plan, then attempts to
delete the indexed catalog events and properties themselves. These are catalog
objects, potentially shared with other plans; inspect their use before deletion.
The notebook instructs operators to disconnect plan attachments first (its prose
mentions both sources and destinations). Verify actual attachments in the target
workspace. Properties uploaded by earlier notebook versions for blocked or
unassociated events may remain because cleanup only follows objects indexed from
the plan. Skipping these properties on subsequent uploads does not delete them.

Cells 21-22 attempt catalog-wide property/event deletion; there is no explicit
unattached-object filter in their code. `dc_api.ipynb` also contains bulk property
deletion and hardcoded delete targets. A request to review or document the repo
does not authorize executing these operations or uploading data.

## Review findings and follow-up priorities

The blank-event-name cleanup and association parsing issues below were
subsequently fixed. Other findings remain follow-up work.

1. **Fixed: blank event names caused upload failure (cells 4 and 9).** Cell 4
   now drops missing/whitespace-only event names, reports each dropped event, and
   raises a clear error if no events remain after cleanup and blocking. The local
   export's 104 rows now yield 102 events after one blank and one blocked event
   are removed. All resulting event payloads passed strict JSON serialization.
   Synthetic checks covered missing/empty/whitespace names, blocking, empty
   inputs, and preservation of valid names and trigger cleanup. No API calls
   were made. Saved notebook error output may still describe the previous code;
   rerun cleanup and dependent index-building cells before retrying an upload.
   Cleanup logs each invalid-name or blocked event with its name, reason, and
   one-based CSV data-record number (excluding the header, not physical lines).
   Missing names display as `<missing name>`; whitespace names use `repr`.
2. **Credential example mismatch.** `.env.example` uses a key the notebooks do
   not read. Align the example and add a missing-key check.
3. **Property lookup ignores type (cells 3 and 8).** The index saves IDs by
   `(name, type)`, but `get_property_id` returns the first matching name alone.
   Same-name/different-type definitions can associate an incorrect property ID.
4. **Input/index assumptions (cell 5).** Association names are not checked
   against imported events.
   Events with populated `Parameters` but no usable attribute association can be
   omitted from the index. Validate these cases before API calls. The current
   cleaned attribute data has no missing associations. Missing values now skip,
   and the initial index has explicit columns even when no associations exist.
   **Fixed association-format defect:** local export values contain separators
   like `wayfinder_next\n,wayfinder_back`. Splitting on newline alone retained
   leading commas (`,wayfinder_back`), so saving the event ID failed to match.
   The same issue affected
   `mar_start`, `mar_back`, and other events: 65 of 102 included events were absent
   under their correct names. Cell 5 now removes leading separator commas and
   surrounding whitespace after splitting lines. All 102 included events now
   match the index. Mocked property/event uploads saved all associated IDs while
   preserving the eight intentionally skipped page-only properties. Synthetic
   checks covered CRLF, plain newlines, blank/missing associations, embedded
   commas in names, and property-free events. No live API requests were made.
   Rebuild the index and reapply required overrides
   and property/event IDs after correcting parsing; do not just suppress logs.
5. **Errors do not reliably stop writes.** HTTP 400 is treated as an existing
   object without checking the error kind. Failed requests generally only print;
   cell 11 can continue with `tracking_plan_id=None` or unresolved IDs. Later
   failed pagination requests are silently skipped. Requests have no explicit
   timeout, retry/backoff, or non-JSON response handling. Fail before mutation
   when prerequisite reads, validation, or ID resolution are incomplete.
6. **Category setting is ineffective.** Cell 7 hardcodes `MAC website` rather
   than using `category_name` from cell 2. Tracking-plan descriptions also embed
   MAC-specific text independently of the configured plan name.
7. **Deletion summary can fail (cell 19).** `tp_properties` is assigned only
   when the plan was deleted and the index is nonempty, but is referenced outside
   that branch. A fresh kernel can raise `NameError`; a reused kernel can report
   stale state. `tp_events` also has conditional assignment and is reused from
   cell 17, so its summary may reflect old state when deletion is skipped.

## Safe validation and editing

- Review notebook JSON/source without executing remote cells. Extract `source`
  with Python's `json` module; avoid dumping outputs or credentials wholesale.
- Both notebooks' code cells passed `ast.parse` during review after replacing
  IPython magic/shell lines (leading `%` or `!`) with `pass`. This checks Python
  syntax only, not notebook execution, dependencies, or API compatibility.
- Only the uploader's CSV-cleaning cell 4 was executed for validation, with
  explicitly supplied local paths, `pandas`, `re`, and the blocking list. Strict
  JSON serialization reproduced the invalid event payload without HTTP requests.
- For future behavioral changes, use synthetic CSVs and mocked requests to check
  missing names/associations, invalid types, required overrides, type-aware ID
  lookup, pagination failure, unresolved IDs, and skipped deletion branches as
  relevant. Do not use `dc_api.ipynb` as an automated smoke test.
- Keep notebook edits focused. Preserve cell IDs, metadata, and unrelated
  outputs; avoid whole-file reformatting or executing cells just to refresh
  output. Saved outputs and execution counts are historical, not proof of a
  successful run. Inspect new outputs for sensitive data before committing.
- Check `git status --short` before editing and `git diff --check` afterward.
  Preserve unrelated work. At review time the uploader was already modified,
  the tracked `data/Required_properties.csv.example` was deleted, and a root
  example plus an investigation workbook were untracked. This documentation
  review did not modify those files.

No live RudderStack requests were made during the review. API response contracts
above describe assumptions in the source, not independently verified service
documentation.
