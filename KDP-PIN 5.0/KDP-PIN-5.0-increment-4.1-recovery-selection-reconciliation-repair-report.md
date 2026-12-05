# KDP-PIN 5.0 · Increment 4.1 Completion Report

**Recovery assessment selection and reconciliation explanation repair**
**Date:** 5 December 2026
**Status:** Verified complete; left uncommitted and unstaged
**Scope boundary:** Stop after increment 4.1 — do not begin increment 5

---

## 1. Verified branch, HEAD, staging, and initial baseline

| Item | Value |
|------|--------|
| Worktree | `/home/unloved/KDP_books-kdp-pin-5.0-implementation` |
| Branch | `kdp-pin-5.0-implementation` |
| HEAD (entry and exit) | `c32d4738376cbeed14689d23469c794869248d09` |
| HEAD discrepancy | None — matched the independently verified baseline |
| Staging before/after | Empty (0 staged files) |
| Pre-existing dirty work preserved | Increment-2.1 chronology repair + increments 3, 3.1, 3.2, and 4 (uncommitted working tree) |
| Original testing checkout | `/home/unloved/KDP_books` · branch `book2-avoidance-spec` · HEAD `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |
| Original index tree (exit) | `2694a349d90db102c4479ece0332670cd6cf47c6` |
| Approved specification source | `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |

R1 remained approved. No branch recreation, branch switch, reset, restore-from-HEAD, staging, commit, push, merge, rebase, publish, deploy, paid integration, agent launch, task resumption, publication, or increment-5 work occurred. Implementation and test commands were not run in the testing checkout. The HEAD hash does **not** identify a commit containing the increment-2.1–4 working-tree work.

### Settled decisions preserved

- KDP-PIN 5.0 R1 is approved.
- Distinct Documentation and Recovery Agent bindings in every Domain Pack.
- KDP.00–KDP.14, squads A–E, and authority boundaries remain.
- Demand-driven service selection; registration / planning / assessment / acknowledgment / execution / completion remain separate.
- Existing $20 Cursor subscription only; no paid API keys, subscriptions, overages, or paid fallbacks.
- Cursor subscription access does not establish programmatic model API entitlement.
- Accepted chronology, revision-retry, handoff-validation, retrieval-consistency, and stored-revision repairs remain authoritative.
- Assessments grant no execution or publication authority.
- Deterministic local assessments only — no task execution, resumption, model/network calls, publication, restoration, scheduling, or background workers.

### Initial baseline (before editing)

```text
cd '.../KDP-PIN 5.0'
python3 -B -m unittest discover -s runtime/tests -q
Ran 121 tests in 4.584s
OK
```

| Suite | Count |
|-------|------:|
| Registration | 25 |
| Planning / chronology | 36 |
| Operational store | 35 |
| Assessment services | 25 |
| **Total** | **121** |

---

## 2. Changed files and purpose of each change

| File | Purpose |
|------|---------|
| `runtime/services/recovery.py` | Require exact positive-integer `checkpoint_revision`; classify locally reconciled vs still-unresolved uncertain actions from the fresh reviewer |
| `runtime/service_cli.py` | Document mandatory `--checkpoint-revision`; structured `invalid-input` JSON + exit `2` for omission/invalid values; pass validated int into the service |
| `runtime/tests/test_services.py` | Update existing Recovery calls to supply explicit revisions; add exact-selection and reconciliation explanation regressions |
| `runtime/README.md` | Document mandatory revision, `locally_reconciled_actions`, and the three-way distinction of supplied / local reconciliation / external authority |
| `KDP-PIN-5.0-increment-4.1-recovery-selection-reconciliation-repair-report.md` | This report |

### Intentionally unchanged

| Area | Reason |
|------|--------|
| `DEFINITION` dictionaries (Documentation and Recovery) | Configuration fingerprints; byte-stable vs HEAD (`DEFINITION unchanged vs HEAD: True`) |
| Documentation assessment behavior | No demonstrated dependency in these two repairs |
| Operational-store schema / `show_record` latest-when-omitted semantics | Stricter revision rule is Recovery-assessment-only |
| Registration / planning public CLI | Out of scope |
| Shared binding helper / reviewer eligibility rules | Reused as-is; no second reconciliation engine |
| Prior increment reports | Preserved as historical records |

No narrow additive reviewer field was required. Classification reuses existing `prerequisite_outcome_records` and `local-reconciliation` assertions from the fresh reviewer.

---

## 3. Before/after — unpinned checkpoint selection

### Before (independently reproduced defect)

1. Save checkpoint revision 1.
2. Call `assess_recovery(... checkpoint_revision=None)` / CLI without `--checkpoint-revision`.
3. Assessment silently selected revision 1 (latest).
4. Save revision 2 with a new blocker.
5. Repeat the identical unpinned request → selected revision 2.
6. Explicit pin to revision 1 still selected revision 1.

The report disclosed the selected revision, but the caller did not choose that exact state.

### After

- Python omission (sentinel default), explicit `None`, booleans, floats (`1.0`), strings, zero, and negatives raise `ContractError` requiring a positive integer; omission never means latest.
- CLI omission or invalid revision strings return stderr JSON `{"error":"invalid-input",...}` with false authority flags and exit `2`.
- Explicit revision 1 remains selected after revision 2 is saved; revision 2 returns revision 2’s state; missing revision 9 raises structured missing-record/storage error without fallback.
- Retrieval, fresh review storage metadata, and assessment `checkpoint_binding.checkpoint_revision` all agree on the requested revision; disagreement rejects rather than combining revisions.

---

## 4. Required API/CLI revision behavior and exact error outcomes

### Python API

```text
assess_recovery(..., checkpoint_revision=<positive int>)
```

| Input | Outcome |
|-------|---------|
| Omitted | `ContractError`: required; omission does not select latest |
| `None` | Same `ContractError` |
| `True` / `False` / `1.0` / `"1"` / `0` / `-1` | `ContractError`: must be a positive integer |
| Valid `1`, `2`, … | Exact revision used for show, parent binding, fresh review, report, and assessment identity inputs |

Validation uses `type(value) is int` and `value >= 1` (no truthiness / coercion path).

### CLI

```text
python3 -B -m runtime.service_cli --db "$db" recovery-assessment \
  --domain-id ... --plan-id ... --plan-revision N \
  --checkpoint-id ... --checkpoint-revision N --evidence-root ...
```

| Input | Exit | Payload |
|-------|-----:|---------|
| Missing `--checkpoint-revision` | 2 | `invalid-input` on stderr + `NO_AUTHORITY` |
| `0`, `-1`, `1.0`, `true`, `latest` | 2 | `invalid-input` on stderr + `NO_AUTHORITY` |
| Valid positive decimal string | proceeds | Assessment JSON on stdout; exit 0 or 3 per review status |

General operational-store `show` may still retrieve latest when its own `--revision` is omitted.

---

## 5. Before/after — reconciled actions mislabeled unresolved

### Before

Fresh reviewer accepted local reconciliation evidence, included the step in `provenance.prerequisite_outcome_records`, and could return eligible-for-later-executor-review. Recovery assessment nevertheless copied every checkpoint-supplied uncertain action into `unresolved_uncertainty` and always requested reconciliation evidence.

### After

- Checkpoint-supplied uncertain actions remain unchanged under `checkpoint_supplied_state`.
- Actions accepted as usable by the fresh reviewer appear in `locally_reconciled_actions` with step ID, original classification `uncertain`, receipt/supporting evidence IDs, local acceptance label, and an explicit non-authority limitation.
- `unresolved_uncertainty` contains only uncertain actions that remain unresolved under the same fresh review.
- `resolution_needs` emits `uncertain-action` reconciliation requests only for still-unresolved actions.
- An action can be locally reconciled while the overall assessment stays blocked for an unrelated reason.
- Changed/missing/stale evidence on a later invocation re-runs the reviewer and updates classification; the saved checkpoint is not rewritten.

---

## 6. Reviewer signals reused for reconciliation classification

Local acceptance requires **both**:

1. Step ID present in `review.provenance.prerequisite_outcome_records` (usable after chronology / prerequisite invalidation), and
2. A matching `supplied_assertions` entry with `kind == "local-reconciliation"`.

A receipt alone, digest match alone, or a preliminary reconciliation assertion that was later removed from usable outcomes (chronology contradiction) is **not** treated as reconciled. Blocker strings are not parsed to decide acceptance.

---

## 7. Three distinct concepts preserved

| Concept | Where represented |
|---------|-------------------|
| Checkpoint-supplied state | `checkpoint_supplied_state` (immutable explanation of the saved record) |
| Fresh local reconciliation result | `locally_reconciled_actions` vs `unresolved_uncertainty` from this review |
| External truth / authority | Always false `execution_authorized` / `publication_authorized`; limitations on reconciled entries; provenance `not_performed` / `not_verified` |

No checkpoint rewrite, no moved persisted confirmed state, no claim of authenticated external completion.

---

## 8. Exact commands, exit codes, test counts, and observed results

### Focused assessment suite

```text
python3 -B -m unittest discover -s runtime/tests -p test_services.py -q
Ran 35 tests in 2.903s
OK
```

### Full suite

```text
python3 -B -m unittest discover -s runtime/tests -q
Ran 131 tests in 6.319s
OK
```

### R1 verifier

```text
python3 -B KDP-PIN-5.0-R1/verify.py
Verified all file digests and 214 passages. Recovered 295,275 identical source bytes.
```

Exit code `0`.

### Final counts (actual execution)

| Suite | Count |
|-------|------:|
| Registration | 25 |
| Planning / chronology | 36 |
| Operational store | 35 |
| Assessment services | 35 |
| **Total** | **131** |

Baseline 121 remained passing after updating Recovery call sites to supply explicit checkpoint revisions. Assertions were not weakened. Net new coverage: **+10** assessment tests (exact selection + reconciliation explanation).

---

## 9. Database/evidence non-mutation and repository preservation

| Check | Result |
|-------|--------|
| Assessments open the store read-only | Met |
| Temporary databases / evidence only in tests | Met |
| Explicit non-mutation regressions for DB + evidence bytes | Met |
| No production operational database created | Met |
| Staging empty at entry and exit | Met |
| Implementation HEAD unchanged | `c32d4738376cbeed14689d23469c794869248d09` |
| Original testing checkout branch/HEAD | `book2-avoidance-spec` / `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |
| Original checkout dirty set untouched (read-only preservation checks only) | Met |
| R1 tree vs approved source `f811444…` | 39/39 files byte-identical; SHA256SUMS 0 local mismatches |
| Imported specification integrity via R1 verifier | Met (214 passages; 295,275 recovered source bytes) |
| Service `DEFINITION` values unchanged vs HEAD | Met |
| Runtime trailing whitespace on edited/relevant sources | Clean (0 hits) |
| Prior increment 3 / 3.1 / 3.2 / 4 reports preserved | Met |

---

## 10. Remaining limitations or unverified behavior

- Deterministic local assessments only — not autonomous multi-agent execution or production recovery.
- No authenticated external outcomes, live authority, crash durability, or hostile-writer resistance from these tests.
- No assessment persistence table, job queue, scheduler, model provider, or network integration.
- General store latest-record retrieval remains available outside Recovery assessment; that is intentional.
- Programmatic model API entitlement remains unverified under the Cursor subscription constraint.

---

## 11. Confirmation that no staging, commit, push, merge, deployment, paid integration, agent execution, task resumption, publication, or increment-5 work occurred

Confirmed. Increment 4.1 stops here after the two bounded Recovery repairs, regressions, verification, and this report.
