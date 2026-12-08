"""Read-only accepted-result checkpoint proposals (increment 7).

Constructs a preview for recording one accepted local work result in a subsequent
checkpoint revision. Does not write evidence, save a checkpoint, move a latest
pointer, alter a decision, execute work, or apply the proposal.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from .contracts import (
    ArtifactRef, ContractError, EvidenceRef, EvidenceRoot, MAX_JSON, NO_AUTHORITY,
    array, digest, fingerprint, ident, obj, relative_path, text, timestamp, utc_now,
)
from .plan import create_plan
from .records import (
    Checkpoint, ELIGIBLE, MAX_AGE, ProposedEvidenceOverlay, review_checkpoint,
)
from .store import StoreConflict, show_record
from .supported_work import assert_step_not_protected, lookup_supported_work
from .work_bridge import WorkBlocked, _as_packet, _iso, _load_bound_plan
from .work_contracts import compute_result_fingerprint, parse_result_manifest
from .work_decisions import (
    _assert_distinct_roots, review_work_decision, show_work_decision,
)

PROPOSAL_REQUEST_KIND = "accepted-result-checkpoint-proposal-request"
PROPOSAL_REQUEST_SCHEMA_VERSION = 1
PROPOSAL_KIND = "accepted-result-checkpoint-proposal"
PROPOSAL_SCHEMA_VERSION = 1
_RESULT_ASSERTION = "supplied-operator-assertion"
_RESULT_KIND = "local-step-result"
_OUTCOME_KIND = "local-action-outcome"
_OUTCOME = "local-result-recorded"

_REQUEST_FINGERPRINT_KEYS = (
    "kind",
    "schema_version",
    "decision_id",
    "domain_id",
    "task_id",
    "packet_id",
    "packet_content_fingerprint",
    "result_manifest_fingerprint",
    "decision_content_fingerprint",
    "plan_id",
    "plan_revision",
    "checkpoint_id",
    "checkpoint_revision",
    "intended_next_checkpoint_revision",
    "expected_previous_revision",
    "step_id",
    "agent_id",
    "checked_outputs",
    "result_observation",
    "proposed_receipt_observed_at",
    "candidate_captured_at",
    "proposed_evidence",
    "execution_authorized",
    "publication_authorized",
)


def _positive_int(value, field):
    if type(value) is not int or isinstance(value, bool) or value < 1:
        raise ContractError(f"{field} must be a positive integer")
    return value


def _iso_ts(value):
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _require_not_future(observed, now, field):
    if hasattr(now, "tzinfo") and now.tzinfo is not None and observed.tzinfo is None:
        observed = observed.replace(tzinfo=now.tzinfo)
    if (now - observed).total_seconds() < 0:
        raise ContractError(f"{field} must not be in the future under the local clock policy")
    return observed


def _require_fresh(observed, now, field):
    observed = _require_not_future(observed, now, field)
    if now - observed > MAX_AGE:
        raise ContractError(f"{field} is outside the local 24-hour freshness policy window")
    return observed


def _canonical_json_bytes(value):
    data = json.dumps(value, sort_keys=True, allow_nan=False, indent=2).encode("utf-8") + b"\n"
    if len(data) > MAX_JSON:
        raise ContractError(f"proposed evidence exceeds the {MAX_JSON}-byte JSON limit")
    return data


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _checked_output(value):
    obj(value, "checked output", ("id", "path", "sha256", "revision"))
    return {
        "id": ident(value["id"], "checked output.id"),
        "path": relative_path(value["path"]),
        "sha256": digest(value["sha256"], "checked output.sha256"),
        "revision": text(value["revision"], "checked output.revision", 128),
    }


def parse_proposal_request(value, *, clock=None):
    """Validate a strict proposal request. Rejects unknown fields and non-int revisions."""
    if clock is None:
        clock = utc_now
    obj(value, "checkpoint proposal request", _REQUEST_FINGERPRINT_KEYS)
    if value["kind"] != PROPOSAL_REQUEST_KIND:
        raise ContractError(f"proposal request kind must be {PROPOSAL_REQUEST_KIND}")
    if value["schema_version"] != PROPOSAL_REQUEST_SCHEMA_VERSION:
        raise ContractError(
            f"proposal request schema_version must be {PROPOSAL_REQUEST_SCHEMA_VERSION}"
        )
    if value["execution_authorized"] is not False or value["publication_authorized"] is not False:
        raise ContractError("proposal requests must keep execution and publication authority false")

    observation = obj(value["result_observation"], "result_observation", (
        "asserted_at", "assertion_kind", "summary",
    ))
    if observation["assertion_kind"] != _RESULT_ASSERTION:
        raise ContractError(
            f"result_observation.assertion_kind must be {_RESULT_ASSERTION}; "
            f"result observation time is an operator assertion, not authenticated execution"
        )
    proposed_evidence = obj(value["proposed_evidence"], "proposed_evidence", (
        "result_id", "result_path", "receipt_id", "receipt_path",
    ))
    now = clock()
    result_at = _require_fresh(
        timestamp(observation["asserted_at"], "result_observation.asserted_at"),
        now,
        "result_observation.asserted_at",
    )
    receipt_at = _require_fresh(
        timestamp(value["proposed_receipt_observed_at"], "proposed_receipt_observed_at"),
        now,
        "proposed_receipt_observed_at",
    )
    capture_at = _require_fresh(
        timestamp(value["candidate_captured_at"], "candidate_captured_at"),
        now,
        "candidate_captured_at",
    )
    if result_at > receipt_at:
        raise ContractError(
            "proposed_receipt_observed_at must be at or after result_observation.asserted_at; "
            "a later receipt cannot conceal an earlier inconsistent result"
        )
    if receipt_at > capture_at:
        raise ContractError(
            "candidate_captured_at must be at or after proposed_receipt_observed_at; "
            "confirmed-action receipts must not postdate candidate capture"
        )

    checked_outputs = [_checked_output(item) for item in array(value["checked_outputs"], "checked_outputs")]
    if not checked_outputs:
        raise ContractError("checked_outputs must be nonempty")
    seen_ids, seen_paths = set(), set()
    for item in checked_outputs:
        if item["id"] in seen_ids:
            raise ContractError(f"checked_outputs contains duplicate id {item['id']}")
        if item["path"] in seen_paths:
            raise ContractError(f"checked_outputs contains duplicate path {item['path']}")
        seen_ids.add(item["id"])
        seen_paths.add(item["path"])

    result_id = ident(proposed_evidence["result_id"], "proposed_evidence.result_id")
    receipt_id = ident(proposed_evidence["receipt_id"], "proposed_evidence.receipt_id")
    if result_id == receipt_id:
        raise ContractError("proposed result and receipt evidence identities must be distinct")
    result_path = relative_path(proposed_evidence["result_path"])
    receipt_path = relative_path(proposed_evidence["receipt_path"])
    if result_path == receipt_path:
        raise ContractError("proposed result and receipt evidence paths must be distinct")

    request = {
        "kind": PROPOSAL_REQUEST_KIND,
        "schema_version": PROPOSAL_REQUEST_SCHEMA_VERSION,
        "decision_id": ident(value["decision_id"], "decision_id"),
        "domain_id": ident(value["domain_id"], "domain_id"),
        "task_id": ident(value["task_id"], "task_id"),
        "packet_id": digest(value["packet_id"], "packet_id"),
        "packet_content_fingerprint": digest(
            value["packet_content_fingerprint"], "packet_content_fingerprint",
        ),
        "result_manifest_fingerprint": digest(
            value["result_manifest_fingerprint"], "result_manifest_fingerprint",
        ),
        "decision_content_fingerprint": digest(
            value["decision_content_fingerprint"], "decision_content_fingerprint",
        ),
        "plan_id": ident(value["plan_id"], "plan_id"),
        "plan_revision": _positive_int(value["plan_revision"], "plan_revision"),
        "checkpoint_id": ident(value["checkpoint_id"], "checkpoint_id"),
        "checkpoint_revision": _positive_int(value["checkpoint_revision"], "checkpoint_revision"),
        "intended_next_checkpoint_revision": _positive_int(
            value["intended_next_checkpoint_revision"], "intended_next_checkpoint_revision",
        ),
        "expected_previous_revision": _positive_int(
            value["expected_previous_revision"], "expected_previous_revision",
        ),
        "step_id": ident(value["step_id"], "step_id"),
        "agent_id": text(value["agent_id"], "agent_id", 128),
        "checked_outputs": checked_outputs,
        "result_observation": {
            "asserted_at": _iso_ts(result_at),
            "assertion_kind": _RESULT_ASSERTION,
            "summary": text(observation["summary"], "result_observation.summary", 4096),
            "label": (
                "operator-asserted result observation; not authenticated execution time and not "
                "derived from packet creation, acceptance time, filesystem mtime, or report prose"
            ),
        },
        "proposed_receipt_observed_at": _iso_ts(receipt_at),
        "candidate_captured_at": _iso_ts(capture_at),
        "proposed_evidence": {
            "result_id": result_id,
            "result_path": result_path,
            "receipt_id": receipt_id,
            "receipt_path": receipt_path,
        },
        **NO_AUTHORITY,
    }
    if request["intended_next_checkpoint_revision"] != request["expected_previous_revision"] + 1:
        raise ContractError(
            "intended_next_checkpoint_revision must equal expected_previous_revision + 1"
        )
    if request["expected_previous_revision"] != request["checkpoint_revision"]:
        raise ContractError(
            "expected_previous_revision must equal the explicitly selected base checkpoint_revision"
        )
    encoded = json.dumps(request, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_JSON:
        raise ContractError(f"proposal request exceeds the {MAX_JSON}-byte JSON limit")
    return request


def compute_proposal_request_fingerprint(request):
    body = {key: request[key] for key in _REQUEST_FINGERPRINT_KEYS}
    # Drop the documentation label from the stable request identity.
    observation = dict(body["result_observation"])
    observation.pop("label", None)
    body["result_observation"] = observation
    return fingerprint(body)


def _checkpoint_dict(checkpoint):
    def prior(action, evidence_key):
        item = {"step_id": action.step_id}
        if action.evidence_id is not None:
            item[evidence_key] = action.evidence_id
        return item

    data = {
        "checkpoint_id": checkpoint.checkpoint_id,
        "schema_version": checkpoint.schema_version,
        "scope": asdict(checkpoint.scope),
        "captured_at": _iso_ts(checkpoint.captured_at),
        "artifacts": [asdict(item) for item in checkpoint.artifacts],
        "evidence": [asdict(item) for item in checkpoint.evidence],
        "confirmed_actions": [
            prior(item, "outcome_evidence_id") for item in checkpoint.confirmed_actions
        ],
        "pending_actions": list(checkpoint.pending_actions),
        "uncertain_actions": [
            prior(item, "reconciliation_evidence_id") for item in checkpoint.uncertain_actions
        ],
        "authorizations": [
            {key: value for key, value in asdict(item).items() if value is not None}
            for item in checkpoint.authorizations
        ],
        "blockers": list(checkpoint.blockers),
    }
    if checkpoint.last_known_good is not None:
        data["last_known_good"] = checkpoint.last_known_good
    return data


def _assert_bindings(request, packet, manifest, decision_record):
    errors = []
    decision_request = decision_record["request"]
    if request["decision_id"] != decision_record["decision_id"]:
        errors.append("proposal decision_id does not match the saved decision")
    if request["decision_content_fingerprint"] != decision_record["content_fingerprint"]:
        errors.append("proposal decision_content_fingerprint does not match the saved decision")
    if request["domain_id"] != packet["domain_id"] or request["domain_id"] != manifest["domain_id"]:
        errors.append("proposal domain_id does not match the packet/result binding")
    if request["task_id"] != packet["task_id"] or request["task_id"] != manifest["task_id"]:
        errors.append("proposal task_id does not match the packet/result binding")
    if request["packet_id"] != packet["packet_id"] or request["packet_id"] != manifest["packet_id"]:
        errors.append("proposal packet_id does not match the packet/result")
    if request["packet_content_fingerprint"] != packet["content_fingerprint"]:
        errors.append("proposal packet_content_fingerprint does not match the packet")
    if request["packet_content_fingerprint"] != manifest["packet_content_fingerprint"]:
        errors.append("proposal packet_content_fingerprint does not match the result")
    result_fp = compute_result_fingerprint(manifest)
    if request["result_manifest_fingerprint"] != result_fp:
        errors.append("proposal result_manifest_fingerprint does not match the supplied result")
    for field in (
        "plan_id", "plan_revision", "checkpoint_id", "checkpoint_revision", "step_id", "agent_id",
    ):
        if request[field] != packet[field] or request[field] != manifest[field]:
            errors.append(f"proposal {field} does not match the packet/result binding")
        if request[field] != decision_request[field]:
            errors.append(f"proposal {field} does not match the saved decision binding")
    if request["domain_id"] != decision_request["domain_id"]:
        errors.append("proposal domain_id does not match the saved decision")
    if request["packet_id"] != decision_request["packet_id"]:
        errors.append("proposal packet_id does not match the saved decision")
    if request["packet_content_fingerprint"] != decision_request["packet_content_fingerprint"]:
        errors.append("proposal packet_content_fingerprint does not match the saved decision")
    if request["result_manifest_fingerprint"] != decision_request["result_manifest_fingerprint"]:
        errors.append("proposal result_manifest_fingerprint does not match the saved decision")
    def output_key(item):
        return (item["id"], item["path"], item["sha256"], item["revision"])

    prior_outputs = {output_key(item) for item in decision_record["checked_outputs"]}
    requested_outputs = {output_key(item) for item in request["checked_outputs"]}
    if prior_outputs != requested_outputs:
        errors.append("proposal checked_outputs do not match the saved decision checked outputs")
    current_outputs = {output_key(item) for item in manifest["output_artifacts"]}
    if requested_outputs != current_outputs:
        errors.append("proposal checked_outputs do not match the supplied result outputs")
    if errors:
        raise ContractError("; ".join(errors))


def _build_proposed_bodies(request, checkpoint_dict):
    scope = deepcopy(checkpoint_dict["scope"])
    artifacts = deepcopy(checkpoint_dict["artifacts"])
    step_id = request["step_id"]
    result_body = {
        "kind": _RESULT_KIND,
        "scope": scope,
        "artifacts": artifacts,
        "observed_at": request["result_observation"]["asserted_at"],
        "step_id": step_id,
        "summary": request["result_observation"]["summary"],
    }
    receipt_body = {
        "kind": _OUTCOME_KIND,
        "scope": deepcopy(scope),
        "artifacts": deepcopy(artifacts),
        "observed_at": request["proposed_receipt_observed_at"],
        "step_id": step_id,
        "outcome": _OUTCOME,
        "supporting_evidence_id": request["proposed_evidence"]["result_id"],
    }
    result_bytes = _canonical_json_bytes(result_body)
    receipt_bytes = _canonical_json_bytes(receipt_body)
    result_ref = EvidenceRef(
        request["proposed_evidence"]["result_id"],
        request["proposed_evidence"]["result_path"],
        _sha256(result_bytes),
    )
    receipt_ref = EvidenceRef(
        request["proposed_evidence"]["receipt_id"],
        request["proposed_evidence"]["receipt_path"],
        _sha256(receipt_bytes),
    )
    return result_body, receipt_body, result_bytes, receipt_bytes, result_ref, receipt_ref


def _build_candidate(checkpoint_dict, request, result_ref, receipt_ref):
    candidate = deepcopy(checkpoint_dict)
    step_id = request["step_id"]
    if step_id not in candidate["pending_actions"]:
        raise WorkBlocked(
            f"selected step {step_id} is not a pending action in the base checkpoint",
            report={
                "status": "blocked",
                "reason": "target step is not pending",
                "step_id": step_id,
                "pending_actions": list(candidate["pending_actions"]),
                "confirmed_actions": list(candidate["confirmed_actions"]),
                "uncertain_actions": list(candidate["uncertain_actions"]),
                **NO_AUTHORITY,
            },
        )
    confirmed_ids = {item["step_id"] for item in candidate["confirmed_actions"]}
    uncertain_ids = {item["step_id"] for item in candidate["uncertain_actions"]}
    if step_id in confirmed_ids or step_id in uncertain_ids:
        raise WorkBlocked(
            f"selected step {step_id} is already confirmed or uncertain",
            report={
                "status": "blocked",
                "reason": "target step is not uniquely pending",
                "step_id": step_id,
                **NO_AUTHORITY,
            },
        )

    existing_ids = {ref["id"] for ref in candidate["evidence"]}
    existing_paths = {ref["path"] for ref in candidate["evidence"]}
    artifact_ids = {ref["id"] for ref in candidate["artifacts"]}
    artifact_paths = {ref["path"] for ref in candidate["artifacts"]}
    for ref in (result_ref, receipt_ref):
        if ref.id in existing_ids or ref.id in artifact_ids:
            raise ContractError(f"proposed evidence id {ref.id} collides with existing references")
        if ref.path in existing_paths or ref.path in artifact_paths:
            raise ContractError(f"proposed evidence path {ref.path} collides with existing references")
        for artifact in candidate["artifacts"]:
            if artifact["sha256"] == ref.sha256 and artifact["path"] != ref.path:
                raise ContractError(
                    f"proposed evidence digest for {ref.id} contradicts an existing artifact digest binding"
                )

    candidate["pending_actions"] = [item for item in candidate["pending_actions"] if item != step_id]
    candidate["confirmed_actions"] = list(candidate["confirmed_actions"]) + [{
        "step_id": step_id,
        "outcome_evidence_id": receipt_ref.id,
    }]
    candidate["evidence"] = list(candidate["evidence"]) + [asdict(result_ref), asdict(receipt_ref)]
    candidate["captured_at"] = request["candidate_captured_at"]
    # Preserve planned artifacts, unrelated action states, authorizations, blockers,
    # uncertainty, and last-known-good exactly; do not manufacture reconciliation.
    return candidate


def _proposal_fingerprint_body(proposal):
    return {
        "kind": proposal["kind"],
        "schema_version": proposal["schema_version"],
        "request": proposal["request"],
        "bindings": proposal["bindings"],
        "decision_id": proposal["decision_id"],
        "decision_content_fingerprint": proposal["decision_content_fingerprint"],
        "proposed_local_step_result": proposal["proposed_local_step_result"],
        "proposed_local_action_outcome": proposal["proposed_local_action_outcome"],
        "proposed_evidence_references": proposal["proposed_evidence_references"],
        "candidate_checkpoint": proposal["candidate_checkpoint"],
        "intended_next_checkpoint_revision": proposal["intended_next_checkpoint_revision"],
        "expected_previous_revision": proposal["expected_previous_revision"],
        "ready_to_apply": proposal["ready_to_apply"],
        "statements": proposal["statements"],
        "execution_authorized": proposal["execution_authorized"],
        "publication_authorized": proposal["publication_authorized"],
        "checkpoint_saved": proposal["checkpoint_saved"],
        "evidence_written": proposal["evidence_written"],
        "decision_altered": proposal["decision_altered"],
        "latest_pointer_moved": proposal["latest_pointer_moved"],
    }


def compute_proposal_fingerprint(proposal):
    return fingerprint(_proposal_fingerprint_body(proposal))


def propose_work_checkpoint(
    connection,
    *,
    request,
    packet,
    result_manifest,
    recipes,
    evidence_root,
    output_root,
    decision_dir,
    clock=None,
):
    """Build a read-only accepted-result checkpoint proposal.

    Requires a saved accept decision that is freshly applicable. Opens the store
    read-only. Writes nothing. Recomputes applicability on every call.
    """
    if clock is None:
        clock = utc_now
    _assert_distinct_roots(
        evidence_root, output_root, decision_dir,
        labels=("evidence root", "output root", "decision directory"),
    )
    # Validate input evidence root confinement early (symlink/parent policy).
    with EvidenceRoot(evidence_root):
        pass
    output_path = Path(output_root)
    with EvidenceRoot(output_path):
        pass

    parsed = parse_proposal_request(request, clock=clock)
    packet = _as_packet(packet)
    manifest = parse_result_manifest(result_manifest)
    if manifest["result_status"] != "produced":
        raise WorkBlocked(
            "checkpoint proposal requires a produced result",
            report={
                "status": "blocked",
                "reason": "result_status is not produced",
                "result_status": manifest["result_status"],
                **NO_AUTHORITY,
            },
        )

    historical = show_work_decision(decision_dir=decision_dir, decision_id=parsed["decision_id"])
    decision_record = historical["decision"]
    if decision_record["request"]["decision"] != "accept":
        raise WorkBlocked(
            "checkpoint proposal requires a saved accept decision; "
            f"historical decision is {decision_record['request']['decision']}",
            report={
                "status": "blocked",
                "reason": "decision is not accept",
                "historical_decision": decision_record["request"]["decision"],
                **NO_AUTHORITY,
            },
        )
    _assert_bindings(parsed, packet, manifest, decision_record)

    reviewed_at = timestamp(decision_record["request"]["reviewed_at"], "reviewed_at")
    result_at = timestamp(parsed["result_observation"]["asserted_at"], "result_observation.asserted_at")
    if result_at > reviewed_at:
        raise ContractError(
            "result_observation.asserted_at must be at or before the acceptance reviewed_at; "
            "acceptance cannot predate the asserted result observation"
        )
    recorded_at = timestamp(decision_record["recorded_at"], "recorded_at")
    capture_at = timestamp(parsed["candidate_captured_at"], "candidate_captured_at")
    if reviewed_at > capture_at or recorded_at > capture_at:
        raise ContractError(
            "candidate_captured_at must be at or after acceptance reviewed_at and recorded_at"
        )

    applicability = review_work_decision(
        connection,
        decision_dir=decision_dir,
        decision_id=parsed["decision_id"],
        packet=packet,
        result_manifest=manifest,
        recipes=recipes,
        evidence_root=evidence_root,
        output_root=output_root,
        clock=clock,
    )
    if applicability["status"] != "applicable":
        raise WorkBlocked(
            "checkpoint proposal requires a freshly applicable accept decision; "
            f"review status is {applicability['status']}",
            report={
                "status": "blocked",
                "reason": "decision review is not applicable",
                "decision_review": applicability,
                "ready_to_apply": False,
                **NO_AUTHORITY,
            },
        )

    plan_shown, plan = _load_bound_plan(
        connection,
        domain_id=parsed["domain_id"],
        plan_id=parsed["plan_id"],
        plan_revision=parsed["plan_revision"],
        recipes=recipes,
    )
    if plan_shown["payload"]["scope"]["task_id"] != parsed["task_id"]:
        raise ContractError("proposal task_id does not match the saved plan task")
    steps = {step.id: step for step in plan.steps}
    if parsed["step_id"] not in steps:
        raise ContractError(f"selected step {parsed['step_id']} is not in the reconstructed plan")
    step = steps[parsed["step_id"]]
    assert_step_not_protected(step)
    lookup_supported_work(parsed["domain_id"], plan.capability, parsed["step_id"])
    if step.agent_id != parsed["agent_id"]:
        raise ContractError("plan step agent does not match the proposal agent_id")

    exact = show_record(
        connection,
        parsed["domain_id"],
        "checkpoint",
        parsed["checkpoint_id"],
        revision=parsed["checkpoint_revision"],
        recipes=recipes,
    )
    latest = show_record(
        connection,
        parsed["domain_id"],
        "checkpoint",
        parsed["checkpoint_id"],
        revision=None,
        recipes=recipes,
    )
    latest_revision = latest["record"]["revision"]
    if latest_revision != parsed["checkpoint_revision"]:
        raise StoreConflict(
            f"base checkpoint revision {parsed['checkpoint_revision']} has been superseded; "
            f"latest is {latest_revision}; refusing to silently rebase the proposal"
        )
    if exact["record"]["revision"] != parsed["checkpoint_revision"]:
        raise ContractError("retrieved checkpoint revision does not match the requested base revision")
    payload = exact["payload"]
    if payload.get("kind") != "saved-checkpoint":
        raise ContractError("retrieved payload is not a saved-checkpoint record")
    parent = payload["parent_plan"]
    if parent["plan_id"] != parsed["plan_id"] or parent["plan_revision"] != parsed["plan_revision"]:
        raise ContractError("checkpoint parent plan binding does not match the proposal")
    if parent["domain_id"] != parsed["domain_id"] or parent["task_id"] != parsed["task_id"]:
        raise ContractError("checkpoint parent domain/task binding does not match the proposal")

    base_checkpoint = Checkpoint.parse(payload["record"])
    base_dict = _checkpoint_dict(base_checkpoint)
    # Confirm the selected step is eligible under the *current* base checkpoint review.
    base_review = review_checkpoint(base_checkpoint, plan, evidence_root, clock=clock)
    if (
        base_review.get("status") != ELIGIBLE
        or parsed["step_id"] not in base_review.get("eligible_candidates", ())
    ):
        raise WorkBlocked(
            f"selected step {parsed['step_id']} is not eligible under the current base checkpoint",
            report={
                "status": "blocked",
                "reason": "base checkpoint does not make the selected step eligible",
                "base_checkpoint_review": base_review,
                "ready_to_apply": False,
                **NO_AUTHORITY,
            },
        )

    result_body, receipt_body, result_bytes, receipt_bytes, result_ref, receipt_ref = (
        _build_proposed_bodies(parsed, base_dict)
    )
    # Collision checks against original evidence only (before candidate adds them).
    overlay = ProposedEvidenceOverlay(((result_ref, result_bytes), (receipt_ref, receipt_bytes)))
    overlay.reject_collisions((*base_checkpoint.evidence, *base_checkpoint.artifacts))

    candidate_dict = _build_candidate(base_dict, parsed, result_ref, receipt_ref)
    candidate = Checkpoint.parse(candidate_dict)
    candidate_review = review_checkpoint(
        candidate, plan, evidence_root, clock=clock, evidence_overlay=overlay,
    )
    target_confirmed = any(
        action.step_id == parsed["step_id"] for action in candidate.confirmed_actions
    )
    target_still_pending = parsed["step_id"] in candidate.pending_actions
    target_uncertain = parsed["step_id"] in {
        action.step_id for action in candidate.uncertain_actions
    }
    target_still_eligible = parsed["step_id"] in candidate_review.get("eligible_candidates", ())
    assessment_blockers = list(candidate_review.get("blockers", []))
    only_terminal_empty_frontier = (
        not candidate.pending_actions
        and assessment_blockers
        and all(item.startswith("no pending step is eligible") for item in assessment_blockers)
    )
    # Ready means the proposed transition itself is sound. A terminal empty frontier after
    # confirming the final pending step is not a refusal of the proposal. Any other blocker is.
    ready = (
        target_confirmed
        and not target_still_pending
        and not target_uncertain
        and not target_still_eligible
        and (
            candidate_review.get("status") == ELIGIBLE
            or only_terminal_empty_frontier
        )
    )

    evaluated_at = _iso(clock)
    request_fingerprint = compute_proposal_request_fingerprint(parsed)
    bindings = {
        "domain_id": parsed["domain_id"],
        "task_id": parsed["task_id"],
        "plan_id": parsed["plan_id"],
        "plan_revision": parsed["plan_revision"],
        "checkpoint_id": parsed["checkpoint_id"],
        "checkpoint_revision": parsed["checkpoint_revision"],
        "packet_id": parsed["packet_id"],
        "packet_content_fingerprint": parsed["packet_content_fingerprint"],
        "result_manifest_fingerprint": parsed["result_manifest_fingerprint"],
        "decision_id": parsed["decision_id"],
        "decision_content_fingerprint": parsed["decision_content_fingerprint"],
        "step_id": parsed["step_id"],
        "agent_id": parsed["agent_id"],
        "checked_outputs": list(parsed["checked_outputs"]),
    }
    proposal = {
        "kind": PROPOSAL_KIND,
        "schema_version": PROPOSAL_SCHEMA_VERSION,
        "status": "proposed" if ready else "blocked",
        "request": parsed,
        "request_fingerprint": request_fingerprint,
        "bindings": bindings,
        "decision_id": parsed["decision_id"],
        "decision_content_fingerprint": parsed["decision_content_fingerprint"],
        "decision_review_status": applicability["status"],
        "proposed_local_step_result": {
            "body": result_body,
            "evidence_id": result_ref.id,
            "path": result_ref.path,
            "sha256": result_ref.sha256,
            "bytes_sha256": result_ref.sha256,
            "observation_label": "operator-asserted-result-observation",
        },
        "proposed_local_action_outcome": {
            "body": receipt_body,
            "evidence_id": receipt_ref.id,
            "path": receipt_ref.path,
            "sha256": receipt_ref.sha256,
            "bytes_sha256": receipt_ref.sha256,
        },
        "proposed_evidence_references": [asdict(result_ref), asdict(receipt_ref)],
        "candidate_checkpoint": candidate_dict,
        "intended_next_checkpoint_revision": parsed["intended_next_checkpoint_revision"],
        "expected_previous_revision": parsed["expected_previous_revision"],
        "base_checkpoint_review": {
            "status": base_review.get("status"),
            "eligible_candidates": list(base_review.get("eligible_candidates", ())),
            "blockers": list(base_review.get("blockers", [])),
        },
        "candidate_checkpoint_assessment": {
            **candidate_review,
            "preview": True,
            "unmaterialized_evidence": True,
            "materialized_file_validation": False,
            "note": (
                "Assessment used an explicit in-memory evidence overlay for the proposed "
                "references only; it is not validation of materialized files. A future apply "
                "must revalidate freshness and expected revision; this preview reserves nothing."
            ),
        },
        "ready_to_apply": ready,
        "evaluated_at": evaluated_at,
        "checkpoint_saved": False,
        "evidence_written": False,
        "decision_altered": False,
        "latest_pointer_moved": False,
        "store_mutated": False,
        "workflow_advanced": False,
        **NO_AUTHORITY,
        "statements": {
            "read_only_proposal": True,
            "no_evidence_written": True,
            "no_checkpoint_saved": True,
            "no_latest_pointer_moved": True,
            "no_decision_altered": True,
            "no_decision_cleanup_reconciliation": True,
            "preview_reserves_nothing": True,
            "historical_acceptance_alone_insufficient": True,
            "fresh_applicability_required": True,
            "result_observation_is_operator_assertion": True,
            "candidate_capture_does_not_refresh_original_evidence": True,
            "no_publication_or_spending_authority": True,
        },
        "timestamp_meanings": {
            "result_observation.asserted_at": (
                "operator-asserted observation of the documented local result; not authenticated "
                "execution time"
            ),
            "proposed_receipt_observed_at": (
                "proposed filing time for the local-action-outcome receipt; must be at or after "
                "the asserted result time and at or before candidate capture"
            ),
            "candidate_captured_at": (
                "newly proposed checkpoint snapshot time; does not refresh original evidence "
                "timestamps"
            ),
            "evaluated_at": (
                "volatile local evaluation time for this preview; excluded from the stable "
                "proposal fingerprint"
            ),
            "ordering": (
                "result_observation.asserted_at <= acceptance reviewed_at/recorded_at constraints "
                "and <= proposed_receipt_observed_at <= candidate_captured_at; equal second-"
                "precision timestamps satisfy ordering"
            ),
        },
    }
    proposal["proposal_fingerprint"] = compute_proposal_fingerprint(proposal)
    if not ready:
        proposal["status"] = "blocked"
        proposal["ready_to_apply"] = False
    encoded = json.dumps(proposal, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_JSON * 4:
        raise ContractError("proposal response exceeds the transport size bound")
    return proposal


def materialize_proposed_evidence_for_tests(evidence_root, proposal):
    """Test-only helper: write exact proposed evidence bytes under a temporary root.

    Not a production write path. Callers must use a disposable fixture directory.
    """
    root = Path(evidence_root)
    written = []
    for item, body_key in (
        (proposal["proposed_local_step_result"], "body"),
        (proposal["proposed_local_action_outcome"], "body"),
    ):
        path = root / item["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        data = _canonical_json_bytes(item[body_key])
        if _sha256(data) != item["sha256"]:
            raise ContractError("test materialization digest mismatch")
        path.write_bytes(data)
        written.append(str(path))
    return written
