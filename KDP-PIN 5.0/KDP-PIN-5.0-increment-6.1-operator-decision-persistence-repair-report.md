# KDP-PIN 5.0 · Increment 6.1 Completion Report

**Bounded repair of increment-6 operator-decision persistence**\
**Date:** 5 December 2026\
**Status:** Verified complete; left uncommitted and unstaged\
**Scope boundary:** Stop after increment 6.1 --- do not begin increment 7

---

## 1. Working location and starting baseline

| Item | Value |
|------|--------|
| Worktree | `/home/unloved/KDP_books-kdp-pin-5.0-implementation` |
| Branch | `kdp-pin-5.0-implementation` |
| HEAD (entry and exit) | `c06d6bc621d1eef2df41a9f5fdb66ef76a99c908` |
| Commit title | adding all implentation reports |
| Independently verified prior HEAD | `cb0ca65a04918f4b07aa95d0ef4eb155a26dad5c` (increment 6 was later committed in `c06d6bc`) |
| Staging before/after | Empty (0 staged files) |
| Pre-existing work preserved | Increment-6 implementation already present in HEAD; repair left uncommitted |
| Original testing checkout | `/home/unloved/KDP_books` · branch `book2-avoidance-spec` · HEAD `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |
| Approved specification source | `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |

R1 remained approved. No branch recreation, branch switch, reset, restore-from-HEAD, stash, specification reimport, registry migration, agent launch, commit, push, merge, rebase, publish, deploy, paid integration, Cursor launch, task execution, workflow advancement, publication, checkpoint mutation, action-outcome/reconciliation receipt creation, or increment-7 work occurred. Implementation and test commands were not run in the testing checkout.

### Settled decisions preserved

- KDP-PIN 5.0 R1 is approved.
- Distinct Documentation and Recovery Agent bindings in every Domain Pack.
- KDP.00--KDP.14, squads A--E, and authority boundaries remain.
- Demand-driven selection; registration / planning / assessment / work preparation / supplied results / operator decisions / accepted outcomes / execution remain separate.
- Existing $20 Cursor subscription only; no paid API keys, subscriptions, overages, or paid fallbacks.
- Cursor subscription access does not establish programmatic model API entitlement.
- The application does not automate Cursor, invoke a Cursor CLI, manage Cursor credentials, or purchase access.
- Accepted chronology, stored-revision, handoff-validation, retry, exact-checkpoint-selection, and reconciliation-reporting repairs remain authoritative.
- Increment-5 supported-work allowlist and protected-step exclusions remain unchanged.
- Increment-6 decision request/record kinds and CLI command names remain.

### Initial baseline (before repair)

```text
HEAD c06d6bc621d1eef2df41a9f5fdb66ef76a99c908
git status: clean working tree (increment 6 already committed)
Independently verified entry suite: 176 runtime tests passed; R1 verify passed
Three temporary-fixture probes independently reproduced defects A/B/C
```

| Suite (entry) | Count |
|---------------|------:|
| Prior suites retained | 153 |
| Operator decisions (increment 6) | 23 |
| **Total** | **176** |

---

## 2. What was repaired

Increment 6.1 is a **bounded repair** of three independently reproduced defects in increment-6 operator-decision persistence. It does not add execution, scheduling, model calls, network access, publication, a new database, operational-store schema changes, automatic supersession/revocation, workflow completion receipts, or a broadened supported-work allowlist.

This repair does **not** fabricate real owner decisions, authenticate reviewers, advance checkpoints or workflows, create action-outcome or reconciliation receipts, grant publication/spending authority, or launch agents/models.

### Files

| File | Purpose |
|------|---------|
| `runtime/work_decisions.py` | Historical identical-retry path; cleanup receipt + reconciliation; caller-path confinement before symlink resolve |
| `runtime/work_cli.py` | Exit `5` when a recorded/verified decision has `cleanup_status` `pending` or `blocked` |
| `runtime/tests/test_work_decisions.py` | Focused failing-then-passing regressions for defects A/B/C and CLI semantics (45 total decision tests) |
| `runtime/README.md` | Documented historical retry vs new acceptance vs fresh review; cleanup; path confinement; exit codes |
| `KDP-PIN-5.0-increment-6.1-operator-decision-persistence-repair-report.md` | This report |
| `KDP-PIN-5.0-increment-6.1-operator-decision-persistence-repair-report.pdf` | PDF of this report |

### Intentionally unchanged

| Area | Reason |
|------|--------|
| Approved specifications / R1 packaged sources | Byte integrity must not drift |
| Historical increment reports | Preserved as evidence |
| Original testing checkout | Read-only preservation only |
| Operational-store schema / existing records | Decisions remain operator-managed JSON files |
| Work-packet/result contracts and supported-work allowlist | No unavoidable compatibility issue required changes |
| Documentation / Recovery DEFINITION dictionaries | Configuration fingerprints must not drift |
| Increment-1 registry repair behavior | Inspected for patterns; not copied blindly; registry code untouched |

### Architecture preserved

- Explicit `--decision-dir` distinct from evidence and output roots
- Immutable decision JSON with content fingerprint
- Commands remain `record-work-decision`, `show-work-decision`, `review-work-decision`
- Reviewer identity remains `supplied-operator-assertion`
- Fresh acceptance still requires current structural validation for **new** identities
- Operational store opened read-only; schema unchanged
- Authority / advancement flags remain false

---

## 3. Defect A --- identical save retries depended on evidence freshness

### Reproduced failures

**A1.** Record a valid acceptance, alter the output file, retry the exact same request.\
Observed: `WorkBlocked: acceptance requires a fresh structurally-validated produced result.`

**A2.** Record a valid acceptance, advance the injected clock by 25 hours, retry the exact same request.\
Observed: `ContractError: reviewed_at is outside the local 24-hour review-time policy window.`

In both cases the immutable historical record still existed, but the caller could not recover the successful save through an identical retry.

### Root cause

`record_work_decision` parsed the request against the current clock and re-ran acceptance validation **before** checking whether an identical decision already existed. That collapsed three distinct concerns into one path:

1. Creating a new acceptance
2. Recovering a previously recorded identical decision
3. Reviewing whether that historical decision still applies now

### After repair

For an existing exact decision identity:

- Validate stored record and incoming request structure/bindings
- Compare meaningful semantic request content
- If identical, return the historical record without rewriting bytes, `recorded_at`, or other historical fields
- Do not require current evidence to remain valid merely to recover that historical save
- Do not reject solely because `reviewed_at` is now older than the policy window
- Label clearly: `decision_origin: historical-existing`, `newly_granted_acceptance: false`, `current_applicability_claimed: false`

Fresh applicability remains a **separate** `review-work-decision` concern. A stale/blocked fresh assessment must not conceal that the historical save succeeded, and must not describe the old acceptance as currently applicable.

For a conflicting request under an existing identity: return `DecisionConflict` based on meaningful content; preserve the existing record; do not let evidence staleness or review age obscure the identity conflict.

For a **new** identity: keep the current review-time policy; require fresh validation before acceptance; changed evidence, missing outputs, stale checkpoints, blocked producer results, or invalid bindings still prevent new acceptance.

The historical-retry path cannot accept a different result, bypass binding validation, or fabricate present authorization.

---

## 4. Defect B --- cleanup failure made a recorded decision unretryable

### Reproduced failure

Writer uses temporary file + final hard link. If removal of the temporary name fails after final creation, the first attempt correctly reports `status: recorded` with `cleanup_status: pending`. An identical retry then raised:

`DecisionPersistenceError: existing decision entry must be a regular single-link file`

### Root cause

The retry path demanded a regular single-link file before recognizing an identical historical record, so the implementation-created two-link residual blocked recovery even though final creation had succeeded.

### After repair

Preserve truthful reporting that final creation succeeded. Provide safe reconciliation for the temporary-link state created by this implementation:

- Newly created files may embed an internal `_decision_persistence` receipt with exact temporary basename, device, and inode
- The receipt is **not** part of the logical content fingerprint
- After the injected cleanup error is removed, an identical retry reconciles that known residual when contents match, the receipt identifies the final file, and both names are regular hard links to the same file with exactly two links (`cleanup_status: reconciled`)
- Final logical contents, recorded fields, file identity, and modification time remain unchanged during link-only cleanup
- A further identical retry behaves normally (`cleanup_status: complete`)
- Repeated cleanup failure remains explicit and does not corrupt or replace the record

Safe handling retained for arbitrary extra links, misleading temporary filenames, replaced temporary files, symlinks, different content under the same identity, and residual states whose provenance cannot be established. Ambiguous/legacy residuals return `cleanup_status: blocked` without destructive cleanup. Ordinary increment-6 records without a receipt remain readable and idempotent; their unverifiable residual links cannot be removed automatically.

A filename prefix alone never authorizes deletion. Failures before final creation leave no falsely complete decision; if both writing and cleanup fail, the original error is preserved and the cleanup error is reported with it.

Pattern inspiration: increment-1.1 registry `_registration` receipt / reconcile path. Registry behavior was not changed.

---

## 5. Defect C --- decision paths resolved before symlink validation

### Reproduced failure

Supply a decision-directory symlink pointing at a different temporary directory. Record a valid decision. The operation succeeded and wrote into the symlink target. No concurrent filesystem mutation was required.

### Root cause

`_open_decision_dir` called `Path.resolve()` before checking the supplied path, erasing evidence that the caller supplied a symlink.

### After repair

Validate the caller-supplied path **before** resolving away symlinks. Apply consistent confinement to recording, identical retries, historical retrieval, fresh applicability review, and temporary cleanup reconciliation.

Reject:

- Symlinked decision directories
- Symlinked parent components
- Traversal components (`..`)
- Missing / non-directory paths
- Overlap or nesting with evidence/output roots
- Symlinked decision-file targets, including links to another file within the same directory
- Nonregular targets where a regular decision file is required

EvidenceRoot protections are not weakened. This increment does **not** promise security against hostile concurrent directory mutation; that limitation remains explicit.

---

## 6. Historical retry vs new acceptance vs fresh review

| Path | Command / outcome | Requires in-window `reviewed_at` | Requires fresh evidence validity | Claims current applicability |
|------|-------------------|----------------------------------|----------------------------------|------------------------------|
| New acceptance | `record-work-decision` → `decision_origin: created` | Yes | Yes (for accept) | No |
| Identical historical retry | `record-work-decision` → `decision_origin: historical-existing` | No | No | No (`current_applicability_claimed: false`) |
| Fresh applicability review | `review-work-decision` → `applicable` / `stale` / `invalid` / `non-acceptance-preserved` | N/A (uses historical record) | Yes (re-validates now) | Status reports applicability separately |

Machine-readable labels added/used without silently redefining prior success meanings:

- `decision_origin`: `created` | `historical-existing`
- `newly_granted_acceptance`: true only for a newly created accept
- `current_applicability_claimed`: false on record/retry paths
- `cleanup_status`: `complete` | `pending` | `reconciled` | `blocked`

---

## 7. CLI exit codes (updated)

| Exit | Meaning |
|-----:|---------|
| 0 | New decision recorded with `cleanup_status: complete`; identical historical decision returned with complete/reconciled cleanup; historical show; fresh review `applicable` or `non-acceptance-preserved` |
| 5 | Decision created or identical historical decision verified, but `cleanup_status` is `pending` or `blocked` (stdout JSON; stderr empty). Exit 5 means the immutable decision exists --- it is not a claim that no decision was saved |
| 3 | New acceptance blocked by fresh validation (stdout); decision-identity conflict (stderr); fresh review `stale` or `invalid` (stdout) |
| 2 | Invalid request/bindings (stderr) |
| 4 | Decision-directory or storage failure (stderr) |

Success never means publication approval or workflow completion.

---

## 8. Temporary demonstrations (outside both repositories)

```text
DEMO1_CREATE recorded created complete
DEMO1_HISTORICAL_RETRY unchanged historical-existing False False
DEMO2_FRESH_REVIEW stale historical_unchanged= True
DEMO3_CLEANUP_PENDING recorded pending created
DEMO3_RECONCILED unchanged reconciled historical-existing
DEMO4_SYMLINK_REJECTED ContractError decision directory must not use symlinked directories or parents
DEMO4_TARGET_UNCHANGED True entries 0
DEMOS_OK
```

Demonstrations used disposable directories and fixture reviewer identities only.

---

## 9. Tests and verification results

### Focused decision tests

```text
python3 -B -m unittest discover -s runtime/tests -p 'test_work_decisions.py' -v
Ran 45 tests in ~3.8s
OK
```

Coverage includes the original increment-6 suite plus increment-6.1 regressions for:

1. Identical retry after output contents change
2. Identical retry after 25 hours
3. Unchanged historical bytes / `recorded_at`
4. Fresh review still reports stale/blocked separately
5. New acceptance with stale evidence remains blocked
6. New acceptance with expired review timestamp remains invalid
7. Conflicting same-ID request produces conflict even when evidence is stale
8. Altered bindings cannot use the historical-retry path
9--19. Cleanup pending, reconcile, repeated failure, extra links, replaced temps/symlinks, conflict preservation, legacy ordinary records, unverifiable legacy residuals, pre-final write failure
20--25. Symlinked root/parent, traversal/invalid dirs, overlap rejection, symlinked decision-file targets, ordinary paths still work
26--30. CLI historical vs fresh labeling, cleanup exit `5`, fresh applicability separation, exit-code behavior, no mutation of store/evidence/outputs beyond intentional demo tamper

### Full runtime suite

```text
python3 -B -m unittest discover -s runtime/tests
Ran 198 tests in ~12.3s
OK
```

| Suite (exit) | Count |
|--------------|------:|
| Prior coverage retained | 176 |
| New 6.1-focused cases (net) | 22 |
| **Total** | **198** |

A `TemporaryDirectory` ResourceWarning may still appear; no failures.

### R1 verifier

```text
python3 -B KDP-PIN-5.0-R1/verify.py
Verified all file digests and 214 passages. Recovered 295,275 identical source bytes.
```

### Import integrity

43 imported specification files byte-identical against approved source commit `f81144407037f7e10c1c669c37b42e3fa54a0ad4`.

### Independent review confirmation

Independent review passed: all 45 decision tests, all 198 runtime tests, the R1 verifier, the 43-file source-preservation comparison, and an additional combined cleanup-failure / stale-evidence / 25-hour-retry scenario.

### Whitespace and `git diff --check` cleanup

Independent review found one remaining cosmetic issue: `git diff --check` exited `2` because `runtime/tests/test_work_decisions.py:911` had an extra blank line at EOF.

Cleanup performed: removed only that extra blank line while preserving the normal final newline. No runtime behavior changed.

```text
git diff --check
# exit code: 0
```

Changed runtime files otherwise checked: no trailing-whitespace issues. Historical source whitespace was not altered.

---

## 10. Read-only and repository-preservation results

| Check | Result |
|-------|--------|
| Operational store opened read-only for record/review | Yes |
| No network / model / Cursor automation / subprocess agent / scheduler | Yes |
| No action-outcome or reconciliation receipt created | Yes |
| No checkpoint updated; no workflow advanced | Yes |
| Staging empty at entry and exit | Yes |
| HEAD unchanged | `c06d6bc621d1eef2df41a9f5fdb66ef76a99c908` |
| Original testing checkout branch/HEAD preserved | `book2-avoidance-spec` / `f811444…` |
| Protected original-checkout file fingerprints | Unchanged |
| Approved specification files | 43/43 byte-identical |
| Prior increment reports (including increment-6 MD/PDF) | Unchanged |
| Unrelated pre-existing dirty files in testing checkout | Preserved |
| Only repair-scope files modified | `work_decisions.py`, `work_cli.py`, `test_work_decisions.py`, `README.md` (+ this report pair) |

---

## 11. Remaining limitations and unverified behavior

- Reviewer identity remains a supplied local assertion; not authenticated.
- No real owner decision was fabricated.
- No task was automatically completed.
- No action-outcome or reconciliation receipt was created.
- No checkpoint was changed; no workflow was advanced.
- No agent/model was launched.
- Publication and spending remain unauthorized.
- No supersession/revocation arbitration.
- Cleanup reconciliation authorizes deletion only for this implementation's recorded temporary-link provenance; filename prefixes alone never authorize deletion.
- Concurrent hostile directory mutation is out of scope.
- Accepted results are not yet integrated into workflow progression (later bounded task).
- Increment 7 remains out of scope.

---

## 12. Confirmation of stop condition

No staging, commit, push, merge, deployment, paid integration, Cursor launch, task execution, workflow advancement, publication, checkpoint mutation, or increment-7 work occurred.

**Increment 6.1 is complete. Stop.**
