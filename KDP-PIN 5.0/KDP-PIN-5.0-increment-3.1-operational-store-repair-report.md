# KDP-PIN 5.0 · Increment 3.1 Completion Report

**Bounded repair of the increment-3 operational store**  
**Date:** 4 December 2026  
**Status:** Verified complete; left uncommitted and unstaged  
**Scope boundary:** Stop after increment 3.1 — do not begin increment 4

---

## 1. Working location and starting baseline

| Item | Value |
|------|--------|
| Worktree | `/home/unloved/KDP_books-kdp-pin-5.0-implementation` |
| Branch | `kdp-pin-5.0-implementation` |
| HEAD (entry and exit) | `c32d4738376cbeed14689d23469c794869248d09` |
| HEAD discrepancy | None — matched the independently observed baseline |
| Staging before/after | Empty (0 staged files) |
| Pre-existing dirty work preserved | Increment-2.1 chronology repair + increment-3 operational store (uncommitted working tree) |
| Original testing checkout | `/home/unloved/KDP_books` · branch `book2-avoidance-spec` · HEAD `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |
| Approved specification source | `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |

R1 remained approved. No branch recreation, branch switch, reset, restore-from-HEAD, specification reimport, registry migration, agent launch, commit, push, merge, rebase, publish, or deploy was performed. Implementation commands were not run in the testing checkout.

### Settled decisions preserved

- KDP-PIN 5.0 R1 is approved.
- Every Domain Pack requires distinct Documentation Agent and Recovery Agent bindings.
- KDP.00–KDP.14, squads A–E, and their authority boundaries remain.
- Registration does not mean execution; agent selection remains demand-driven.
- Existing $20 Cursor subscription only; no paid API keys, additional subscriptions, overages, top-ups, paid services, or paid model fallbacks.
- Cursor subscription access does not establish programmatic model API entitlement.
- Storage and checkpoint review never grant execution or publication authority.
- Increment-2.1 supporting-result chronology repair remains authoritative.

### Initial baseline (before repair)

```text
cd '.../KDP-PIN 5.0'
python3 -B -m unittest discover -s runtime/tests -q
Ran 80 tests in 2.627s
OK
```

| Suite | Count |
|-------|-------|
| Registration | 25 |
| Planning / chronology (includes 2.1) | 36 |
| Store (increment 3) | 19 |
| **Total** | **80** |

The earlier “71 before increment 3” figure was incorrect for this worktree. Actual discovery before this repair was **80**.

---

## 2. What was repaired

Increment 3.1 is a **bounded repair** of three independently confirmed defects in the increment-3 operational store. It does not add execution, scheduling, model calls, network access, publication, a new database product, or a storage-schema migration.

This repair does **not** execute planned work, launch agents, restore services, publish, resume tasks, or grant authority.

### Files

| File | Purpose |
|------|---------|
| `KDP-PIN 5.0/runtime/records.py` | Added `validate_handoff_structure()`; `validate_handoff()` reuses it then performs confined evidence-file checks |
| `KDP-PIN 5.0/runtime/store.py` | Retry idempotency for committed revisions; mandatory handoff structural validation; retrieval metadata/payload/parent consistency |
| `KDP-PIN 5.0/runtime/tests/test_store.py` | Twelve new repair regressions; updated stale-vs-conflict expectation after intended-next semantics |
| `KDP-PIN 5.0/runtime/README.md` | Documented retry semantics, handoff validation, retrieval checks, and list provenance |
| `KDP-PIN 5.0/KDP-PIN-5.0-increment-3.1-operational-store-repair-report.md` | This report (new) |
| `KDP-PIN 5.0/KDP-PIN-5.0-increment-3.1-operational-store-repair-report.pdf` | PDF companion (optional deliverable) |

`runtime/state_cli.py` was left unchanged in public CLI shape: `--evidence-root` remains optional on `save-handoff`, but omitting it no longer bypasses structural validation.

Pre-existing increment-2.1 chronology behavior was preserved. The prior increment-3 report was not overwritten.

### Architecture preserved

- Standard-library SQLite storage; schema version `1`; store kind `kdp-pin-operational-store`
- Explicit database selection and initialization
- Read-only opens for `list`, `show`, and checkpoint review
- Parameterized SQL; bounded payloads; path protections
- Transaction rollback; bounded busy/locked handling
- Immutable revision history
- Separation between storage success and review eligibility
- Ability to save structurally valid blocked or uncertain checkpoints
- Fresh evidence and time checks on each checkpoint review
- Increment-2.1 chronology checks and false authority flags
- Existing JSON registration store

---

## 3. Defect A — retries after a committed revision update

### Reproduced failure

1. Save plan revision 1.
2. Save a changed payload with `expected_previous_revision=1` → store commits revision 2.
3. Caller loses the response.
4. Repeat the identical revision-2 save request, including `expected_previous_revision=1`.

**Actual (before repair):** `stale expected revision 1; latest is 2`  
**Required:** recognize the already-committed identical operation; return `already-present` identifying the saved revision; do not insert another revision or change timestamps, payloads, or latest pointers.

### Final retry semantics

Shared path: `_save_versioned()` / `_idempotent_existing()` for plans, handoffs, and checkpoints, inside the existing transaction boundary.

For an explicit expected previous revision `N`:

| Condition | Result |
|-----------|--------|
| Intended next is `N+1` | Always |
| `N+1` exists and canonical payload + bindings match | `already-present` for revision `N+1`; no write; timestamps unchanged; latest unchanged |
| `N+1` exists with different content/bindings | `StoreConflict` |
| `N+1` does not exist and latest equals `N` | Create `N+1` |
| `N+1` does not exist and latest ≠ `N` | Genuinely stale — conflict/error; no write; no overwrite |
| Exact historical retry after later revisions exist | May return the matching historical revision; **must not** move latest backward |
| Identical save of current latest content | Remains documented no-op `already-present` |
| First revision with expected previous `0` (or omitted when empty) | Create or identical-retry revision `1` consistently |
| Boolean, negative, or unsupported revision types | Rejected by Python API (`ContractError`); not reliant on CLI parsing alone |
| Corrupted existing row on retry | Not reported as a successful match |

Idempotency is a **local record-write** property only. It does not authorize retrying an external action.

### Regression coverage (Repair A)

| Test | Covers |
|------|--------|
| `test_lost_response_retry_after_revision_advancement` | Lost-response identical retry after advancement |
| `test_initial_save_identical_retry_with_expected_zero` | Initial-save identical retry with expected `0` |
| `test_historical_retry_does_not_move_latest` | Exact historical retry; latest preserved |
| `test_invalid_expected_revision_arguments_rejected` | Bool / negative / float / invalid show revision |
| `test_retry_semantics_cover_handoff_and_checkpoint` | Same semantics for handoff and checkpoint; conflict on different payload at intended revision |
| Existing revision tests (updated) | Different payload at intended revision → conflicting payload; genuinely stale expected → stale |

---

## 4. Defect B — mandatory handoff structural validation

### Reproduced failure

CLI allowed omission of `--evidence-root`. Without that argument, saving a handoff skipped `validate_handoff()` and checked only plan scope.

Independently reproduced invalid handoff:

- Same nonexistent foreign-domain identity as sender and recipient
- Artifact digest different from the saved plan
- Command returned exit `0` and `status: created`

### Required behavior implemented

Every handoff save validates, whether or not an evidence folder is supplied:

- Exact binding to the selected saved parent plan
- Domain, task, plan, pack version, configuration fingerprint, and plan fingerprint
- Sender and recipient membership in the selected Domain Pack
- Distinct sender and recipient identities
- Exact required artifact references (IDs, revisions, paths, digests)
- Required evidence-reference relationships and consistency
- Existing acknowledgment structure and recipient binding

### Shared validation design

1. `validate_handoff_structure(handoff, plan, manifest)` in `runtime/records.py` — structural rules only; does not open evidence files.
2. `validate_handoff(...)` calls the structure helper, then confined `EvidenceRoot` digest checks.
3. `save_handoff()` always runs structural validation after binding to the saved parent plan.
4. If caller-provided manifests are omitted, the validated saved parent-plan manifest is used. Omitting optional arguments never bypasses required structural checks.

### Evidence-verification provenance

| Mode | Behavior |
|------|----------|
| No evidence folder | Structurally valid handoff may still be saved. Provenance states evidence-file contents were **not** verified and checked file digests are **not** claimed. |
| Evidence folder supplied | Existing confined file access and digest checks retained; provenance records verification against the evidence root. |
| Either mode | No manufactured acknowledgment, delivery, acceptance, or completion. Rejected saves insert no record and do not advance latest. |

### Regression coverage (Repair B)

| Test | Covers |
|------|--------|
| `test_valid_handoff_without_evidence_root_records_provenance` | CLI valid save without evidence folder; accurate provenance; no acknowledgment |
| `test_invalid_handoffs_rejected_without_evidence_root` | Foreign/unknown sender/recipient; sender=recipient; wrong digest/revision; missing evidence; wrong binding; no DB mutation |
| `test_python_api_omitted_manifest_still_validates_and_evidence_root_checks_files` | Python API without manifests; structure still enforced; evidence folder still checks files |

---

## 5. Defect C — validate stored metadata, payloads, and parent bindings on retrieval

### Reproduced failure

In a temporary database, changing only a plan row’s `task_id` to `unrelated-task` left the stored payload and payload digest unchanged. `show_record()` still returned:

- `status: retrieved`
- Reconstruction status: `compatible`
- Metadata task: `unrelated-task`
- Payload task: `listing-task`

### Required behavior implemented

Before returning a successfully retrieved record, `show_record()` / fresh saved-checkpoint review now:

1. Check the payload digest.
2. Validate supported kind, format/schema, and required structure.
3. Parse the relevant typed scope or record.
4. Compare metadata with the payload’s identities and bindings.
5. Validate the applicable saved parent-plan reference (handoffs/checkpoints).
6. For plans: reconstruct from saved request and manifest using the current supported planner; compare saved scope, fingerprints, and generated plan snapshot.

Checked fields include domain; record type and record identity; task and plan identity; record and parent-plan revisions where represented; pack version; configuration fingerprint; plan fingerprint. Canonical JSON-compatible comparison is used so tuple/list serialization differences are not mistaken for meaningful changes.

A mismatch produces an explicit structured error. The store does **not** return `retrieved`/`compatible`, silently repair the database, substitute another parent revision, or refresh timestamps. Idempotent retries also refuse to treat a corrupted existing record as a successful match.

`list` remains a metadata-only inventory. Its provenance explicitly states that listed records did **not** undergo full payload/reconstruction validation.

Ordinary retrieval validates stored structure and bindings without requiring live evidence files. Fresh checkpoint review still independently checks current evidence and time.

These are local consistency checks. They do **not** claim cryptographic authenticity or resistance to an attacker who can coherently rewrite the entire database.

### Regression coverage (Repair C)

| Test | Covers |
|------|--------|
| `test_metadata_only_task_mismatch_is_rejected` | Metadata-only `task_id` mismatch; list provenance; no write on rejected read |
| `test_domain_record_identity_and_fingerprint_mismatches` | Configuration / plan fingerprint and identity mismatches |
| `test_parent_binding_and_malformed_child_payloads` | Wrong parent revision in payload; unsupported checkpoint schema; no writes |
| `test_generated_plan_snapshot_mismatch_and_domain_isolation_round_trip` | Generated-plan snapshot inconsistency; same local IDs independent across domains |

---

## 6. CLI and observed repair outcomes

Public CLI commands are unchanged in surface form. Relevant handoff note: `--evidence-root` remains optional, but structural validation always runs.

### Observed temporary-directory defect rechecks (after repair)

| Case | Result |
|------|--------|
| Lost-response plan retry with `expected_previous_revision=1` after rev 2 committed | `already-present`, revision `2`, timestamps unchanged |
| Invalid handoff without `--evidence-root` (foreign sender=recipient, wrong digest) | Exit `2`, `invalid-input`; no created record |
| Metadata-only `task_id` corruption then `show` | Structured `StoreError`: stored metadata `task_id` does not match payload |

### Exit codes (`runtime.state_cli` family; unchanged meanings)

| Code | Meaning |
|------|---------|
| 0 | `created`, `already-initialized`, `already-present`, `new-revision`, successful list/show, or eligible review |
| 2 | Invalid input (stderr JSON) |
| 3 | Conflict/stale revision (stderr), or blocked checkpoint review (stdout) |
| 4 | Missing store/record, unsupported schema, reconstruction mismatch, storage busy/failure, unexpected failure |

These codes do not redefine `runtime.register` or `runtime.planning_cli`.

---

## 7. Verification

### Unit tests

```text
cd '.../KDP-PIN 5.0'
python3 -B -m unittest discover -s runtime/tests -q
Ran 92 tests in 2.568s
OK
```

| Suite | Count |
|-------|-------|
| Registration (baseline) | 25 |
| Planning / chronology (baseline, includes 2.1) | 36 |
| Store (19 increment-3 + 12 repair regressions) | 31 |
| **Total** | **92** |

All **80** pre-repair baseline tests remain passing.

### Acceptance criteria status

| Criterion | Status |
|-----------|--------|
| Three independently reproduced defects fixed | Met |
| Each repair has meaningful regression coverage | Met (12 new tests across A/B/C) |
| All 80 baseline tests remain passing | Met |
| Final counts from actual execution | Met (92 = 25+36+31) |
| Identical revision retries return existing record without duplicates/state changes | Met |
| Invalid handoffs cannot bypass structural validation by omitting evidence folder | Met |
| Stored metadata/payload/parent inconsistencies rejected explicitly | Met |
| Blocked/uncertain but structurally valid checkpoints remain storable | Met (existing suite) |
| Valid checkpoint review still works after close/reopen | Met (existing suite) |
| Changed or stale evidence still blocks fresh review | Met (existing suite) |
| Increment-2.1 chronology contradiction still blocks with no eligible candidates | Met (existing suite) |
| Execution and publication authority remain false | Met |
| Read operations do not modify database contents or evidence files | Met |

### R1 and imports

```text
python3 -B KDP-PIN-5.0-R1/verify.py
Verified all file digests and 214 passages. Recovered 295,275 identical source bytes.
```

Imported R1 tree digests matched the approved testing-checkout source (39/39 files identical, including `SHA256SUMS` and `verify.py`). Accounting remains consistent with the prior **43** imported-check units (tree + checksum/verifier units).

### Preservation

| Check | Result |
|-------|--------|
| Implementation branch / HEAD | Unchanged |
| Staging | Empty |
| Increment-2.1 chronology | Preserved (36 planning tests still pass; chronology rules not rewritten beyond handoff split) |
| Increment-3 store implementation | Preserved and surgically extended |
| Prior increment-3 report MD/PDF | Untouched |
| Testing checkout branch/HEAD/dirty set | Unchanged; dirty `result-A.json` digest `d126a67cfe557b88827b52c5b9eda43b43acc32cbf4e060d888506091a31ae28` |
| Runtime whitespace on edited Python | Clean |
| No production operational DB created as demonstration | Met (tests use temporary directories) |

---

## 8. Explicit boundary statements

- Records were saved and reviewed; **agents did not run**
- Saving evidence **did not** authenticate an outcome or authorization
- **No** task was resumed
- **No** publication authority was granted
- **No** paid model access, paid API keys, subscriptions, overages, or top-ups were introduced
- The operational database remains **local persistence**, not a Recovery Agent or execution system
- Idempotent retries do **not** authorize repeating external actions
- Retrieval consistency checks are **local**, not cryptographic authenticity against a coherent rewriter
- **No** staging, commit, push, merge, rebase, publish, deploy, or start of increment 4

---

## 9. Remaining limitations

- One logical writer; busy database yields a bounded error without retry loops
- Digests are local integrity checks, not signatures against a hostile coherent rewriter
- Application rollback tests do not claim power-loss durability, backup recovery, or production crash recovery
- JSON pack registry is unchanged and not migrated into SQLite
- No schema migration was required or performed
- No executor, resumption, publication, scheduling, model calls, or network access
- Domain isolation is logical, not authenticated multi-user access control
- Not verified from these tests: Recovery Agent execution, multi-writer safety, or hostile full-database rewrite resistance

---

## 10. Stop condition

Increment 3.1 is complete and verified. Work remains uncommitted and unstaged on `kdp-pin-5.0-implementation`.

**Do not begin increment 4 from this report alone.**
