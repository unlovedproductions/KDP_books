"""Local Recovery Agent contract and bounded recovery assessment.

DEFINITION participates in configuration fingerprints — do not alter casually.
Assessment explains a fresh checkpoint review; it does not resume work,
manufacture receipts, clear uncertainty, or grant permission.
"""

from __future__ import annotations

import json

from ..contracts import ContractError, MAX_JSON, NO_AUTHORITY, fingerprint, ident, utc_now

DEFINITION = {
    "id": "local.recovery",
    "contract_version": 1,
    "checkpoint": "Record domain, checkpoint ID and time, task state, confirmed actions, pending or uncertain actions, and evidence references.",
    "last_known_good": "Reference the exact validated revision, artifact digest and verification evidence; prove the reference is accessible and applicable.",
    "safe_resumption": "Resume only from verified state with sufficient evidence, reconciled actions, prerequisites satisfied, and currently valid authorization.",
    "blocked_resumption": "Report missing, stale, contradictory or uncertain evidence, unavailable known-good references and absent authorization as explicit blockers.",
    "uncertain_actions": "Reconcile a prior action against authoritative state before proceeding; if its outcome cannot be established, leave it blocked.",
    "restrictions": (
        "Do not recreate revoked permissions or infer publication or spend approval.",
        "Do not perform destructive restoration or blindly repeat uncertain actions.",
    ),
}

ASSESSMENT_SCHEMA_VERSION = 1
MAX_ASSESSMENT_JSON = MAX_JSON

# Distinguishes deliberate omission from an explicit None or other invalid value.
_CHECKPOINT_REVISION_OMITTED = object()


def _require_checkpoint_revision(checkpoint_revision):
    """Require an exact positive integer checkpoint revision; never select latest."""
    if checkpoint_revision is _CHECKPOINT_REVISION_OMITTED or checkpoint_revision is None:
        raise ContractError(
            "checkpoint_revision is required and must be a positive integer; "
            "omission does not select the latest checkpoint"
        )
    if type(checkpoint_revision) is not int or checkpoint_revision < 1:
        raise ContractError("checkpoint_revision must be a positive integer")
    return checkpoint_revision


def _checkpoint_supplied_state(checkpoint_payload):
    record = checkpoint_payload["record"]
    return {
        "confirmed_actions": record.get("confirmed_actions", []),
        "pending_actions": record.get("pending_actions", []),
        "uncertain_actions": record.get("uncertain_actions", []),
        "last_known_good": record.get("last_known_good"),
        "authorizations": record.get("authorizations", []),
        "blockers": record.get("blockers", []),
        "captured_at": record.get("captured_at"),
        "provenance": "checkpoint-supplied state; not independently cleared by this assessment",
    }


def _evidence_summary(review):
    checked = review.get("provenance", {}).get("locally_checked", [])
    succeeded = [item for item in checked if item.get("check") == "local-sha256-match"]
    failed_blockers = [
        blocker for blocker in review.get("blockers", [])
        if any(
            marker in blocker
            for marker in (
                "SHA-256", "No such", "mismatch", "cannot open", "file exceeds",
                "changed while reading", "not a regular",
            )
        )
    ]
    return {
        "succeeded": succeeded,
        "failed_or_missing_described_in_blockers": failed_blockers,
        "all_local_checks": checked,
    }


def _classify_uncertain_actions(review, supplied):
    """Separate checkpoint-supplied uncertain actions by the fresh reviewer's usable outcomes.

    Local acceptance requires membership in prerequisite_outcome_records after chronology
    and prerequisite checks, plus a local-reconciliation assertion for that step. A receipt
    or preliminary assertion alone is not sufficient.
    """
    usable = set(review.get("provenance", {}).get("prerequisite_outcome_records", []))
    reconciliations = {
        item["step_id"]: item
        for item in review.get("provenance", {}).get("supplied_assertions", [])
        if item.get("kind") == "local-reconciliation" and item.get("step_id") is not None
    }
    locally_reconciled = []
    unresolved = []
    for action in supplied.get("uncertain_actions", []):
        step_id = action.get("step_id") if isinstance(action, dict) else action
        assertion = reconciliations.get(step_id)
        if step_id in usable and assertion is not None:
            locally_reconciled.append({
                "step_id": step_id,
                "original_checkpoint_classification": "uncertain",
                "receipt_id": assertion.get("receipt_id"),
                "supporting_evidence_id": assertion.get("supporting_evidence_id"),
                "local_acceptance": "usable-prerequisite-outcome-after-fresh-review",
                "limitation": (
                    "local reconciliation acceptance under this fresh review only; "
                    "not authenticated external completion or execution authority"
                ),
            })
        else:
            unresolved.append(action)
    return locally_reconciled, unresolved


def _resolution_needs(review, unresolved_uncertainty):
    needs = []
    for blocker in review.get("blockers", []):
        needs.append({
            "kind": "blocker",
            "detail": blocker,
            "needed": "operator decision or corrected evidence/receipt satisfying the blocker",
            "permission": False,
        })
    for action in unresolved_uncertainty:
        step_id = action.get("step_id") if isinstance(action, dict) else action
        needs.append({
            "kind": "uncertain-action",
            "step_id": step_id,
            "needed": "reconciliation evidence establishing the prior outcome before any later resume",
            "permission": False,
        })
    if any("last-known-good" in blocker for blocker in review.get("blockers", [])):
        needs.append({
            "kind": "last-known-good",
            "needed": "applicable last-known-good receipt and supporting local artifact verification",
            "permission": False,
        })
    for step_id, waiting in review.get("waiting_on_prerequisites", {}).items():
        needs.append({
            "kind": "prerequisite",
            "step_id": step_id,
            "unresolved_prerequisites": waiting.get("unresolved_prerequisites", []),
            "human_decision_required": waiting.get("human_decision_required", False),
            "needed": "resolve prerequisite outcomes or human decision before candidate eligibility",
            "permission": False,
        })
    return needs


def assess_recovery(
    connection,
    *,
    domain_id,
    plan_id,
    plan_revision,
    checkpoint_id,
    recipes,
    evidence_root,
    checkpoint_revision=_CHECKPOINT_REVISION_OMITTED,
    clock=utc_now,
):
    """Explain a fresh checkpoint review for a Recovery-bound saved plan.

    Requires an exact positive integer checkpoint_revision. Omission never means latest.
    Does not mutate checkpoints, synthesize outcome receipts, clear uncertainty,
    refresh timestamps, manufacture approvals, or resume work.
    """
    # Lazy import: services.DEFINITION must load before plan/store (circular via schema).
    from ..records import ELIGIBLE
    from ..store import review_stored_checkpoint, show_record
    from .binding import load_bound_plan_service

    domain_id = ident(domain_id, "domain_id")
    plan_id = ident(plan_id, "plan_id")
    checkpoint_id = ident(checkpoint_id, "checkpoint_id")
    if type(plan_revision) is not int or plan_revision < 1:
        raise ContractError("plan_revision must be a positive integer")
    checkpoint_revision = _require_checkpoint_revision(checkpoint_revision)

    bound = load_bound_plan_service(
        connection,
        domain_id=domain_id,
        plan_id=plan_id,
        plan_revision=plan_revision,
        recipes=recipes,
        role="recovery",
    )
    plan = bound["plan"]
    step = bound["step"]

    checkpoint_shown = show_record(
        connection,
        domain_id,
        "checkpoint",
        checkpoint_id,
        revision=checkpoint_revision,
        recipes=recipes,
    )
    payload = checkpoint_shown["payload"]
    if payload.get("kind") != "saved-checkpoint":
        raise ContractError("payload is not a saved-checkpoint record")
    parent = payload["parent_plan"]
    if parent.get("domain_id") != domain_id:
        raise ContractError("checkpoint parent domain does not match the requested domain")
    if parent.get("plan_id") != plan_id:
        raise ContractError("checkpoint parent plan_id does not match the requested plan")
    if parent.get("plan_revision") != plan_revision:
        raise ContractError("checkpoint parent plan_revision does not match the requested plan revision")
    if parent.get("plan_sha256") != plan.scope.plan_sha256:
        raise ContractError("checkpoint parent plan digest does not match the reconstructed plan")
    if checkpoint_shown["record"]["revision"] != checkpoint_revision:
        raise ContractError("retrieved checkpoint revision disagrees with the requested checkpoint revision")

    review_result = review_stored_checkpoint(
        connection,
        domain_id=domain_id,
        checkpoint_id=checkpoint_id,
        plan_revision=plan_revision,
        recipes=recipes,
        evidence_root=evidence_root,
        revision=checkpoint_revision,
        clock=clock,
    )
    review_storage = review_result["storage"]["checkpoint_record"]
    if (
        review_storage["revision"] != checkpoint_revision
        or review_storage["record_id"] != checkpoint_id
        or review_storage["domain_id"] != domain_id
    ):
        raise ContractError(
            "fresh review checkpoint identity/revision disagrees with the assessment binding"
        )
    review = review_result["review"]
    supplied = _checkpoint_supplied_state(payload)
    evidence = _evidence_summary(review)
    locally_reconciled, unresolved_uncertainty = _classify_uncertain_actions(review, supplied)
    needs = _resolution_needs(review, unresolved_uncertainty)
    candidates = tuple(review.get("eligible_candidates") or ())
    suggested = [
        {
            "step_id": candidate if isinstance(candidate, str) else getattr(candidate, "id", str(candidate)),
            "role": "candidate-for-later-executor-review",
            "permission": False,
            "not_an_executable_command": True,
        }
        for candidate in candidates
    ]
    observed_at = clock().strftime("%Y-%m-%dT%H:%M:%SZ")
    blocked = review.get("status") != ELIGIBLE
    assessment_id = fingerprint({
        "kind": "recovery-assessment",
        "schema_version": ASSESSMENT_SCHEMA_VERSION,
        "domain_id": domain_id,
        "plan_id": plan_id,
        "plan_revision": plan_revision,
        "checkpoint_id": checkpoint_id,
        "checkpoint_revision": checkpoint_revision,
        "plan_sha256": plan.scope.plan_sha256,
        "observed_at": observed_at,
        "review_status": review.get("status"),
    })

    result = {
        "kind": "recovery-assessment",
        "assessment_id": assessment_id,
        "schema_version": ASSESSMENT_SCHEMA_VERSION,
        "status": "blocked" if blocked else "explained-eligible-for-later-executor-review",
        "observation_time": observed_at,
        "domain_id": domain_id,
        "service": {
            "role": "recovery",
            "agent_id": bound["binding"]["agent_id"],
            "implementation": bound["binding"]["implementation"],
            "step_id": step.id,
            "domain_id": bound["binding"]["domain_id"],
        },
        "plan_binding": {
            "plan_id": plan.scope.plan_id,
            "task_id": plan.scope.task_id,
            "plan_revision": plan_revision,
            "pack_version": plan.scope.pack_version,
            "configuration_sha256": plan.scope.configuration_sha256,
            "plan_sha256": plan.scope.plan_sha256,
            "storage_record": bound["plan_record"],
        },
        "checkpoint_binding": {
            "checkpoint_id": checkpoint_id,
            "checkpoint_revision": checkpoint_revision,
            "parent_plan": parent,
            "storage_record": checkpoint_shown["record"],
        },
        "fresh_review": review_result,
        "checkpoint_supplied_state": supplied,
        "local_evidence_checks": evidence,
        "confirmed_action_assertions": [
            item for item in review.get("provenance", {}).get("supplied_assertions", [])
            if item.get("kind") in ("local-action-outcome", "authorization")
        ],
        "pending_work": review.get("waiting_on_prerequisites", {}),
        "locally_reconciled_actions": locally_reconciled,
        "unresolved_uncertainty": unresolved_uncertainty,
        "last_known_good_applicability": [
            item for item in review.get("provenance", {}).get("supplied_assertions", [])
            if item.get("kind") == "last-known-good"
        ],
        "blockers": review.get("blockers", []),
        "prerequisite_dependencies": review.get("candidate_prerequisites", {}),
        "resolution_needs": needs,
        "candidate_steps": suggested,
        "execution_authorized": False,
        "publication_authorized": False,
        "provenance": {
            "assessment": (
                "deterministic local recovery explanation around a fresh checkpoint review; "
                "not autonomous resumption or production recovery"
            ),
            "assessment_id": (
                "ephemeral observation digest for this invocation; not a durable deduplication key"
            ),
            "review": (
                "reuses the existing fresh checkpoint reviewer; prior eligibility is not trusted"
            ),
            "checkpoint_revision": (
                "exact caller-supplied revision for retrieval, binding, fresh review, and report; "
                "never substituted with latest"
            ),
            "locally_reconciled_actions": (
                "uncertain actions whose outcomes the fresh reviewer accepted as usable "
                "prerequisite records after chronology checks; not authenticated external completion"
            ),
            "unresolved_uncertainty": (
                "checkpoint-supplied uncertain actions that remain unresolved under this fresh review"
            ),
            "candidates": (
                "suggested steps are recommendations for later executor review, not permission "
                "or executable commands; local save idempotency does not make a retry safe"
            ),
            "store": "opened read-only; checkpoint and evidence were not mutated",
            "not_performed": [
                "synthetic outcome receipts",
                "uncertainty clearance",
                "checkpoint timestamp refresh",
                "approval manufacture",
                "checkpoint rewrite",
                "task resumption",
                "publication",
            ],
        },
        **NO_AUTHORITY,
    }
    encoded = json.dumps(result, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_ASSESSMENT_JSON:
        raise ContractError(f"recovery assessment exceeds the {MAX_ASSESSMENT_JSON}-byte JSON limit")
    return result
