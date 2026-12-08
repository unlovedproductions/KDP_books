# KDP-PIN 5.0 · Increment 7 Completion Report

**Accepted-result checkpoint proposals (read-only)**\
**Date:** 8 December 2026\
**Status:** Verified complete; left uncommitted and unstaged\
**Scope boundary:** Stop after increment 7 — do not begin increment 8; do not apply proposals

---

## 1. Working location and verified baseline

| Item | Value |
|------|--------|
| Worktree | `/home/unloved/KDP_books-kdp-pin-5.0-implementation` |
| Branch | `kdp-pin-5.0-implementation` |
| HEAD (entry and exit) | `9442903967bf0ed3c23cd4d88fd90a90640d0b9d` |
| Commit title | Repair operator decision retries, cleanup recovery, and path confinement |
| Staging before/after | Empty (0 staged files) |
| Pre-existing work preserved | No foreign uncommitted runtime changes at entry; HEAD matched the required baseline |
| Original testing checkout | `/home/unloved/KDP_books` · branch `book2-avoidance-spec` · HEAD `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |
| Approved specification source | `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |

R1 remained approved. No branch switch, reset, stash, clean, commit, push, merge, paid integration, Cursor launch, task execution, checkpoint mutation, decision rewrite, or increment-8 work occurred. Implementation commands were not run in the protected original checkout.

### Settled decisions preserved

- KDP-PIN 5.0 R1 is approved.
- Distinct Documentation and Recovery Agent bindings in every Domain Pack; shared implementations remain demand-driven.
- KDP.00–KDP.14, squads A–E, KDP.00 coordination, and KDP.12 independent compliance remain.
- Existing $20 Cursor subscription only; no paid API keys, subscriptions, or external model integrations.
- Distinctions preserved among registration, structural validation, operator assertions, acceptance, local evidence, checkpoint persistence, workflow eligibility, execution, and publication authority.
- Increment 6.1 historical retries, immutable decisions, cleanup receipts, path protections, and exit-code behavior remain intact.

### Entry baseline

```text
HEAD 9442903967bf0ed3c23cd4d88fd90a90640d0b9d
git status: clean
Independently verified prior suite: 198 runtime tests; R1 verifier 214 passages / 295,275 recovered source bytes; 43 imported sources byte-identical
```

---

## 2. Scope

This increment delivers a working, tested **read-only proposal path** for recording one accepted local work result in a subsequent checkpoint revision.

It does **not**:

- write evidence files
- save a checkpoint or move a latest pointer
- alter a decision or run decision cleanup reconciliation
- execute work, launch Cursor, call a model, schedule work, publish, or spend
- add support beyond the existing three allowlisted work cases
- provide an apply command (later increment)

---

## 3. Architecture and reuse

Reuse choices (no second persistence layer; no duplicated eligibility engine):

| Existing component | Reuse |
|--------------------|--------|
| `review_work_decision` | Fresh accept applicability; historical acceptance alone is insufficient |
| `review_checkpoint` | Candidate assessment against existing rules |
| `ProposedEvidenceOverlay` (new tiny seam in `records.py`) | Resolve only declared proposed refs from in-memory bytes; default callers unchanged |
| `EvidenceRoot` / decision-dir confinement helpers | Input/output/decision root validation and digest checks |
| `show_record` (exact + latest) | Exact base revision validation and superseded detection |
| `local-step-result` / `local-action-outcome` schemas | Narrow receipt bodies unchanged |
| `supported_work` allowlist | Only market-competition, reader-demand, research_sample review-brief |
| SQLite store opened `readonly=True` | No schema migration |

Preferred shape delivered: one proposal module, one CLI command (`propose-work-checkpoint`), focused tests, and README documentation.

---

## 4. Changed files

| File | Purpose |
|------|---------|
| `runtime/records.py` | Optional `ProposedEvidenceOverlay` + `evidence_overlay` parameter on `review_checkpoint` / `_checked_evidence`; ordinary callers omit it |
| `runtime/work_checkpoint_proposal.py` | Proposal request/response contracts; `propose_work_checkpoint`; test-only materialization helper |
| `runtime/work_cli.py` | `propose-work-checkpoint` JSON CLI entry point |
| `runtime/tests/test_work_checkpoint_proposal.py` | Focused Increment 7 regressions (18 tests) |
| `runtime/README.md` | Proposal contract, command syntax, synthetic example, overlay limits, timestamp meanings, preview vs persistence |
| `KDP-PIN-5.0-increment-7-accepted-result-checkpoint-proposal-report.md` | This report |

### Intentionally unchanged

Approved R1/specification sources; historical increment reports; operational-store schema; Documentation/Recovery DEFINITION dictionaries; Increment 5 allowlist; Increment 6/6.1 decision persistence semantics; original testing checkout.

---

## 5. Public contracts

### Request

`kind: accepted-result-checkpoint-proposal-request`, `schema_version: 1`.

Binds domain, task, plan ID/revision, checkpoint ID/base revision, packet fingerprint, result-manifest fingerprint, saved decision content fingerprint, step/agent, and checked output identities. Includes `intended_next_checkpoint_revision` and `expected_previous_revision` as proposal metadata only. Requires operator-asserted `result_observation` (`assertion_kind: supplied-operator-assertion`, `asserted_at`, nonblank `summary`), `proposed_receipt_observed_at`, `candidate_captured_at`, and distinct proposed evidence ids/paths. Unknown fields and non-integer revisions are rejected.

### Response

`kind: accepted-result-checkpoint-proposal`, `schema_version: 1`.

Returns proposed receipt bodies and evidence references, a candidate checkpoint (exactly one pending→confirmed transition), preview assessment with unmaterialized overlay provenance, `ready_to_apply`, stable `proposal_fingerprint` (excludes volatile `evaluated_at`), and explicit false write/authority flags.

### Timestamp meanings

| Field | Meaning |
|-------|---------|
| `result_observation.asserted_at` | Operator-asserted result observation; not authenticated execution |
| `proposed_receipt_observed_at` | Proposed local-action-outcome filing time |
| `candidate_captured_at` | New snapshot time; does not refresh original evidence timestamps |
| `evaluated_at` | Volatile preview evaluation time |

Ordering: asserted result ≤ acceptance constraints and ≤ receipt ≤ candidate capture (equal second-precision allowed).

### CLI

```sh
python3 -B -m runtime.work_cli --db "$db" propose-work-checkpoint \
  --proposal-request "$work/proposal-request.json" \
  --packet "$work/packet.json" --result "$work/result.json" \
  --evidence-root "$work" --output-root "$out" --decision-dir "$decisions"
```

Exit `0`: `ready_to_apply: true`. Exit `3`: blocked/conflict refusal. Exit `2`: invalid input. Exit `4`: store/decision-dir failure.

---

## 6. Example output (synthetic fixture)

Successful market-competition proposal (fixture labels only):

- `status: proposed`
- `ready_to_apply: true`
- `checkpoint_saved: false`, `evidence_written: false`, `decision_altered: false`, `latest_pointer_moved: false`, `store_mutated: false`
- Candidate removes `market-competition` from `pending_actions` and adds a confirmed action referencing `receipt-market-competition`
- Planned artifacts unchanged; peer `reader-demand` remains pending (or uncertain when fixture preserves unrelated uncertainty)
- `candidate_checkpoint_assessment.preview: true` and `unmaterialized_evidence: true`
- Repeated preview yields the same `proposal_fingerprint`

---

## 7. Preservation results

| Check | Result |
|-------|--------|
| Increment 6.1 identical retry without freshness | Preserved (focused regression) |
| Store / latest pointer unchanged on success and refusal | Preserved |
| Decision bytes unchanged | Preserved |
| Evidence root unchanged by proposal | Preserved |
| Ordinary `review_checkpoint` without overlay still rejects missing files | Preserved |
| Protected/unsupported work excluded | Preserved |
| 43 imported specification units | 43/43 OK (38 SHA256SUMS digests + `SHA256SUMS` + 3 `source-specifications` + top-level UNIFIED) |
| Original checkout HEAD | Unchanged at `f811444…` on `book2-avoidance-spec` |

---

## 8. Exact checks

| Check | Result | Exit |
|-------|--------|------|
| Focused proposal tests | 18 passed | 0 |
| Full runtime suite | **216** tests passed (198 baseline + 18 new) | 0 |
| Observed ResourceWarning | Temporary-directory cleanup ResourceWarning still present; not hidden | — |
| `python3 -B KDP-PIN-5.0-R1/verify.py` | 214 passages; 295,275 recovered source bytes | 0 |
| `git diff --check` (worktree) | Clean after README whitespace fix | 0 |
| New text-file trailing whitespace | Clean | — |
| Approved source byte compare | 43/43 | — |

---

## 9. Remaining limitations

- No apply/persist path; preview reserves nothing.
- Overlay is proposal-preview only; production review has no overlay fallback.
- Only the three allowlisted work steps are supported.
- Result observation time remains an operator assertion, not authenticated execution.
- Supersession/revocation of decisions remains out of scope.
- PDF of this report is optional and was not generated.

---

## 10. Departures from the prompt

None material. Shared validation seam was the smallest compatible overlay helper inside `records.py`; existing callers keep default behavior. Test-only `materialize_proposed_evidence_for_tests` exists solely to prove schema compatibility against ordinary checkpoint validation and is not exposed as a production write path.

---

## 11. Stop condition

Increment 7 is complete and verified. Changes remain unstaged/uncommitted for independent review. Do not begin Increment 8 from this handoff.
