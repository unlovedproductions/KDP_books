# KDP-PIN 5.0 · Local runtime

Increment 1 validates and records local manifests. It does not activate agents, execute workflows, check credentials or connectors, or authorize publication, spending or external actions. It uses only Python 3.11+ and its standard library.

Increment 2 builds local plans and validates proposed transfers and checkpoint evidence. Registration, selection, acknowledgment, and execution are separate. The planning CLI validates supplied manifests without reading, populating, or repairing the registry.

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
- `authorizations` supplies `{step_id,requirement_id,status}` with optional `evidence_id`. The plan defines the requirement independently. Omission is `absent`; `expired` and `revoked` block. An `asserted-current` entry requires an `authorization-assertion` receipt with the same `step_id`, `requirement_id`, `status`, plus `asserted_by`, `issued_at` and `expires_at`. Missing evidence, contradictory scope, or expiration blocks a protected step whose prerequisites are resolved. The assertion must not predate a required human decision record. While prerequisites are unresolved, the authorization check is explicitly deferred. A human gate itself is never an executor candidate. A matching, in-date declaration is still a supplied assertion; real identity, authority and revocation are not independently checked.

Use UTC timestamps (`YYYY-MM-DDTHH:MM:SSZ`). The checkpoint and evidence observations must be no more than 24 hours old and cannot be in the future; authorization has a separate expiry. A checkpoint that passes only identifies candidates for later executor review. Digest matches confirm local bytes, not whether an external action occurred or whether a human actually authorized release. `execution_authorized` and `publication_authorized` are always `false`.

Use a caller-authorized, dedicated evidence directory with no credentials or unrelated files. On Linux, evidence is opened read-only via no-follow directory descriptors. Absolute references, traversal, protected path names, symlinks, hard-linked files and nonregular files are rejected. The CLI bounds input and receipt JSON to 256 KiB and other evidence files to 32 MiB each. Keep evidence stable during review; this is not a transactional snapshot or live evidence resolver. No messages, model calls, launches, resumption, or external actions occur.
