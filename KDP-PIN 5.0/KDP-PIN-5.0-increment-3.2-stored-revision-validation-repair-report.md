# KDP-PIN 5.0 · Increment 3.2 Completion Report

**Bounded stored-revision validation repair**  
**Date:** 4 December 2026  
**Status:** Verified complete; left uncommitted and unstaged  
**Scope boundary:** Stop after increment 3.2 — do not begin increment 4

---

## 1. Working location and starting baseline

| Item | Value |
|------|--------|
| Worktree | `/home/unloved/KDP_books-kdp-pin-5.0-implementation` |
| Branch | `kdp-pin-5.0-implementation` |
| HEAD (entry and exit) | `c32d4738376cbeed14689d23469c794869248d09` |
| HEAD discrepancy | None — matched the independently verified baseline |
| Staging before/after | Empty (0 staged files) |
| Pre-existing dirty work preserved | Increment-2.1 chronology repair + increments 3 and 3.1 operational store (uncommitted working tree) |
| Original testing checkout | `/home/unloved/KDP_books` · branch `book2-avoidance-spec` · HEAD `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |
| Approved specification source | `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |

R1 remained approved. No branch recreation, branch switch, reset, restore-from-HEAD, specification reimport, registry migration, agent launch, commit, push, merge, rebase, publish, or deploy was performed. Implementation and test commands were not run in the testing checkout. The HEAD hash identifies the last independently verified commit; it does **not** identify a commit containing the increment-2.1, 3, 3.1, or 3.2 working-tree repairs.

### Settled decisions preserved

- KDP-PIN 5.0 R1 is approved.
- Every Domain Pack requires distinct Documentation Agent and Recovery Agent bindings.
- KDP.00–KDP.14, squads A–E, and their authority boundaries remain.
- Registration does not mean execution; agent selection remains demand-driven.
- Existing $20 Cursor subscription only; no paid API keys, additional subscriptions, overages, top-ups, paid services, or paid model fallbacks.
- Cursor subscription access does not establish programmatic model API entitlement.
- Storage and checkpoint review never grant execution or publication authority.
- Increment-2.1 supporting-result chronology repair remains authoritative.
- The three original increment-3.1 repairs remain authoritative:
  1. Revision retry / lost-response idempotency
  2. Mandatory handoff structural validation
  3. Metadata / payload / parent-binding consistency on retrieval

Reports are evidence of previous work. Their completion statements do not override the independently reproduced `1.9` defect repaired here.

### Initial baseline (before repair)

```text
cd '.../KDP-PIN 5.0'
python3 -B -m unittest discover -s runtime/tests -q
Ran 92 tests in 2.479s
OK
```

| Suite | Count |
|-------|------:|
| Registration | 25 |
| Planning / chronology (includes 2.1) | 36 |
| Operational store (includes 3.1) | 31 |
| **Total** | **92** |

---

## 2. What was repaired

Increment 3.2 is a **bounded repair** of one independently confirmed local consistency defect: malformed stored revision values were converted with `int()` before validation, silently truncating values such as SQLite REAL `1.9` to `1`.

This repair does **not** add execution, scheduling, model calls, network access, publication, a new database product, a hostile-database security redesign, or a storage-schema migration.

This repair does **not** execute planned work, launch agents, restore services, publish, resume tasks, or grant authority.

### Files

| File | Purpose |
|------|---------|
| `KDP-PIN 5.0/runtime/store.py` | Added `_require_stored_positive_revision()`; applied it on all stored-revision read/compare/return paths |
| `KDP-PIN 5.0/runtime/tests/test_store.py` | Four focused regressions for the exact `1.9` defect and related stored-revision locations |
| `KDP-PIN 5.0/runtime/README.md` | Documented strict stored-revision validation semantics and list behavior |
| `KDP-PIN 5.0/KDP-PIN-5.0-increment-3.2-stored-revision-validation-repair-report.md` | This report (new) |

### Files intentionally unchanged

| File | Reason |
|------|--------|
| `runtime/state_cli.py` | Existing `StoreError` → `storage-failure` / exit `4` mapping already satisfied structured-error requirements |
| `runtime/records.py` | No demonstrated dependency; chronology and handoff structure left intact |
| Planning / registration modules | Out of scope |
| Increment-3 and 3.1 reports (MD/PDF) | Preserved as historical records |

Schema version remains `1`. Store kind remains `kdp-pin-operational-store`. No database migration was required or performed.

### Architecture preserved

- Standard-library SQLite storage; parameterized SQL
- Explicit database path selection and initialization
- Read-only database opens for `list`, `show`, and checkpoint review
- Bounded payloads; existing file/path protections
- Immutable revision history
- Transaction rollback; bounded busy/locked handling
- Separation between storage success and review eligibility
- Ability to save structurally valid blocked or uncertain checkpoints
- Fresh evidence and clock checks on each checkpoint review
- Ordinary retrieval without requiring live evidence files
- False `execution_authorized` and `publication_authorized` flags
- Increment-2.1 chronology checks
- Increment-3.1 retry, handoff-structure, and retrieval-consistency repairs
- Existing JSON registration store

---

## 3. Independently reproduced defect

### Sequence (temporary database only)

1. Save a valid plan.
2. Save a valid checkpoint bound to parent-plan revision `1`.
3. Change only the checkpoint database row’s `plan_revision` to `1.9`.
4. Leave the checkpoint payload and its digest unchanged.
5. Open the database read-only.
6. Retrieve the checkpoint.
7. Review it against requested parent-plan revision `1`, with otherwise valid evidence and clock.

### Observed result before repair

```text
Stored parent-plan revision: 1.9
SQLite value type:           real
Returned parent revision:   1
Retrieval status:            retrieved
Fresh review status:        eligible-for-later-executor-review
Execution authorized:       false
Publication authorized:     false
```

### Root cause

The implementation used `int()` on stored revision values before validating or comparing them. Python truncated `1.9` to `1`, hid the inconsistency in returned metadata, and selected parent revision `1`.

SQLite’s declared `INTEGER` affinity and existing `CHECK (revision >= 1)` constraints do not by themselves ensure that every stored value is an integer. A REAL such as `1.9` can satisfy `>= 1` and still be returned to Python as `float`.

This was a **local consistency defect**. It was not evidence that execution had been authorized, and the repair was not expanded into a hostile-database security redesign.

---

## 4. Required behavior and shared validation approach

### Strict validation before interpretation

Stored operational revisions must be validated in their original retrieved or decoded form before:

- Applying a conversion
- Comparing bindings
- Resolving the latest revision
- Selecting a parent record
- Deciding whether a retry matches an existing operation
- Advancing a revision
- Returning metadata as valid

### Shared validator

`_require_stored_positive_revision(value, field)`:

- Accepts only `type(value) is int` with `value >= 1`
- Raises `StoreError` with an explicit storage-consistency message
- Does not coerce, truncate, or normalize the database

Rejected forms include:

| Form | Example | Why rejected |
|------|---------|--------------|
| Fractional number | SQLite REAL `1.9` | Not an exact integer |
| Integral-looking JSON float | `1.0` | Still a float; fails strict JSON integer contract |
| String | `"1"` | Unsupported type |
| Boolean | `true` | Unsupported type (`bool` is not exact `int`) |
| Null | `null` | Unsupported |
| Zero | `0` | Not positive |
| Negative | `-1` | Not positive |

Caller-supplied API revisions continue to use `_normalize_positive_revision` / `_normalize_expected_previous` and remain `ContractError` / invalid-input failures. `expected_previous_revision=0` remains supported for a first save. Actual stored record, latest-pointer, and parent-plan revisions must be positive integers.

Validation uses the value Python actually received from SQLite or JSON decoding. It does not claim to recover an original input type that SQLite affinity did not preserve.

### Covered stored-revision locations

| Location | Functions / paths |
|----------|-------------------|
| `latest.revision` | `_latest_revision()` |
| `records.revision` | `_record_metadata()`, `_assert_row_consistent()`, `_assert_plan_payload_bindings()` |
| `records.plan_revision` | `_record_metadata()`, `_assert_row_consistent()`, `_assert_plan_payload_bindings()` |
| Saved handoff/checkpoint `parent_plan.plan_revision` | `_parent_binding_errors()` — strict type check; no `int()` coercion |
| Plan self-binding | After both revisions validate, record revision and plan revision must agree exactly |
| Handoff / checkpoint parent agreement | Row metadata, saved parent binding, and referenced parent plan must agree after validation |
| Idempotent retry / save advancement | `_save_versioned()` → `_latest_revision()` / `_idempotent_existing()` → consistency checks |
| `list` metadata inventory | `_record_metadata()` — invalid revision metadata is a storage-consistency error, not a truncated integer |
| Fresh checkpoint review | Goes through `show_record()`; parent comparison no longer uses `int()` |

### On malformed stored data the store must not

- Return `retrieved`, `compatible`, or `already-present`
- Return review eligibility
- Silently select another revision
- Repair or normalize the database
- Refresh timestamps
- Insert a new revision
- Move a latest pointer

---

## 5. Exact post-repair outcomes

### A. Exact reported `1.9` failure

Independently rechecked after repair on an isolated temporary database:

| Operation | Result |
|-----------|--------|
| SQLite stored value | `1.9` / `typeof = real` |
| Ordinary retrieval (`show`) | `StoreError`: stored `plan_revision` is not a positive integer |
| Fresh checkpoint review | Same rejection **before** eligibility |
| Identical save retry | Does **not** return `already-present`; same storage-consistency error |
| `list` | Storage-consistency error; does not return truncated `1` |
| Database bytes after each rejected operation | Unchanged |
| Execution / publication authorized | Remain false |

### B. Related stored locations

| Corruption | Result |
|------------|--------|
| Plan row `plan_revision = 1.9` | Retrieval rejected |
| Handoff row `plan_revision = 1.9` | Retrieval rejected |
| `latest.revision = 1.9` and matching record revision (FK-off test fixture only) | Rejected before show lookup and before revision advancement; `list` rejects invalid record revision rather than truncating |
| Invalid record-revision metadata | Rejected rather than truncated |

Foreign-key enforcement was disabled only inside the temporary test fixture used to create an inconsistent latest pointer. Application code does not disable constraints.

### C. Payload parent-revision types

For saved parent bindings, representative invalid decoded JSON values were rejected after recomputing the test payload digest so the test reached revision validation rather than stopping at the digest check. That exercises **internal consistency**, not resistance to a coherent hostile rewriter of payload and digest together.

Rejected values: `1.9`, `1.0`, `"1"`, `true`, `null`, `0`, `-1`.

### D. Public CLI error behavior

| Case | Error kind | Exit |
|------|------------|-----:|
| Malformed stored revision via `show` | `storage-failure` | 4 |
| Malformed stored revision via `list` | `storage-failure` | 4 |
| Same cases | Not `unexpected-failure` | — |
| Invalid caller revision (for example `--revision 0`) | `invalid-input` | 2 |
| Float / bool caller revision via Python API | `ContractError` | — |
| Authority flags on storage-failure JSON | both false | — |

### E. Valid controls

| Control | Result |
|---------|--------|
| Valid positive integer revisions | Retrieve and review normally |
| First-save / identical retry with `expected_previous_revision=0` | Works |
| Historical exact retry after later revision exists | Returns matching historical revision; latest pointer preserved |
| Rejected corrupted-state operations | No new records, no timestamp changes, no latest-pointer changes |

---

## 6. Regression coverage

Class: `StoredRevisionValidationRepairTests` in `runtime/tests/test_store.py`.

| Test | Covers |
|------|--------|
| `test_fractional_checkpoint_plan_revision_is_rejected` | Exact `1.9` row corruption; show; fresh review; list; identical retry; DB non-mutation |
| `test_related_stored_revision_locations_reject_corruption` | Plan / handoff row `plan_revision`; invalid latest + record revision; advance rejected; DB non-mutation |
| `test_payload_parent_revision_types_are_rejected` | JSON parent values `1.9`, `1.0`, `"1"`, `true`, `null`, `0`, `-1` |
| `test_cli_storage_failure_and_valid_controls` | CLI `storage-failure` exit 4; list failure; valid retrieve/review; expected `0`; historical retry; caller invalid-input |

Prior suites retained:

| Suite / class area | Status |
|--------------------|--------|
| Registration (25) | Passing |
| Planning / 2.1 chronology (36) | Passing |
| Increment-3 store baselines | Passing |
| Increment-3.1 Repair A (retry idempotency) | Passing |
| Increment-3.1 Repair B (handoff structure) | Passing |
| Increment-3.1 Repair C (metadata/payload consistency) | Passing |

---

## 7. Verification

### Focused store suite, then full runtime suite

```text
cd '.../KDP-PIN 5.0'
python3 -B -m unittest discover -s runtime/tests -p test_store.py -q
Ran 35 tests in 2.647s
OK

python3 -B -m unittest discover -s runtime/tests -q
Ran 96 tests in 3.973s
OK
```

| Suite | Count |
|-------|------:|
| Registration | 25 |
| Planning / chronology (includes 2.1) | 36 |
| Operational store (31 prior + 4 new) | 35 |
| **Total** | **96** |

All **92** pre-repair tests remained passing. Final counts are from actual discovery and execution.

### R1 verifier

```text
python3 -B KDP-PIN-5.0-R1/verify.py
Verified all file digests and 214 passages. Recovered 295,275 identical source bytes.
```

### Acceptance criteria status

| Criterion | Status |
|-----------|--------|
| Independently reproduced `1.9` defect rejected | Met |
| Related stored revision locations cannot bypass validation through conversion | Met |
| Valid integer revisions continue working | Met |
| Corrupted-state reads and retries leave the database unchanged | Met |
| Structured CLI errors distinguish stored corruption (exit 4) from invalid caller input (exit 2) | Met |
| All 92 pre-repair tests remain passing | Met |
| Final test counts taken from actual discovery/execution | Met (96 = 25+36+35) |
| Increment-2.1 chronology behavior remains passing | Met |
| All three original increment-3.1 repairs remain passing | Met |
| Execution and publication authorization remain false | Met |
| 43 imported-check accounting / R1 tree byte-identical to approved source | Met (39/39 tree files identical; digests match `SHA256SUMS`) |
| Original testing checkout branch, HEAD, index, and dirty-file contents preserved | Met |
| Existing unrelated work preserved; staging empty | Met |
| Runtime whitespace checks pass, including relevant untracked files | Met |
| No production operational database created as demonstration | Met |
| Schema remains version 1; no migration | Met |
| No staging, commit, push, merge, deploy, paid access, agent execution, or increment-4 work | Met |

### Preservation detail

| Check | Result |
|-------|--------|
| Implementation branch / HEAD | `kdp-pin-5.0-implementation` / `c32d4738376cbeed14689d23469c794869248d09` |
| Staging | Empty before and after |
| Increment-2.1 chronology files | Preserved (`runtime/records.py`, `runtime/tests/test_planning.py`) |
| Increment-3 / 3.1 store implementation and reports | Preserved; 3.2 surgically extended `store.py` / `test_store.py` / `README.md` |
| Prior increment-3 and 3.1 report MD/PDF | Untouched |
| Testing checkout branch / HEAD | `book2-avoidance-spec` / `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |
| Testing checkout dirty `result-A.json` digest | `d126a67cfe557b88827b52c5b9eda43b43acc32cbf4e060d888506091a31ae28` |
| Imported R1 tree vs approved source | 39/39 files byte-identical |
| Runtime whitespace | Clean |

---

## 8. Explicit boundary statements

- Records were saved and reviewed in temporary databases; **agents did not run**
- Storage and checkpoint review **did not** grant execution or publication authority
- **No** task was resumed
- **No** publication authority was granted
- **No** paid model access, paid API keys, subscriptions, overages, or top-ups were introduced
- The operational database remains **local persistence**, not a Recovery Agent or execution system
- This repair is **local stored-value consistency**, not a hostile-writer security redesign
- Digests and revision checks are **local integrity** checks, not cryptographic authenticity against a coherent rewriter
- Idempotent retries do **not** authorize repeating external actions
- **No** staging, commit, push, merge, rebase, publish, deploy, or start of increment 4

---

## 9. Remaining limitations / unverified behavior

These checks do **not** claim:

- Power-loss durability, backup recovery, or production crash recovery beyond application-level rollback tests
- Authenticated multi-user isolation
- Resistance to a coherent hostile rewriter that can change payload and digest together
- Actual Recovery Agent execution, model calls, scheduling, publication, or launch readiness
- That SQLite affinity preserves original insertion types for every writer
- Multi-writer coordination beyond the existing bounded busy error

Also unchanged and out of scope:

- JSON pack registry remains separate and was not migrated into SQLite
- No schema migration was required or performed
- No executor, resumption, publication pipeline, scheduling, network access, or provider integration

---

## 10. Stop condition

Increment 3.2 is complete and verified. Work remains uncommitted and unstaged on `kdp-pin-5.0-implementation` at HEAD `c32d4738376cbeed14689d23469c794869248d09`.

**Do not begin increment 4 from this report alone.**
