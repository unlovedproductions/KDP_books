# KDP-PIN 5.0 · Local runtime

Increment 1 validates and records local manifests. It does not activate agents, execute workflows, check credentials or connectors, or authorize publication, spending or external actions. It uses only Python 3.11+ and its standard library.

Increment 2 builds local plans and validates proposed transfers and checkpoint evidence. Registration, selection, acknowledgment, and execution are separate. The planning CLI validates supplied manifests without reading, populating, or repairing the registry.

Increment 3 adds a bounded local SQLite operational store for plans, handoffs, and checkpoints. Persistence, fresh checkpoint review, and execution remain separate. The store is not a Recovery Agent, semantic-memory replacement, execution queue, or authenticated multi-user control plane.

## Run from the implementation worktree

```sh
cd '/home/unloved/KDP_books-kdp-pin-5.0-implementation/KDP-PIN 5.0'
registry_dir="$(mktemp -d)"
python3 -B -m runtime.register validate 'runtime/packs/kdp_pin/manifest.json'
python3 -B -m runtime.register register 'runtime/packs/kdp_pin/manifest.json' --registry-dir "$registry_dir"
python3 -B -m runtime.register register 'runtime/packs/kdp_pin/manifest.json' --registry-dir "$registry_dir"
python3 -B -m unittest discover -s runtime/tests -v
python3 -B 'KDP-PIN-5.0-R1/verify.py'
```

`-B` keeps bytecode files out of the worktree. `validate` does not consult the registry. Without `--registry-dir`, registration uses `runtime/registry/`; generated files there are ignored by Git. A custom directory must already exist and must not contain `..` or symlinked components.

## Manifest schema

This JSON schema implements R1 interface `I02` and passage `P1047`; it does not change the R1 source. Object keys not described below are rejected.

- `schema_version`: integer `1`. `domain_id`: lowercase ASCII slug, at most 48 characters, starting with a letter, with alphanumeric segments separated by `-` or `_`. `version`: three numeric components (`major.minor.patch`, no leading zeros or suffixes, up to nine digits per component). `name` and `description`: nonblank strings.
- `agent_profiles`: nonempty array of `{id, name, role}`. `id` is namespaced, `name` is nonblank, and `role` is a lowercase slug. Each pack must have exactly one profile of role `documentation` and one of role `recovery`.
- `squad_definitions`: nonempty array of `{id, name, members}` with a nonblank name and a nonempty, duplicate-free array of resolvable local agent IDs.
- `memory_namespace`: string equal to `domain_id`. This declares isolation; storage is not implemented.
- `workflows`, `tool_requirements`, `evidence_requirements`, `scoring_rules`, `quality_gates`, `approval_rules`, `output_contracts`, `commands`, and `success_metrics`: each is a nonempty array of declarations. Each declaration requires a namespaced `id` and a nonblank `summary`. Optional `source_refs` is a nonempty, duplicate-free array of `source:locator` labels. Optional `agent_ids` is a nonempty, duplicate-free array of resolvable local agent IDs. Source labels are citations, never loaded as paths or URLs. `R1:P####` refers to a canonical passage, `R1:A##` to an approved reconciliation, and `R1:chapter-##` to a numbered chapter in the [R1 master](../KDP-PIN-5.0-R1/KDP-PIN-5.0-RECONSTRUCTED-MASTER-SYSTEM-SPECIFICATION.md).
- `service_bindings`: an object with `documentation` and `recovery` only. Both are `{agent_id, domain_id, implementation}` objects. They must name distinct agents of the matching roles in the pack and repeat its `domain_id`. The only implementation IDs are `local.documentation` and `local.recovery` for their respective roles. They resolve to bundled, declarative contracts, never to manifest-supplied imports.

IDs are case-sensitive and unique across agents, squads and declarations within a pack. Their form is `<domain_id>.<local-id>`; the local part is at most 64 ASCII characters with alphanumeric segments separated by `-` or `_`. Only the KDP policy can use the reserved legacy namespaces `KDP` and `kdp`. That policy checks numbered names and squad membership against the approved TSV registers, preserves KDP.00 as commander and KDP.12 as independent compliance, and requires the A04 listing-recheck declaration. `kdp.documentation-agent` and `kdp.recovery-agent` are implementation IDs chosen for this increment, not pre-existing R1 catalog IDs. The second-domain manifest in `tests/fixtures/` is synthetic, not a production pack.

The Documentation contract specifies ownership, indexing, evidence, change impact, handoffs and scope. The Recovery contract specifies checkpoints, last-known-good evidence, safe resumption and blockers, including how to reconcile uncertain prior actions. Neither contract grants permission or performs those actions.

## Registry behavior

- A first valid registration writes `<domain_id>.json` and reports `persistence: created`. The record includes the validated manifest and the two resolved service contracts.
- An identical retry reports `persistence: unchanged` without rewriting the record. JSON object-key order and input whitespace do not matter; array order does. The identity is the domain, not the domain/version pair. A different record, including a version change, is never replaced. It reports conflict (exit `3`) for a regular single-link record, or a persistence error if the destination is linked and cannot be verified against the request.
- Registration writes and flushes a temporary file inside the registry, then creates the final name with a same-directory hard link that cannot replace an existing name. Before that link succeeds, write failures create no final record. If temporary cleanup also fails, the original error is reported first, with the cleanup error attached.
- After successful creation, an unlink error leaves `registration_status: registered`, `persistence: created`, and `cleanup_status: pending`. The `cleanup_warning` identifies the temporary path and the error. Resolve the cause and retry the identical manifest. On a safe retry, only the temporary link is removed (`persistence: unchanged`, `cleanup_status: reconciled`); a normal registration or subsequent identical retry reports `cleanup_status: complete`.
- Newly created records include an internal `_registration` receipt with the exact temporary basename, device, and inode. A retry removes that name only when the record contents match, the receipt identifies the final file, and both names are regular hard links to the same file with exactly two links. A matching record with unverifiable links reports `cleanup_status: blocked` and a reason; inspect the links before retrying. Ordinary increment-1 records without a receipt still work unchanged, but their old residual links cannot be automatically removed. Symlinked and other nonregular destinations are rejected.
- Validation and registration results are JSON on stdout. Exit `0` means validation passed or registration has no pending cleanup. Exit `5` means a record was created or verified, but cleanup is `pending` or `blocked`; the warning is in the stdout JSON and stderr is empty. Validation errors (exit `2`), conflicts (exit `3`), and persistence errors (exit `4`) are JSON on stderr with no stdout result.

Use a local filesystem with hard-link support and a caller-controlled registry directory. Concurrent writers, hostile directory mutation, and crash recovery are outside this increment.

`validation_status`, `registration_status`, `execution_capability` and `operational_readiness` are separate fields. A registered pack still reports execution capabilities as `unimplemented`, agent execution as `not_started`, operational readiness as `not_validated`, and authorization for publication and external actions as false. The manifest's operational declarations are preserved requirements, not implemented functionality.

## Plan and validate local records

Run from the application directory as above. Put JSON inputs and evidence in a dedicated temporary directory for demonstrations. Use an explicit manifest; repeat `--pack` if the request refers to multiple known domains.

```sh
pack=runtime/packs/kdp_pin/manifest.json
python3 -B -m runtime.planning_cli plan --pack "$pack" --request "$work/request.json"
python3 -B -m runtime.planning_cli validate-handoff --pack "$pack" --request "$work/request.json" \
  --record "$work/handoff.json" --evidence-root "$work/evidence"
python3 -B -m runtime.planning_cli review-checkpoint --pack "$pack" --request "$work/request.json" \
  --record "$work/checkpoint.json" --evidence-root "$work/evidence"
```

Exit `0`: `planned`, `proposed`, `acknowledged-assertion`, or `eligible-for-later-executor-review`, with JSON on stdout. Exit `3`: a well-formed request or checkpoint could not proceed; stdout contains a `blocked` result and reasons. Exit `2`: invalid input or handoff, with diagnostics on stderr (JSON after CLI argument parsing). Exit `4`: unexpected failure, with JSON on stderr. These codes do not change `runtime.register` or its cleanup code `5`. Nothing is persisted by the planning CLI unless the caller saves the output.

### Request

For example, `{"task_id":"market-01","objective":"Compare competition and reader demand","capability":"market-discovery","domain_id":"kdp_pin","artifacts":[],"evidence":[]}` describes work without checking evidence. To validate a record later, pin the nonempty artifact set in the original request. An artifact reference is `{id,path,sha256,revision}`; an evidence reference is `{id,path,sha256}`. IDs are lowercase slugs. SHA-256 values are lowercase hexadecimal; paths are relative to the evidence root. Planning only parses these references.

- Provide `domain_id`, or one domain in `active_domains`. An explicit domain can choose among known active domains, but cannot contradict them; unknown domains are blocked. No domain is the default.
- Optional `plan_id` defaults to `task_id`. Optional `dependencies` maps step IDs to arrays of additional prerequisite step IDs in the same plan. `specialist_capacity` is an integer from `1` (default) to `3`. Documentation, Recovery and Compliance count toward this capacity; commander coordination and human gates do not. `initial_candidates` excludes human or protected-action steps. `conditional_waves` are hypothetical groupings based on prerequisites and capacity, not proof of safe parallel execution.
- KDP `market-discovery` selects KDP.00 for coordination, KDP.02 for competition and KDP.04 for reader demand. It does not open a commercial or production gate.
- KDP `listing-change-review` requires `parameters` with `artifact_id`, `previous_fields`, `proposed_fields`, and `prior_reviews`. The field maps enumerate in-scope fields and values; omission from the proposed map means removal. Prior reviews contain `field`, `value`, `artifact_id`, `revision`, `artifact_sha256`, and a declared `evidence_id`. Only an exact proposed artifact and value match makes an unchanged field a carry-forward candidate, subject to Agent 12 verifying applicability. Changed or removed fields go back for recheck, and new fields receive first review. Agent 13 prepares; Agent 12 independently reviews; the human publisher decides afterward. Planning requires no release approval and does not clear other applicable QA checks.
- `documentation-impact` and `resumption-review` are shared tasks. Add Documentation to another supported task with `documentation: "impact"` or `"handoff"`; add Recovery with `recovery: "interruption"`, `"checkpoint"`, `"uncertain-action"`, or `"resumption-review"`. These use the manifest's separate service bindings. Planning identifies documentation and reconciliation work without performing it.
- `brief-review` is a synthetic example for `research_sample`; use `runtime/tests/fixtures/research_sample.json` and `domain_id: "research_sample"`. It selects the local Research Coordinator, with optional declared service steps. Capabilities are exact identifiers, never inferred from objective text.

### Handoff

Supply `handoff_id`, `scope` (copy it unchanged from the plan output), `sender`, `recipient`, `transfer_scope`, `requested_action`, `artifacts`, `evidence`, and `blockers`. Both agents must be distinct members of the selected pack. Retain the exact planned artifact set and all pinned evidence; additional evidence is allowed. At least one artifact and one evidence reference are required. No cross-domain transfer is supported.

Omit `acknowledgment` or set it to `null` for `proposed`. Optionally supply `{recipient,acknowledged_at,provenance}`, with provenance `caller-supplied` or `fixture`. This returns `acknowledged-assertion`: it verifies the record's binding, not delivery, authenticated acceptance, completion, or execution.

### Checkpoint and resumption review

Supply `checkpoint_id`, `schema_version: 1`, `scope`, `captured_at`, `artifacts`, `evidence`, `confirmed_actions`, `pending_actions`, `uncertain_actions`, `authorizations`, and `blockers`. Use the original request and pack to reconstruct the expected plan. The scope pins domain, plan, task, pack version, configuration hash and plan hash; the artifact and evidence bindings are the same as for handoffs. Classify each plan step exactly once:

- Pending: a step ID in `pending_actions`.
- Confirmed: `{step_id,outcome_evidence_id}`. A bound `local-action-outcome` receipt recorded by capture is necessary; an arbitrary hash, unsupported assertion or reference to an input artifact is not sufficient.
- Uncertain: `{step_id}` or `{step_id,reconciliation_evidence_id}`. Without a bound `local-reconciliation` receipt recorded at or after capture, review is blocked. A matching local result can substantiate a local record for prerequisites; it never creates a retry. Prior protected external actions cannot be reconciled by local files here.

In the referenced JSON evidence files, every receipt and supporting result has `kind`, `scope`, `artifacts` and `observed_at`. Repeat the exact checkpoint binding. These files are referenced by SHA-256 through the checkpoint's `evidence` array.

- A `local-action-outcome` or `local-reconciliation` receipt adds `step_id`, `outcome: "local-result-recorded"`, and `supporting_evidence_id`. A distinct `local-step-result` file adds `step_id` and a nonblank `summary`. The result observation cannot postdate its receipt. The KDP listing gates additionally require `disposition: "passed"` for independent review and `disposition: "approved"` for the human decision; a failed review or denied decision does not clear a prerequisite. These attest to a documented local result, not an independently proven effect.
- When Recovery is planned or an action is uncertain, supply `last_known_good` as the evidence ID of a `last-known-good` receipt at or before capture. The receipt adds `artifact_id` and `supporting_evidence_id`; a distinct `local-artifact-verification` file adds `artifact_id` and a nonblank `summary`. This increment checks applicability only to an exact pinned artifact, not to an arbitrary older revision.
- `authorizations` supplies `{step_id,requirement_id,status}` with optional `evidence_id`. The plan defines the requirement independently. Omission is `absent`; `expired` and `revoked` block. An `asserted-current` entry requires an `authorization-assertion` receipt with the same `step_id`, `requirement_id`, `status`, plus `asserted_by`, `issued_at` and `expires_at`. Missing evidence, contradictory scope, or expiration blocks a protected step whose prerequisites are resolved. The assertion must not predate a required human decision supporting result (`issued_at` is compared to that result's `observed_at`, not to a later decision receipt). While prerequisites are unresolved, the authorization check is explicitly deferred. A human gate itself is never an executor candidate. A matching, in-date declaration is still a supplied assertion; real identity, authority and revocation are not independently checked.

#### Local chronology contract

`observed_at` remains the schema field for every evidence observation. It is not silently relabeled as authenticated real-world execution time. Keep these times distinct:

- Supporting local-step-result `observed_at`: the time represented by the documented local result. Prerequisite order and authorization-vs-decision checks use this value.
- Receipt or reconciliation `observed_at`: when that result was filed or reconciled. A later receipt may document an earlier result; it cannot stand in for the result time during prerequisite assessment.
- Checkpoint `captured_at`, authorization `issued_at` / assertion receipt time / `expires_at`, and the injected review clock remain separate freshness and state bounds.

Rules enforced by checkpoint review:

1. Retain each validated supporting-result timestamp for prerequisite assessment. Do not discard it and substitute the enclosing receipt time.
2. A step's supporting result must not establish completion before the supporting result required from a prerequisite. The same rule applies to independent review and human decision records. Missing, unusable, or contradictory prerequisite evidence blocks downstream eligibility. Timestamps are never rewritten to force a pass.
3. Delayed recording is allowed: receipt order need not equal result order when the result does not postdate its receipt and result ordering is consistent. Delayed reconciliation can clear an uncertain local action for prerequisites without creating a retry candidate; it still cannot hide an inconsistent supporting-result chronology.
4. Existing 24-hour freshness, scope, revision, digest, and checkpoint-state checks remain. At the schema's second precision, equal supporting-result timestamps satisfy prerequisite order (neither predates the other).
5. A current authorization assertion cannot rescue a chronology rejection of the required review or decision evidence. Authorization checks still use expiry, revoked/absent state, requirement binding, and scope rules; they do not authenticate a publisher or check live revocation.

Use UTC timestamps (`YYYY-MM-DDTHH:MM:SSZ`). The checkpoint and evidence observations must be no more than 24 hours old and cannot be in the future; authorization has a separate expiry. A checkpoint that passes only identifies candidates for later executor review. Digest matches confirm local bytes, not whether an external action occurred or whether a human actually authorized release. `execution_authorized` and `publication_authorized` are always `false`.

Use a caller-authorized, dedicated evidence directory with no credentials or unrelated files. On Linux, evidence is opened read-only via no-follow directory descriptors. Absolute references, traversal, protected path names, symlinks, hard-linked files and nonregular files are rejected. The CLI bounds input and receipt JSON to 256 KiB and other evidence files to 32 MiB each. Keep evidence stable during review; this is not a transactional snapshot or live evidence resolver. No messages, model calls, launches, resumption, or external actions occur.

## Persist and retrieve local operational records

The state CLI uses Python's standard-library `sqlite3` only. Prefer a temporary directory for demonstrations. Do not keep a live operational database in the repository; `runtime/stores/` is ignored if used accidentally. Registration JSON remains separate and is not migrated into SQLite.

```sh
work="$(mktemp -d)"
db="$work/operational.sqlite"
pack=runtime/packs/kdp_pin/manifest.json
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

### Store access

- `--db` is required. Paths must be absolute or resolved locally, without traversal or symlinked parents. An existing destination must be a regular single-link file.
- `init` creates schema version `1` and records `store_kind: kdp-pin-operational-store`. Reopening a compatible store reports `already-initialized` without modification. Unrelated files and unsupported schema versions are rejected; there is no silent migration.
- `list`, `show`, and `review-checkpoint` open the store read-only. A missing database is not created. Reads do not initialize, migrate, repair, or write.
- SQL is parameterized. Caller JSON is bounded like the planning contracts. SQLite extensions are not loaded, and input records are never executed as SQL.
- Digests detect local corruption and unexpected mismatch inside this caller-controlled boundary. They are not signatures against a process that can rewrite both payload and digest. Hostile replacement of the database file is outside scope.

### Record types and isolation

Supported types: `plan`, `handoff`, `checkpoint`. Identities are compound `(domain_id, record_type, record_id, revision)`. The same local ID may exist independently in two domains. A handoff or checkpoint from one domain cannot attach to another domain's plan. Lookups and writes require an explicit `domain_id`; there is no active-domain fallback. This is logical isolation inside one local file, not authenticated multi-user access control.

A saved plan retains domain/plan/task identities, pack version, configuration and plan fingerprints, the exact validated manifest snapshot, the structured request, the generated plan snapshot, schema/format version, storage timestamp, payload digest, and an explicit statement that it is saved planning state, not executed work. Plans are created only through `create_plan`; arbitrary output-shaped objects are not accepted as verified plans.

Handoffs and checkpoints retain typed payloads, record identity and revision, parent plan binding, artifact/evidence references (not bodies), payload digest, storage timestamp, and provenance that distinguishes supplied assertions from locally checked facts.

### Revisions and idempotency

- First save creates revision `1`. An explicit `expected_previous_revision` of `0` is supported for that first write and for an identical retry of it.
- An identical retry of the current latest content returns `already-present` without rewriting history.
- A differing payload at that identity/revision is rejected (`conflict`).
- For an explicit expected previous revision `N`, the intended next revision is `N+1`. If `N+1` already exists with the same canonical payload and bindings, the save returns `already-present` for that revision and does not write. If `N+1` exists with different content or bindings, the result is a conflict. If `N+1` does not exist, it is created only when the current latest revision equals `N`.
- Exact historical retries may return a matching older revision after later revisions exist; they must not move the latest pointer backward.
- A genuinely stale expected revision cannot create a revision or overwrite history.
- Boolean, negative, and other unsupported revision values are rejected by the Python API.
- A failed transaction leaves no partial records and does not advance `latest`.
- If the client loses the response after a committed revision update, repeating the identical request—including the same `expected_previous_revision`—discovers the already-saved result.
- Idempotency is a local record-write property. It does not prove an external action is safe to repeat.
- One logical writer is assumed. A locked/busy database returns a bounded `storage-busy` error; there is no background retry loop or multi-writer coordination.
- Application rollback tests do not claim power-loss durability, backup recovery, or production crash recovery.

### Handoff validation

Every handoff save runs structural validation against the selected saved parent plan: domain/task/plan identity, pack version, configuration and plan fingerprints, sender/recipient pack membership, distinct identities, required artifact and evidence references, and acknowledgment structure. Omitting `--evidence-root` does not skip those checks. Without an evidence folder, a structurally valid handoff may still be saved, and provenance states that evidence-file contents were not verified and checked file digests are not claimed. With an evidence folder, confined digest checks remain. Storage never manufactures acknowledgment, delivery, acceptance, or completion.

### Saving is not approving

A structurally valid blocked, uncertain, or incomplete checkpoint may be stored so recovery review has state to examine. Payload/schema validity, parent binding, successful storage, fresh review outcome, and execution/publication authority are separate. Saving a handoff does not create acknowledgment. Saving an acknowledged assertion does not authenticate it. Saving a checkpoint does not mark tasks complete, clear uncertainty, create a retry candidate, refresh evidence timestamps, convert a stale review into a current one, or grant permission. Persistence never synthesizes RUNNING, COMPLETED, RECOVERED, or publication-ready states.

### Restart-safe retrieval and fresh review

`show` verifies the payload digest, validates the supported payload kind/schema, parses the typed contract, compares row metadata with payload identities and bindings, and validates applicable saved parent-plan references. For plans it reconstructs from the saved request and manifest with the current planner, comparing scope, fingerprints, and the generated plan snapshot. Metadata-only corruption (for example a changed `task_id` column with an intact payload digest) is an explicit structured error. A mismatch never returns `retrieved`/`compatible`, silently repairs the database, substitutes another parent revision, or refreshes timestamps. These are local consistency checks, not cryptographic authenticity against a coherent rewriter.

Stored operational revisions (`records.revision`, `records.plan_revision`, `latest.revision`, and saved `parent_plan.plan_revision`) are validated as exact positive integers in the form returned by SQLite or JSON decoding, before conversion, comparison, parent selection, latest lookup, revision advancement, or return as valid metadata. Fractional numbers, integral-looking floats such as JSON `1.0`, strings, bools, null, zero, and negatives are rejected as storage-consistency failures. SQLite INTEGER affinity and `CHECK (revision >= 1)` do not by themselves make every stored value an integer. Caller-supplied API revisions keep the existing strict input checks; `expected_previous_revision` still allows `0` for a first save. Plans require the stored record revision and self-referenced plan revision to agree after both pass validation. Handoffs and checkpoints require row metadata, saved parent binding, and the referenced parent plan to agree exactly. Rejected corrupted-state reads and retries do not repair the database, refresh timestamps, insert revisions, or move latest pointers.

`list` remains a metadata-only inventory of latest revisions. Its provenance states that listed records did not undergo full payload or reconstruction validation. Invalid stored revision metadata is still an explicit storage-consistency error rather than a silently truncated integer.

`review-checkpoint` requires an explicit authorized evidence root, uses the current review clock, reuses the existing checkpoint reviewer (including 2.1 chronology rules), and rechecks referenced evidence files. It does not trust a previously saved eligibility result, does not mutate the saved checkpoint, and keeps `execution_authorized` and `publication_authorized` false. Ordinary retrieval does not require live evidence files; fresh checkpoint review still checks current evidence and time.

### State CLI exit codes

Exit `0`: `created`, `already-initialized`, `already-present`, `new-revision`, successful `list`/`show`, or `eligible-for-later-executor-review`. Exit `2`: invalid input (stderr JSON). Exit `3`: conflict/stale revision, or a well-formed but `blocked` checkpoint review (stdout for blocked review; stderr for conflict). Exit `4`: missing store/record, unsupported schema, reconstruction mismatch, storage busy/failure, or unexpected failure (stderr JSON). These codes belong to `runtime.state_cli` and do not redefine `runtime.register` or `runtime.planning_cli`. No state-cli command launches agents, calls models, contacts external services, schedules work, publishes, or resumes tasks.

## Documentation and Recovery assessments

Increment 4 adds two distinct, domain-bound local assessments. Shared service code is allowed; combining Documentation and Recovery identities is not. Both operations open the operational store read-only, reconstruct an exact saved plan revision, verify that the plan selects the manifest’s matching service binding, inspect current files and time, and keep `execution_authorized` and `publication_authorized` false. They do not execute tasks, resume work, call models, write the database, edit source documents, or mark completion.

```sh
work="$(mktemp -d)"
db="$work/operational.sqlite"
pack=runtime/packs/kdp_pin/manifest.json
python3 -B -m runtime.state_cli --db "$db" init
python3 -B -m runtime.state_cli --db "$db" save-plan --pack "$pack" --request "$work/request.json"

# Documentation assessment (explicit document inventory JSON)
python3 -B -m runtime.service_cli --db "$db" documentation-assessment \
  --request "$work/documentation-request.json" --evidence-root "$work"

# Recovery assessment (exact saved checkpoint + parent plan revision)
python3 -B -m runtime.state_cli --db "$db" save-checkpoint --domain-id kdp_pin --plan-revision 1 \
  --pack "$pack" --record "$work/checkpoint.json"
python3 -B -m runtime.service_cli --db "$db" recovery-assessment \
  --domain-id kdp_pin --plan-id plan-2 --plan-revision 1 \
  --checkpoint-id checkpoint-2 --checkpoint-revision 1 --evidence-root "$work"
```

Redirect stdout to a chosen file if a durable operator copy is needed. This increment does not write assessment rows into the store. `assessment_id` is an ephemeral observation digest for that invocation, not a durable deduplication key. Repeated invocations re-inspect current files and time.

### Documentation request schema (`schema_version: 1`)

Require `domain_id`, `plan_id`, `plan_revision`, and a nonempty `documents` array. Each document requires:

- `id`, `path` (relative to `--evidence-root`), `declared_revision`, `expected_sha256`
- `owner`, `authoritative_source` (named values, or the explicit string `unknown`)
- `review_status`: `draft`, `pending-review`, `reviewed`, or `unknown`
- Optional `relationships` (`target_id`, `kind`, optional `reason`), `changed_document_ids`, `impact_statements` (`document_id`, `statement`, optional `rationale_kind`), and supporting `evidence` refs

Ownership, authority, review status, and impact are caller-supplied assertions. Local checks verify only explicitly listed paths for accessibility and SHA-256. Digest match proves matching bytes, not approval or outside-world authority. Missing change-impact coverage is reported as `unknown`; an empty relationship list is never inferred as global no-impact. A caller may supply an explicit `no-impact-rationale` assertion. If the Documentation step depends on unfinished plan predecessors, the assessment is labeled `provisional`.

### Recovery assessment

Require `--domain-id`, `--plan-id`, `--plan-revision`, `--checkpoint-id`, mandatory `--checkpoint-revision`, and `--evidence-root`. `--checkpoint-revision` must be an exact positive integer; omission, `None`, floats, booleans, and non-integer strings are rejected with structured `invalid-input` (exit `2`). The assessment never substitutes the latest checkpoint. Retrieval, parent-plan binding, fresh review, and reported metadata all use that exact revision. The general operational-store `show` command may still retrieve the latest record when its own `--revision` is omitted.

The assessment reuses the existing fresh checkpoint reviewer (evidence checks, 24-hour freshness, supporting-result chronology, confirmed/pending/uncertain distinctions, last-known-good applicability, prerequisites, authorization-assertion boundaries, and false authority flags). Checkpoint-supplied uncertain actions remain listed under `checkpoint_supplied_state`. Actions the fresh reviewer accepts as usable prerequisite outcomes after chronology checks appear in `locally_reconciled_actions`; only actions that remain unresolved under that review appear in `unresolved_uncertainty`. Reconciliation-evidence recommendations are issued only for still-unresolved actions. Candidate steps are recommendations for later executor review, not permission or executable commands. Local reconciliation acceptance is not authenticated external completion or execution authority.

### Service CLI exit codes

Exit `0`: assessment has no blocking gaps within its declared scope (`complete-within-declared-scope` or `explained-eligible-for-later-executor-review`). Exit `3`: well-formed assessment that identifies blockers or unresolved required information (stdout JSON). Exit `2`: invalid caller input (stderr JSON). Exit `4`: missing/corrupt/incompatible operational state or storage failure (stderr JSON). An exit `0` assessment is not task execution, publication approval, authenticated acknowledgment, or completed recovery.

## Operator-controlled Cursor work packets (increment 5)

Increment 5 adds a bounded bridge for one explicitly selected eligible step: prepare a work packet, render a copyable Cursor prompt, and validate a supplied result manifest against current local files. It does **not** launch Cursor, call a model API, manage Cursor credentials, purchase access, execute a workflow, update checkpoints, or mark a task complete. Packet preparation is not execution authorization. The operator chooses whether and when to paste a rendered prompt into an available Cursor agent under the existing subscription.

Supported for this increment (explicit allowlist only):

- KDP `market-discovery` steps `market-competition` and `reader-demand` → one UTF-8 Markdown local written assessment each
- Synthetic `research_sample` `brief-review` step `review-brief` → one UTF-8 Markdown local written assessment

Rejected even if somehow marked eligible elsewhere: human gates, protected/release actions, listing modification, documentation/recovery assessments as model tasks, credential access, destructive restoration, arbitrary shell/software implementation, browsing, paid APIs, and publication.

```sh
work="$(mktemp -d)"
db="$work/operational.sqlite"
out="$work/cursor-outputs"   # operator-selected; keep distinct from evidence
pack=runtime/packs/kdp_pin/manifest.json
# … save a market-discovery plan and eligible checkpoint into $db …
python3 -B -m runtime.work_cli --db "$db" prepare-work-packet \
  --domain-id kdp_pin --plan-id plan-2 --plan-revision 1 \
  --checkpoint-id checkpoint-2 --checkpoint-revision 1 \
  --step-id market-competition --evidence-root "$work" > "$work/packet.json"
python3 -B -m runtime.work_cli --db "$db" render-cursor-prompt \
  --packet "$work/packet.json" --output-root "$out" --format text
# Operator inspects the prompt, optionally pastes it into Cursor, places outputs under $out,
# then supplies a result manifest (synthetic fixtures are labeled as fixtures in tests).
python3 -B -m runtime.work_cli --db "$db" validate-work-result \
  --packet "$work/packet.json" --result "$work/result.json" \
  --evidence-root "$work" --output-root "$out"
```

`--plan-revision` and `--checkpoint-revision` are mandatory positive integers; omission does not select latest. The store is opened read-only. Rendering creates no files and does not launch Cursor. Redirect stdout yourself if you want a durable copy.

### Packet and result contracts

- Work packet `kind: cursor-work-packet`, `schema_version: 1`. Identity `packet_id` equals `content_fingerprint`, an integrity digest of the meaningful body (bindings, revisions, digests, instructions, expected outputs, limits, false authority flags). It is not a signature, approval, or authentication mechanism. Source document bodies and credentials are never embedded.
- Result manifest `kind: cursor-work-result`, `schema_version: 1`. Producer provenance is labeled `supplied-assertion`. `result_status` is `produced` or `blocked`. A structurally validated result means bindings and referenced bytes passed local checks only — not authenticated agent execution, true conclusions, task completion, prerequisite satisfaction, or publication authority.

### Work CLI exit codes

Exit `0`: packet prepared, prompt rendered, or result structurally validated within stated scope. Exit `3`: well-formed request/result blocked by evidence, eligibility, missing/mismatched outputs, or a supplied blocked result (stdout JSON). Exit `2`: invalid caller input (stderr JSON). Exit `4`: missing/corrupt/incompatible operational state or storage failure (stderr JSON). Authority flags remain false.

## Operator work-result decisions (increment 6 / 6.1)

Increment 6 records an explicit local operator assessment of a specific increment-5 work result: `accept`, `reject`, or `request-changes`. It does **not** authenticate the reviewer, execute another step, update a checkpoint, satisfy a workflow prerequisite, create action-outcome or reconciliation receipts, grant publication authority, or launch agents/models.

Acceptance means only that a named local operator asserts the exact result is satisfactory for the stated work-product scope. It is separate from structural validation. Structural validation still means bindings and referenced bytes passed local checks only. A matching hash proves matching bytes, not truthful conclusions.

```sh
decisions="$(mktemp -d)"   # operator-selected; keep distinct from evidence and outputs
python3 -B -m runtime.work_cli --db "$db" record-work-decision \
  --decision-request "$work/decision-request.json" \
  --packet "$work/packet.json" --result "$work/result.json" \
  --evidence-root "$work" --output-root "$out" --decision-dir "$decisions"
python3 -B -m runtime.work_cli --db "$db" show-work-decision \
  --decision-dir "$decisions" --decision-id decision-accept-1
python3 -B -m runtime.work_cli --db "$db" review-work-decision \
  --decision-dir "$decisions" --decision-id decision-accept-1 \
  --packet "$work/packet.json" --result "$work/result.json" \
  --evidence-root "$work" --output-root "$out"
```

The operational store is opened read-only. Packet bindings supply exact plan/checkpoint revisions; omission never selects latest. Decision files are operator-managed JSON under `--decision-dir` only. The store schema is unchanged.

### Decision request and record

- Request `kind: operator-work-decision-request`, `schema_version: 1`. Requires exact packet/result fingerprints, plan/checkpoint identities and positive-integer revisions, step/agent identities, an explicit decision, a reviewer label marked `supplied-operator-assertion`, reviewer-asserted `reviewed_at`, nonblank rationale, exact acknowledgment of the result’s missing-evidence/limitations/unresolved-questions (with a disclosures fingerprint), and false authority flags. Missing decision does not default to accept. `request-changes` requires a nonempty `requested_changes` list.
- `reviewed_at` is a caller assertion. For a **new** decision identity it must not be in the future relative to the injected/local clock and must fall within the local 24-hour policy window. The runtime also records `recorded_at` when it validated and saved the decision. Neither timestamp is authenticated real-world execution time.
- Acceptance for a **new** identity re-runs fresh `validate_work_result` against current input/output files and requires a produced, structurally validated result. Prior structurally-validated reports cannot bypass that check. Reject and request-changes may preserve a correctly bound blocked assessment without describing the result as accepted.
- Record `kind: operator-work-decision-record`, `schema_version: 1`. Immutable local JSON with the validated request, bindings, checked outputs, fresh validation provenance, limitations/unresolved issues, `recorded_at`, content fingerprint, and explicit false advancement/authority statements. First valid write creates one record. Same identity with different content conflicts without overwrite. Failed validation creates no record.

### Historical identical retry versus new acceptance versus fresh review

These paths stay separate:

- **New acceptance** (`decision_origin: created`, `newly_granted_acceptance: true` only for accept): structural request validation, in-window `reviewed_at`, fresh evidence validation, then immutable write.
- **Identical historical retry** (`status: unchanged`, `persistence: unchanged`, `decision_origin: historical-existing`, `newly_granted_acceptance: false`, `current_applicability_claimed: false`): validates request structure and bindings, compares meaningful request content to the stored record, and returns that historical record without rewriting bytes, `recorded_at`, or other historical fields. It does **not** require current evidence to remain valid and does **not** reject solely because `reviewed_at` is now older than the 24-hour window. It does **not** claim the historical acceptance is currently applicable.
- **Fresh applicability review** (`review-work-decision`): re-validates current evidence against the unchanged historical record and reports `applicable`, `stale`, `invalid`, or `non-acceptance-preserved`. A stale/blocked assessment must not conceal that a prior identical save already succeeded; use `record-work-decision` retry for save idempotency and `review-work-decision` for present applicability.

### Decision persistence and cleanup (6.1)

- Writes flush a temporary file inside the decision directory, then create the final name with a same-directory hard link that cannot replace an existing name. Failures before that link create no final record. If temporary cleanup also fails after a write error, the original error is reported first with the cleanup error attached.
- After successful creation, an unlink error leaves `status: recorded`, `persistence: created`, and `cleanup_status: pending` (machine-readable on stdout). Newly created files may include an internal `_decision_persistence` receipt with the exact temporary basename, device, and inode. That receipt is not part of the logical content fingerprint. Ordinary increment-6 records without a receipt remain readable and idempotent; their unverifiable residual links cannot be removed automatically (`cleanup_status: blocked`).
- An identical retry removes only the recorded temporary name when the logical contents match, the receipt identifies the final file, and both names are regular hard links to the same file with exactly two links (`cleanup_status: reconciled`). Arbitrary extra links, misleading temporary names, replaced temporary files, and symlinks are left untouched. Filename prefixes alone never authorize deletion. This is not a defense against hostile concurrent directory mutation.

### Decision path confinement (6.1)

`--decision-dir` and decision-file targets are validated from the caller-supplied path before symlink resolution. Symlinked decision directories, symlinked parent components, traversal components, missing directories, and overlap/nesting with evidence or output roots are rejected. Symlinked decision-file targets are rejected for record, show, review, retry, and cleanup reconciliation. EvidenceRoot protections are unchanged. Concurrent hostile directory mutation remains out of scope.

### Decision CLI exit codes

Exit `0`: new decision recorded with `cleanup_status: complete`; identical historical decision returned with complete/reconciled cleanup; historical show; fresh review reports `applicable` or `non-acceptance-preserved`. Exit `5`: a decision was created or an identical historical decision was verified, but `cleanup_status` is `pending` or `blocked` (stdout JSON; stderr empty). Exit `3`: new acceptance blocked by fresh validation (stdout); decision-identity conflict (stderr); fresh review reports `stale` or `invalid` (stdout). Exit `2`: invalid request/bindings (stderr). Exit `4`: decision-directory or storage failure (stderr). Exit `5` means the immutable decision exists; it is not a claim that no decision was saved. Success never means publication approval or workflow completion. Supersession/revocation arbitration is out of scope; retrieval returns the exact requested decision ID only.

## Accepted-result checkpoint proposals (increment 7)

Increment 7 builds a **read-only proposal** for recording one accepted local work result in a subsequent checkpoint revision. It does **not** write evidence files, save a checkpoint, move a latest pointer, alter a decision, execute work, or apply the proposal. Persisting/applying a proposal is a later increment. A successful preview reserves nothing; a future apply must revalidate freshness and expected revision.

```sh
python3 -B -m runtime.work_cli --db "$db" propose-work-checkpoint \
  --proposal-request "$work/proposal-request.json" \
  --packet "$work/packet.json" --result "$work/result.json" \
  --evidence-root "$work" --output-root "$out" --decision-dir "$decisions"
```

The operational store is opened read-only. Shell redirection of stdout is an explicit operator action; the command itself writes nothing.

### Proposal request contract

Request `kind: accepted-result-checkpoint-proposal-request`, `schema_version: 1`. Unknown fields, invalid types, duplicate identities, ambiguous references, and non-positive or non-integer revisions (including booleans and integral-looking floats) are rejected.

Required bindings include exact domain, task, plan ID/revision, checkpoint ID/base revision, packet fingerprint, result-manifest fingerprint, saved decision content fingerprint, selected step/agent, and checked output identities (`id`/`path`/`sha256`/`revision` only). Metadata includes `intended_next_checkpoint_revision` and `expected_previous_revision` (must equal the selected base revision and latest pointer); neither is a stored revision yet.

`result_observation` requires `assertion_kind: supplied-operator-assertion`, an explicit `asserted_at`, and a nonblank `summary`. That observation is an operator assertion. It is not authenticated execution time and is not invented from packet creation, acceptance time, filesystem mtime, or report prose.

### Timestamp meanings and ordering

| Field | Meaning |
|-------|---------|
| `result_observation.asserted_at` | Operator-asserted observation of the documented local result |
| `proposed_receipt_observed_at` | Proposed filing time for the `local-action-outcome` receipt |
| `candidate_captured_at` | Newly proposed checkpoint snapshot time; does **not** refresh original evidence timestamps |
| `evaluated_at` | Volatile local evaluation time for this preview; excluded from the stable proposal fingerprint |

Ordering (equal second-precision timestamps satisfy the relation):
`result_observation.asserted_at` ≤ acceptance `reviewed_at` / `recorded_at` constraints, and
`result_observation.asserted_at` ≤ `proposed_receipt_observed_at` ≤ `candidate_captured_at`.
A later receipt cannot conceal a result that predates its prerequisite chronology rules.

### What the proposal returns

- Proposed `local-step-result` and `local-action-outcome` JSON bodies plus evidence references (paths/digests). Receipt schemas stay narrow; richer decision/output provenance remains in the proposal envelope.
- A candidate checkpoint that moves **only** the selected pending step into confirmed actions, preserves the exact planned artifact set, preserves unrelated action states/authorizations/blockers/uncertainty/last-known-good, and adds only the new proposed evidence references.
- A fresh candidate assessment using the existing `review_checkpoint` rules against an explicit in-memory evidence overlay for the proposed files only. Marked `preview` / `unmaterialized_evidence`. This is **not** validation of materialized files. Ordinary production checkpoint review continues to reject missing files; there is no implicit overlay fallback.
- `ready_to_apply: true` only when the proposed transition itself is sound. A well-formed but blocked candidate is never advertised as ready to apply.
- Deterministic `proposal_fingerprint` over meaningful content. Applicability is recomputed on every request; identical previews do not create false evidence of a new action.

### Evidence overlay limitations

- Overlay resolves only the precisely declared new proposal references from canonical in-memory bytes with independently calculated digests.
- All other references go through the existing confined disk `EvidenceRoot` reader.
- Overlay rejects collisions with existing evidence identities/paths and never shadows existing evidence.
- Caller paths are never interpreted as trusted generated files.
- Base checkpoint must be the current latest revision when creating a new proposal; a superseded base returns a conflict. The exact requested revision is still validated. Historical read/retry semantics elsewhere are unchanged.

### Synthetic worked example

After a fixture accept decision for `market-competition` bound to checkpoint revision `1`:

1. Build a proposal request naming that decision, exact packet/result fingerprints, `checkpoint_revision: 1`, `expected_previous_revision: 1`, `intended_next_checkpoint_revision: 2`, operator-asserted result observation/summary, and distinct proposed evidence paths under `proposed/`.
2. Run `propose-work-checkpoint`. Stdout JSON has `status: proposed`, `ready_to_apply: true`, candidate pending actions without `market-competition`, and a preview assessment where that step is no longer eligible.
3. Confirm the store bytes, latest pointer, decision file, and evidence root are unchanged.
4. Tests may materialize the exact proposed evidence bytes into a temporary fixture root and run ordinary `review_checkpoint` without an overlay to prove schema compatibility. That helper is test-only and is not a production write path.

### Proposal CLI exit codes

Exit `0`: proposal constructed with `ready_to_apply: true` (stdout JSON). Exit `3`: well-formed refusal/blocked proposal or superseded/conflict path surfaced as a blocked report (stdout) or conflict (stderr). Exit `2`: invalid request/bindings (stderr). Exit `4`: missing/corrupt store or decision-directory failure (stderr). Success never means the checkpoint was saved, evidence was written, or publication/spending was authorized.
