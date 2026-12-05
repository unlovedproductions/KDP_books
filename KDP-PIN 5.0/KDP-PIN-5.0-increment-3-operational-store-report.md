# KDP-PIN 5.0 · Increment 3 Completion Report

**Durable local storage for plans, handoffs, and checkpoints**  
**Date:** 4 December 2026  
**Status:** Verified complete; left uncommitted and unstaged  
**Scope boundary:** Stop after increment 3 — do not begin increment 4

---

## 1. Working location and starting baseline

| Item | Value |
|------|--------|
| Worktree | `/home/unloved/KDP_books-kdp-pin-5.0-implementation` |
| Branch | `kdp-pin-5.0-implementation` |
| Starting HEAD | `c32d4738376cbeed14689d23469c794869248d09` |
| Staging before/after | Empty (0 staged files) |
| Pre-existing 2.1 edits preserved | `runtime/records.py`, `runtime/tests/test_planning.py` (digests unchanged from pre-increment-3) |
| README | Extended for increment 3 (already dirty from 2.1) |
| Original testing checkout | `/home/unloved/KDP_books` · HEAD `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |
| Approved specification source | `f81144407037f7e10c1c669c37b42e3fa54a0ad4` |

R1 remained approved. No branch recreation, specification reimport, registry migration, agent launch, commit, or push was performed.

**Baseline test count note:** The independently reconfirmed worktree baseline before increment 3 was **61** passing tests (25 registration + 36 planning), matching the increment-2.1 verification artifacts. The task brief’s “71” figure did not match this worktree.

---

## 2. What was implemented

Bounded local SQLite persistence for operational records, with restart-safe retrieval and fresh checkpoint review. Registration, planning, handoff acknowledgment, checkpoint review, and execution remain separate concepts.

This increment does **not** execute planned work, launch agents, restore services, publish, resume tasks, or grant authority.

### Files

| File | Purpose |
|------|---------|
| `KDP-PIN 5.0/runtime/store.py` | SQLite operational store: init, save, list, show, reconstruct, fresh checkpoint review |
| `KDP-PIN 5.0/runtime/state_cli.py` | JSON CLI for persistence and review (separate from register/planning CLIs) |
| `KDP-PIN 5.0/runtime/tests/test_store.py` | 19 focused behavioral tests |
| `KDP-PIN 5.0/runtime/stores/.gitignore` | Ignore accidental in-repo operational databases |
| `KDP-PIN 5.0/runtime/README.md` | Document store rules, CLI, exit codes, and limitations |

Pre-existing increment-2.1 chronology repair files were not rewritten.

---

## 3. Store schema, record types, and rules

| Item | Value |
|------|--------|
| Schema version | `1` |
| Store kind | `kdp-pin-operational-store` |
| Engine | Python standard-library `sqlite3` only |
| Record types | `plan`, `handoff`, `checkpoint` |
| Identity | Compound `(domain_id, record_type, record_id, revision)` |

### Access

- Explicit `--db` path required.
- `init` creates a new store, or reopens a compatible store non-destructively (`already-initialized`).
- Unrelated files and unsupported schema versions are refused; no silent migration.
- `list`, `show`, and `review-checkpoint` open read-only and never create, migrate, repair, or write.
- Paths reject traversal and symlinked parents; destinations must be regular single-link files when present.
- Parameterized SQL; no SQLite extensions; input records are never executed as SQL.
- Digests detect local corruption/mismatch inside the caller-controlled boundary; they are not signatures.

### Plans

A saved plan retains domain/plan/task identities, pack version, configuration and plan fingerprints, the exact validated manifest snapshot, the structured request, the generated plan snapshot, schema/format version, storage timestamp, payload digest, and an explicit statement that it is saved planning state, **not executed work**. Plans are created only through existing `create_plan` validation.

### Handoffs and checkpoints

Retain typed payloads, record identity/revision, parent plan binding, artifact and evidence **references** (not bodies), payload digest, storage timestamp, and provenance distinguishing supplied assertions from locally checked facts.

### Revisions and idempotency

- First save creates revision `1`.
- Identical retry at the latest revision returns `already-present` without rewriting history.
- Differing payload at that identity/revision is rejected (`conflict`).
- Explicit next revision requires `expected_previous_revision` equal to latest, checked transactionally; prior revisions remain.
- Stale expected revision cannot overwrite newer state.
- Failed transactions leave no partial records.
- Lost-response identical retry discovers the already-saved result.
- Idempotency is a **local record-write** property only; it does not prove an external action is safe to repeat.
- One logical writer assumed; locked/busy DB returns a bounded error with no background retry.

### Saving is not approving

A structurally valid blocked, uncertain, or incomplete checkpoint may be stored. Payload validity, parent binding, successful storage, fresh review outcome, and execution/publication authority remain separate. Saving a handoff does not create acknowledgment. Saving a checkpoint does not mark tasks complete, clear uncertainty, create retry candidates, refresh evidence timestamps, or grant permission.

### Domain isolation

Lookups and writes require explicit `domain_id`. The same local ID may exist independently in two domains. Cross-domain parent bindings are rejected. This is logical isolation inside one local file, not authenticated multi-user access control.

---

## 4. CLI

Documented operations:

```sh
python3 -B -m runtime.state_cli --db "$db" init
python3 -B -m runtime.state_cli --db "$db" save-plan --pack "$pack" --request "$work/request.json"
python3 -B -m runtime.state_cli --db "$db" save-handoff --domain-id kdp_pin --plan-revision 1 \
  --pack "$pack" --record "$work/handoff.json" --evidence-root "$work/evidence"
python3 -B -m runtime.state_cli --db "$db" save-checkpoint --domain-id kdp_pin --plan-revision 1 \
  --pack "$pack" --record "$work/checkpoint.json"
python3 -B -m runtime.state_cli --db "$db" list --domain-id kdp_pin
python3 -B -m runtime.state_cli --db "$db" show --domain-id kdp_pin --record-type plan --record-id plan-2
python3 -B -m runtime.state_cli --db "$db" review-checkpoint --domain-id kdp_pin \
  --checkpoint-id checkpoint-2 --plan-revision 1 --evidence-root "$work/evidence"
```

### Observed temporary-directory results

| Command | Exit | Status / notes |
|---------|------|----------------|
| `init` | 0 | `created` / `new-operational-store` |
| `init` (reopen) | 0 | `already-initialized` / non-destructive |
| `save-plan` | 0 | `created` / `saved-plan` |
| `save-handoff` | 0 | `created`; `acknowledgment_status=proposed` |
| `save-checkpoint` (blocked/uncertain) | 0 | `created` (not approved) |
| `list` / `show` | 0 | `listed` / `retrieved` |

### Exit codes (`runtime.state_cli` family)

| Code | Meaning |
|------|---------|
| 0 | `created`, `already-initialized`, `already-present`, `new-revision`, successful list/show, or eligible review |
| 2 | Invalid input (stderr JSON) |
| 3 | Conflict/stale revision (stderr), or blocked checkpoint review (stdout) |
| 4 | Missing store/record, unsupported schema, reconstruction mismatch, storage busy/failure, unexpected failure |

These codes do not redefine `runtime.register` or `runtime.planning_cli`.

---

## 5. Restart-safe retrieval and fresh review

Observed:

- Fresh review of a valid saved checkpoint → `eligible-for-later-executor-review`; `execution_authorized=false`; `publication_authorized=false`
- Same saved checkpoint after evidence tamper → `blocked` (SHA-256 mismatch); saved `captured_at` unchanged
- Same checkpoint with advanced injected clock → `blocked` (stale)
- Saved blocked/uncertain checkpoint → storage succeeded; fresh review `blocked`; no authority
- Stored 2.1 chronology contradiction → `blocked`, empty eligible candidates, chronology blocker present
- Separate-process reopen → reconstruction `compatible`; review retrieved; `review_mutated_store=false`

Review reuses existing validators (scope, confinement, freshness, authorization-assertion handling, and 2.1 chronology). It does not trust prior eligibility and does not mutate saved records.

---

## 6. Verification

### Unit tests

```text
cd '.../KDP-PIN 5.0'
python3 -B -m unittest discover -s runtime/tests -q
Ran 80 tests in 1.850s
OK
```

| Suite | Count |
|-------|-------|
| Registration (baseline) | 25 |
| Planning / chronology (baseline, includes 2.1) | 36 |
| Store (increment 3) | 19 |
| **Total** | **80** |

All **61** baseline tests still pass.

### R1 and imports

```text
Verified all file digests and 214 passages. Recovered 295,275 identical source bytes.
```

Imported R1 tree and source-specification digests matched the increment-2.1 baseline (39 + 3 files; 43 imported-check units including checksums/verifier).

### Preservation

- Whitespace checks on new/changed runtime files: clean
- Original testing checkout status and dirty-file digests preserved
- Staging remained empty
- Increment-2.1 report PDF preserved under `/tmp/kdp-pin-5.0-inc-2.1-verify/`
- `records.py` and `test_planning.py` digests unchanged from pre-increment-3

---

## 7. Explicit boundary statements

- Records were saved and reviewed; **agents did not run**
- Saving evidence **did not** authenticate an outcome or authorization
- **No** task was resumed
- **No** publication authority was granted
- **No** paid model access was introduced
- The operational database is **local persistence**, not a complete Recovery Agent or execution system
- **No** commit, push, merge, or start of increment 4

---

## 8. Remaining limitations

- One logical writer; busy database yields a bounded error without retry loops
- Digests are local integrity checks, not cryptographic signatures against a hostile rewriter
- Application rollback tests do not claim power-loss durability, backup recovery, or production crash recovery
- JSON pack registry is unchanged and not migrated into SQLite
- No executor, resumption, publication, scheduling, model calls, or network access
- Domain isolation is logical, not authenticated multi-user access control

---

## 9. Stop condition

Increment 3 is complete and verified. Work remains uncommitted and unstaged on `kdp-pin-5.0-implementation`. Do not begin increment 4 from this report alone.
