"""Operator review decisions for Cursor work results (increment 6 / 6.1).

Records an explicit local operator assessment of a specific work result. Does not
authenticate the reviewer, advance checkpoints or workflows, create action-outcome
or reconciliation receipts, grant publication authority, or launch agents/models.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile

from .contracts import (
    ContractError, EvidenceRoot, MAX_JSON, NO_AUTHORITY, array, choices, decode,
    digest, fingerprint, ident, load_json, obj, relative_path, text, timestamp,
    utc_now,
)
from .records import MAX_AGE
from .work_bridge import WorkBlocked, _as_packet, _iso, validate_work_result
from .work_contracts import (
    compute_result_fingerprint, parse_result_manifest,
)

DECISION_REQUEST_KIND = "operator-work-decision-request"
DECISION_REQUEST_SCHEMA_VERSION = 1
DECISION_RECORD_KIND = "operator-work-decision-record"
DECISION_RECORD_SCHEMA_VERSION = 1
_DECISIONS = ("accept", "reject", "request-changes")
_REVIEWER_ASSERTION = "supplied-operator-assertion"
_PERSISTENCE_KEY = "_decision_persistence"
_TEMP_NAME_RE = re.compile(r"\.decision-[a-zA-Z0-9_-]+\.tmp")

_REQUEST_FINGERPRINT_KEYS = (
    "kind",
    "schema_version",
    "decision_id",
    "domain_id",
    "packet_id",
    "packet_content_fingerprint",
    "result_manifest_fingerprint",
    "plan_id",
    "plan_revision",
    "checkpoint_id",
    "checkpoint_revision",
    "step_id",
    "agent_id",
    "decision",
    "reviewer",
    "reviewed_at",
    "rationale",
    "requested_changes",
    "acknowledged_result_disclosures",
    "execution_authorized",
    "publication_authorized",
)


class DecisionConflict(ValueError):
    """Same decision identity already exists with different meaningful content."""


class DecisionPersistenceError(RuntimeError):
    """Decision directory write or path confinement failed."""


def _positive_int(value, field):
    if type(value) is not int or value < 1:
        raise ContractError(f"{field} must be a positive integer")
    return value


def _string_list(values, field, *, limit=1024):
    return [text(item, field, limit) for item in values]


def _require_fresh_review_time(reviewed_at, now, field):
    """Reviewer-asserted time must not be future and must fall within the 24h local policy window."""
    delta = now - reviewed_at
    if delta.total_seconds() < 0:
        raise ContractError(f"{field} must not be in the future under the local clock policy")
    if delta > MAX_AGE:
        raise ContractError(f"{field} is outside the local 24-hour review-time policy window")


def _symlink_in_parents(path):
    current = Path("/")
    for part in Path(path).parts[1:]:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _validated_dedicated_dir(root, label):
    """Validate a caller-supplied absolute directory before resolving symlinks away."""
    path = Path(root)
    if not path.is_absolute():
        raise ContractError(f"{label} must be a dedicated absolute directory")
    if ".." in path.parts or path == Path("/"):
        raise ContractError(f"{label} must be a dedicated absolute directory without traversal")
    try:
        EvidenceRoot(path)
    except ContractError as error:
        raise ContractError(f"{label} rejected: {error}") from error
    if path.is_symlink() or _symlink_in_parents(path):
        raise ContractError(f"{label} must not use symlinked directories or parents")
    if not path.exists() or not path.is_dir() or path.is_symlink():
        raise ContractError(f"{label} must already exist as a real directory")
    try:
        resolved = path.resolve(strict=True)
    except OSError as error:
        raise ContractError(f"{label} must already exist as a real directory") from error
    if resolved != path:
        raise ContractError(f"{label} must not use symlinked directories or parents")
    return path


def _assert_distinct_roots(*roots, labels):
    validated = []
    for root, label in zip(roots, labels):
        validated.append((_validated_dedicated_dir(root, label), label))
    for index, (left, left_label) in enumerate(validated):
        for right, right_label in validated[index + 1:]:
            if left == right:
                raise ContractError(f"{left_label} must be distinct from {right_label}")
            left_s, right_s = str(left), str(right)
            if left_s.startswith(right_s + "/") or right_s.startswith(left_s + "/"):
                raise ContractError(
                    f"{left_label} must not nest under or contain {right_label}"
                )


def decision_request_fingerprint_body(request):
    missing = [key for key in _REQUEST_FINGERPRINT_KEYS if key not in request]
    if missing:
        raise ContractError(f"decision request is missing fingerprint fields: {', '.join(missing)}")
    return {key: request[key] for key in _REQUEST_FINGERPRINT_KEYS}


def compute_decision_request_fingerprint(request):
    return fingerprint(decision_request_fingerprint_body(request))


def parse_decision_request(value, *, clock=None, require_review_time_policy=True):
    """Validate an operator-decision request. Missing decision never defaults to accept.

    Structural validation is independent of the 24-hour review-time policy. Pass
    require_review_time_policy=False only when recovering an identical historical save.
    """
    if clock is None:
        clock = utc_now
    obj(value, "operator decision request", (
        "kind", "schema_version", "decision_id", "domain_id", "packet_id",
        "packet_content_fingerprint", "result_manifest_fingerprint", "plan_id",
        "plan_revision", "checkpoint_id", "checkpoint_revision", "step_id", "agent_id",
        "decision", "reviewer", "reviewed_at", "rationale", "requested_changes",
        "acknowledged_result_disclosures", "execution_authorized", "publication_authorized",
    ))
    if value["kind"] != DECISION_REQUEST_KIND:
        raise ContractError(f"decision request kind must be {DECISION_REQUEST_KIND}")
    if value["schema_version"] != DECISION_REQUEST_SCHEMA_VERSION:
        raise ContractError(
            f"decision request schema_version must be {DECISION_REQUEST_SCHEMA_VERSION}"
        )
    if "decision" not in value or value["decision"] is None:
        raise ContractError("decision is required; missing decision does not default to accept")
    decision = choices(value["decision"], "decision", _DECISIONS)
    reviewer = obj(value["reviewer"], "reviewer", ("label", "assertion_kind"))
    if reviewer["assertion_kind"] != _REVIEWER_ASSERTION:
        raise ContractError(
            f"reviewer.assertion_kind must be {_REVIEWER_ASSERTION}; "
            f"reviewer identity remains a supplied local assertion"
        )
    reviewed_at = timestamp(value["reviewed_at"], "reviewed_at")
    now = clock()
    if hasattr(now, "tzinfo") and now.tzinfo is not None and reviewed_at.tzinfo is None:
        reviewed_at = reviewed_at.replace(tzinfo=now.tzinfo)
    if require_review_time_policy:
        _require_fresh_review_time(reviewed_at, now, "reviewed_at")
    rationale = text(value["rationale"], "rationale", 4096)
    requested_changes = _string_list(array(value["requested_changes"], "requested_changes"), "requested_changes")
    if decision == "request-changes" and not requested_changes:
        raise ContractError("request-changes requires a nonempty requested_changes list")
    if decision != "request-changes" and requested_changes:
        raise ContractError(f"{decision} must not carry requested_changes; use an empty list")
    disclosures = obj(value["acknowledged_result_disclosures"], "acknowledged_result_disclosures", (
        "missing_evidence", "limitations", "unresolved_questions", "disclosures_fingerprint",
    ))
    acknowledged = {
        "missing_evidence": _string_list(
            array(disclosures["missing_evidence"], "acknowledged_result_disclosures.missing_evidence"),
            "acknowledged missing_evidence",
        ),
        "limitations": _string_list(
            array(disclosures["limitations"], "acknowledged_result_disclosures.limitations"),
            "acknowledged limitations",
        ),
        "unresolved_questions": _string_list(
            array(disclosures["unresolved_questions"], "acknowledged_result_disclosures.unresolved_questions"),
            "acknowledged unresolved_questions",
        ),
        "disclosures_fingerprint": digest(
            disclosures["disclosures_fingerprint"], "disclosures_fingerprint",
        ),
    }
    expected_disclosure_fp = fingerprint({
        "missing_evidence": acknowledged["missing_evidence"],
        "limitations": acknowledged["limitations"],
        "unresolved_questions": acknowledged["unresolved_questions"],
    })
    if acknowledged["disclosures_fingerprint"] != expected_disclosure_fp:
        raise ContractError(
            "acknowledged_result_disclosures.disclosures_fingerprint does not match the "
            "exact acknowledged disclosure lists"
        )
    if value["execution_authorized"] is not False or value["publication_authorized"] is not False:
        raise ContractError("decision requests must keep execution and publication authority false")
    request = {
        "kind": DECISION_REQUEST_KIND,
        "schema_version": DECISION_REQUEST_SCHEMA_VERSION,
        "decision_id": ident(value["decision_id"], "decision_id"),
        "domain_id": ident(value["domain_id"], "domain_id"),
        "packet_id": digest(value["packet_id"], "packet_id"),
        "packet_content_fingerprint": digest(
            value["packet_content_fingerprint"], "packet_content_fingerprint",
        ),
        "result_manifest_fingerprint": digest(
            value["result_manifest_fingerprint"], "result_manifest_fingerprint",
        ),
        "plan_id": ident(value["plan_id"], "plan_id"),
        "plan_revision": _positive_int(value["plan_revision"], "plan_revision"),
        "checkpoint_id": ident(value["checkpoint_id"], "checkpoint_id"),
        "checkpoint_revision": _positive_int(value["checkpoint_revision"], "checkpoint_revision"),
        "step_id": ident(value["step_id"], "step_id"),
        "agent_id": text(value["agent_id"], "agent_id", 128),
        "decision": decision,
        "reviewer": {
            "label": text(reviewer["label"], "reviewer.label", 256),
            "assertion_kind": _REVIEWER_ASSERTION,
        },
        "reviewed_at": reviewed_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rationale": rationale,
        "requested_changes": requested_changes,
        "acknowledged_result_disclosures": acknowledged,
        **NO_AUTHORITY,
    }
    encoded = json.dumps(request, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_JSON:
        raise ContractError(f"decision request exceeds the {MAX_JSON}-byte JSON limit")
    return request


def _disclosure_fingerprint(manifest):
    return fingerprint({
        "missing_evidence": list(manifest["missing_evidence"]),
        "limitations": list(manifest["limitations"]),
        "unresolved_questions": list(manifest["unresolved_questions"]),
    })


def _assert_request_bindings(request, packet, manifest):
    errors = []
    if request["domain_id"] != packet["domain_id"] or request["domain_id"] != manifest["domain_id"]:
        errors.append("decision domain_id does not match the packet/result binding")
    if request["packet_id"] != packet["packet_id"] or request["packet_id"] != manifest["packet_id"]:
        errors.append("decision packet_id does not match the packet/result")
    if request["packet_content_fingerprint"] != packet["content_fingerprint"]:
        errors.append("decision packet_content_fingerprint does not match the packet")
    if request["packet_content_fingerprint"] != manifest["packet_content_fingerprint"]:
        errors.append("decision packet_content_fingerprint does not match the result")
    result_fp = compute_result_fingerprint(manifest)
    if request["result_manifest_fingerprint"] != result_fp:
        errors.append("decision result_manifest_fingerprint does not match the supplied result")
    for field in (
        "plan_id", "plan_revision", "checkpoint_id", "checkpoint_revision", "step_id", "agent_id",
    ):
        if request[field] != packet[field] or request[field] != manifest[field]:
            errors.append(f"decision {field} does not match the packet/result binding")
    acknowledged = request["acknowledged_result_disclosures"]
    for field in ("missing_evidence", "limitations", "unresolved_questions"):
        if acknowledged[field] != list(manifest[field]):
            errors.append(
                f"acknowledged_result_disclosures.{field} must exactly match the result "
                f"manifest disclosures; disclosures are not rewritten into positive claims"
            )
    if acknowledged["disclosures_fingerprint"] != _disclosure_fingerprint(manifest):
        errors.append("acknowledged disclosures fingerprint does not match the result disclosures")
    if errors:
        raise ContractError("; ".join(errors))


def _record_fingerprint_body(record):
    return {
        "kind": record["kind"],
        "schema_version": record["schema_version"],
        "decision_id": record["decision_id"],
        "request": record["request"],
        "bindings": record["bindings"],
        "checked_outputs": record["checked_outputs"],
        "fresh_validation": record["fresh_validation"],
        "reported_limitations": record["reported_limitations"],
        "unresolved_issues": record["unresolved_issues"],
        "recorded_at": record["recorded_at"],
        "execution_authorized": record["execution_authorized"],
        "publication_authorized": record["publication_authorized"],
        "checkpoint_advanced": record["checkpoint_advanced"],
        "workflow_advanced": record["workflow_advanced"],
        "action_outcome_created": record["action_outcome_created"],
        "reconciliation_receipt_created": record["reconciliation_receipt_created"],
        "statements": record["statements"],
    }


def compute_decision_record_fingerprint(record):
    return fingerprint(_record_fingerprint_body(record))


def parse_decision_record(value):
    """Validate a persisted decision record structure and content fingerprint."""
    obj(value, "operator decision record", (
        "kind", "schema_version", "decision_id", "request", "bindings", "checked_outputs",
        "fresh_validation", "reported_limitations", "unresolved_issues", "recorded_at",
        "content_fingerprint", "execution_authorized", "publication_authorized",
        "checkpoint_advanced", "workflow_advanced", "action_outcome_created",
        "reconciliation_receipt_created", "statements",
    ))
    if value["kind"] != DECISION_RECORD_KIND:
        raise ContractError(f"decision record kind must be {DECISION_RECORD_KIND}")
    if value["schema_version"] != DECISION_RECORD_SCHEMA_VERSION:
        raise ContractError(
            f"decision record schema_version must be {DECISION_RECORD_SCHEMA_VERSION}"
        )
    request = parse_decision_request(
        value["request"],
        clock=lambda: timestamp(value["recorded_at"], "recorded_at"),
        require_review_time_policy=False,
    )
    if request["decision_id"] != ident(value["decision_id"], "decision_id"):
        raise ContractError("decision record decision_id does not match its request")
    for flag in (
        "execution_authorized", "publication_authorized", "checkpoint_advanced",
        "workflow_advanced", "action_outcome_created", "reconciliation_receipt_created",
    ):
        if value[flag] is not False:
            raise ContractError(f"decision record {flag} must be false")
    statements = obj(value["statements"], "statements", (
        "no_checkpoint_advanced", "no_workflow_advanced", "no_action_outcome_created",
        "no_reconciliation_receipt_created", "reviewer_is_supplied_assertion",
        "acceptance_is_not_structural_validation", "acceptance_is_not_task_completion",
        "no_publication_or_spending_authority",
    ))
    for key, expected in (
        ("no_checkpoint_advanced", True),
        ("no_workflow_advanced", True),
        ("no_action_outcome_created", True),
        ("no_reconciliation_receipt_created", True),
        ("reviewer_is_supplied_assertion", True),
        ("acceptance_is_not_structural_validation", True),
        ("acceptance_is_not_task_completion", True),
        ("no_publication_or_spending_authority", True),
    ):
        if statements[key] is not expected:
            raise ContractError(f"statements.{key} must be {expected}")
    record = {
        "kind": DECISION_RECORD_KIND,
        "schema_version": DECISION_RECORD_SCHEMA_VERSION,
        "decision_id": request["decision_id"],
        "request": request,
        "bindings": value["bindings"],
        "checked_outputs": value["checked_outputs"],
        "fresh_validation": value["fresh_validation"],
        "reported_limitations": list(value["reported_limitations"]),
        "unresolved_issues": list(value["unresolved_issues"]),
        "recorded_at": timestamp(value["recorded_at"], "recorded_at").strftime("%Y-%m-%dT%H:%M:%SZ"),
        "content_fingerprint": digest(value["content_fingerprint"], "content_fingerprint"),
        **{key: False for key in (
            "execution_authorized", "publication_authorized", "checkpoint_advanced",
            "workflow_advanced", "action_outcome_created", "reconciliation_receipt_created",
        )},
        "statements": {key: True for key in statements},
    }
    expected = compute_decision_record_fingerprint(record)
    if record["content_fingerprint"] != expected:
        raise ContractError(
            "decision record content_fingerprint does not match the meaningful record body; "
            "alteration invalidates the integrity check"
        )
    encoded = json.dumps(record, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_JSON:
        raise ContractError(f"decision record exceeds the {MAX_JSON}-byte JSON limit")
    return record


def _decision_filename(decision_id):
    decision_id = ident(decision_id, "decision_id")
    # Bounded single-segment name; relative_path rejects traversal.
    return relative_path(f"{decision_id}.json")


def _open_decision_dir(decision_dir):
    try:
        return _validated_dedicated_dir(decision_dir, "decision directory")
    except ContractError as error:
        raise DecisionPersistenceError(str(error)) from error


def _record_path(decision_dir, decision_id):
    directory = _open_decision_dir(decision_dir)
    name = _decision_filename(decision_id)
    if "/" in name:
        raise DecisionPersistenceError("decision filename must be a single path segment")
    target = directory / name
    if target.is_symlink():
        raise DecisionPersistenceError(
            "decision path must be a regular file target; symlinked decision files are rejected"
        )
    if target.exists() and target.resolve().parent != directory:
        raise DecisionPersistenceError("decision path escaped the decision directory")
    if target.parent != directory:
        raise DecisionPersistenceError("decision path escaped the decision directory")
    return directory, target


def _record_bytes(record, receipt=None):
    payload = record if receipt is None else {**record, _PERSISTENCE_KEY: receipt}
    return json.dumps(payload, sort_keys=True, allow_nan=False, indent=2).encode("utf-8") + b"\n"


def _valid_receipt(receipt):
    return (
        isinstance(receipt, dict)
        and receipt.keys() == {"temporary_name", "device", "inode"}
        and isinstance(receipt["temporary_name"], str)
        and _TEMP_NAME_RE.fullmatch(receipt["temporary_name"])
        and type(receipt["device"]) is int
        and type(receipt["inode"]) is int
    )


def _matching_persistence(content, record):
    """Return cleanup receipt when file bytes match the logical record, else None/{}.

    {} means an exact legacy/ordinary match with no receipt. A receipt dict means the
    bytes match the logical record plus that exact persistence receipt.
    """
    if content == _record_bytes(record):
        return {}
    try:
        stored = json.loads(content)
    except (ValueError, RecursionError):
        return None
    receipt = stored.get(_PERSISTENCE_KEY) if isinstance(stored, dict) else None
    if _valid_receipt(receipt) and content == _record_bytes(record, receipt):
        return receipt
    return None


def _inspect_decision_target(target):
    try:
        info = target.lstat()
    except FileNotFoundError:
        return None, None, None
    if target.is_symlink() or not stat.S_ISREG(info.st_mode):
        raise DecisionPersistenceError(
            "existing decision entry must be a regular non-symlink file"
        )
    try:
        data = target.read_bytes()
    except OSError as error:
        raise DecisionPersistenceError(f"cannot read existing decision record: {error}") from error
    if len(data) > MAX_JSON:
        raise DecisionPersistenceError("existing decision record exceeds the JSON size bound")
    try:
        stored = decode(data, "existing decision record")
    except ContractError as error:
        raise DecisionPersistenceError(f"existing decision record is invalid: {error}") from error
    if not isinstance(stored, dict):
        raise DecisionPersistenceError("existing decision record is invalid: not an object")
    receipt = stored.get(_PERSISTENCE_KEY)
    logical = {key: value for key, value in stored.items() if key != _PERSISTENCE_KEY}
    if receipt is not None and not _valid_receipt(receipt):
        raise DecisionPersistenceError("existing decision persistence receipt is invalid")
    try:
        record = parse_decision_record(logical)
    except ContractError as error:
        raise DecisionPersistenceError(f"existing decision record is invalid: {error}") from error
    matched = _matching_persistence(data, record)
    if matched is None:
        # Accept legacy files whose logical JSON round-trips through parse without a receipt.
        if receipt is None and data == (
            json.dumps(logical, sort_keys=True, allow_nan=False, indent=2).encode("utf-8") + b"\n"
        ):
            return record, info, {}
        raise DecisionPersistenceError("existing decision record bytes do not match the logical body")
    return record, info, matched

def _cleanup_pending(pending, success):
    try:
        pending.unlink()
    except OSError as error:
        return {
            "cleanup_status": "pending",
            "cleanup_warning": (
                f"Cannot remove {pending}: {error}. Resolve the cleanup error and retry "
                f"the identical decision request."
            ),
        }
    return {"cleanup_status": success}


def _reconcile_pending(target, existing, receipt):
    if existing.st_nlink != 2:
        reason = f"expected exactly two hard links, found {existing.st_nlink} hard links"
    elif not receipt:
        reason = "the existing record has no cleanup receipt"
    elif (receipt["device"], receipt["inode"]) != (existing.st_dev, existing.st_ino):
        reason = "the cleanup receipt does not identify the existing file"
    else:
        pending = target.with_name(receipt["temporary_name"])
        if pending.parent != target.parent:
            reason = "recorded temporary link escaped the decision directory"
        else:
            try:
                residual = pending.lstat()
            except OSError as error:
                reason = f"cannot inspect the recorded temporary link {pending}: {error}"
            else:
                if pending.is_symlink():
                    reason = f"the recorded temporary link {pending} is a symlink"
                elif (
                    stat.S_ISREG(residual.st_mode)
                    and residual.st_nlink == 2
                    and os.path.samestat(existing, residual)
                ):
                    return _cleanup_pending(pending, "reconciled")
                else:
                    reason = (
                        f"the recorded temporary link {pending} is not a regular hard link "
                        f"to this record"
                    )
    return {
        "cleanup_status": "blocked",
        "cleanup_warning": (
            f"Cleanup blocked for {target}: {reason}. Inspect the decision-directory links "
            f"before retrying."
        ),
    }


def _historical_result(stored, target, *, persistence, cleanup):
    decision = stored["request"]["decision"]
    result = {
        "status": "unchanged",
        "persistence": persistence,
        "cleanup_status": cleanup["cleanup_status"],
        "decision": stored,
        "decision_path": str(target),
        "decision_origin": "historical-existing",
        "newly_granted_acceptance": False,
        "current_applicability_claimed": False,
        "acceptance_granted": decision == "accept",
        "structural_validation_status": stored["fresh_validation"]["status"],
        "store_mutated": False,
        "checkpoint_advanced": False,
        "workflow_advanced": False,
        "action_outcome_created": False,
        "reconciliation_receipt_created": False,
        "directory_entries_added": [],
        **NO_AUTHORITY,
        "provenance": {
            "reviewer": "supplied-operator-assertion only; not authenticated human identity",
            "reviewed_at": "caller-asserted review time preserved from the historical record",
            "recorded_at": "historical runtime validation/save time; not rewritten on identical retry",
            "neither_timestamp_is_authenticated_real_world_execution_time": True,
            "historical_save_recovered": True,
            "not_current_applicability": True,
        },
    }
    if cleanup.get("cleanup_warning"):
        result["cleanup_warning"] = cleanup["cleanup_warning"]
    if decision != "accept":
        result["acceptance_granted"] = False
        result["result_described_as_accepted"] = False
    return result


def _write_decision_record(target, record):
    """Create an immutable decision file via temp write + same-directory hard link.

    Distinguishes final-record creation from later temporary cleanup failure. Identical
    retries may reconcile an implementation-created temporary hard link using the
    embedded persistence receipt; they never rewrite historical bytes or recorded_at.
    """
    try:
        existing_info = target.lstat()
    except FileNotFoundError:
        existing_info = None

    if existing_info is not None:
        if target.is_symlink() or not stat.S_ISREG(existing_info.st_mode):
            raise DecisionPersistenceError(
                "existing decision entry must be a regular non-symlink file"
            )
        try:
            content = target.read_bytes()
        except OSError as error:
            raise DecisionPersistenceError(f"cannot read existing decision record: {error}") from error
        receipt = _matching_persistence(content, record)
        if receipt is None:
            # Content mismatch: prefer identity conflict when the file is a normal single link.
            if existing_info.st_nlink != 1:
                raise DecisionPersistenceError(
                    "existing decision entry must be a regular single-link file when it does "
                    "not match the requested record"
                )
            raise DecisionConflict(
                f"different decision already exists for {record['decision_id']}; "
                f"historical record was not overwritten"
            )
        cleanup = (
            {"cleanup_status": "complete"}
            if existing_info.st_nlink == 1
            else _reconcile_pending(target, existing_info, receipt)
        )
        stored, _info, _receipt = _inspect_decision_target(target)
        return stored, "unchanged", cleanup

    pending = None
    try:
        with NamedTemporaryFile(
            dir=target.parent, prefix=".decision-", suffix=".tmp", delete=False,
        ) as file:
            pending = Path(file.name)
            identity = os.fstat(file.fileno())
            receipt = {
                "temporary_name": pending.name,
                "device": identity.st_dev,
                "inode": identity.st_ino,
            }
            file.write(_record_bytes(record, receipt))
            file.flush()
            os.fsync(file.fileno())
        os.link(pending, target)
    except DecisionConflict:
        raise
    except BaseException as error:
        if pending is not None:
            try:
                pending.unlink(missing_ok=True)
            except OSError as cleanup_error:
                error.add_note(f"also could not remove temporary file {pending}: {cleanup_error}")
        details = "; ".join((str(error), *getattr(error, "__notes__", ())))
        if isinstance(error, (DecisionPersistenceError, ContractError)):
            raise
        raise DecisionPersistenceError(f"cannot persist decision record: {details}") from error

    return record, "created", _cleanup_pending(pending, "complete")


def _build_record(*, request, packet, manifest, validation, recorded_at):
    checked_outputs = list(validation.get("checked_outputs") or [])
    limitations = list(manifest["limitations"]) + list(validation.get("limitations_of_validation") or [])
    unresolved = list(manifest["unresolved_questions"]) + list(manifest.get("missing_evidence") or [])
    if validation.get("validation_status") == "blocked":
        unresolved = unresolved + list(validation.get("blockers") or [])
    bindings = {
        "packet_id": packet["packet_id"],
        "packet_content_fingerprint": packet["content_fingerprint"],
        "result_manifest_fingerprint": compute_result_fingerprint(manifest),
        "domain_id": packet["domain_id"],
        "task_id": packet["task_id"],
        "plan_id": packet["plan_id"],
        "plan_revision": packet["plan_revision"],
        "checkpoint_id": packet["checkpoint_id"],
        "checkpoint_revision": packet["checkpoint_revision"],
        "step_id": packet["step_id"],
        "agent_id": packet["agent_id"],
    }
    validation_status = validation.get("validation_status") or validation.get("status")
    fresh_validation = {
        "status": validation_status,
        "observed_at": validation.get("observed_at") or recorded_at,
        "operator_decision": request["decision"],
        "accepted": request["decision"] == "accept" and validation_status == "structurally-validated",
        "provenance": (
            "fresh local validate_work_result against current input/output files at recording time; "
            "prior structurally-validated reports are not reused as acceptance authority"
        ),
        "report": {
            key: validation[key]
            for key in (
                "status", "validation_status", "reason", "blockers", "checked_outputs",
                "limitations_of_validation", "packet_id", "result_status",
                "missing_evidence_reported", "limitations_reported",
                "unresolved_questions_reported", "checkpoint_review_status",
            )
            if key in validation
        },
    }
    record = {
        "kind": DECISION_RECORD_KIND,
        "schema_version": DECISION_RECORD_SCHEMA_VERSION,
        "decision_id": request["decision_id"],
        "request": request,
        "bindings": bindings,
        "checked_outputs": checked_outputs,
        "fresh_validation": fresh_validation,
        "reported_limitations": limitations,
        "unresolved_issues": unresolved,
        "recorded_at": recorded_at,
        **{key: False for key in (
            "execution_authorized", "publication_authorized", "checkpoint_advanced",
            "workflow_advanced", "action_outcome_created", "reconciliation_receipt_created",
        )},
        "statements": {
            "no_checkpoint_advanced": True,
            "no_workflow_advanced": True,
            "no_action_outcome_created": True,
            "no_reconciliation_receipt_created": True,
            "reviewer_is_supplied_assertion": True,
            "acceptance_is_not_structural_validation": True,
            "acceptance_is_not_task_completion": True,
            "no_publication_or_spending_authority": True,
        },
    }
    record["content_fingerprint"] = compute_decision_record_fingerprint(record)
    return parse_decision_record(record)


def _run_fresh_validation(
    connection, *, packet, manifest, recipes, evidence_root, output_root, clock,
):
    try:
        result = validate_work_result(
            connection,
            packet=packet,
            result_manifest=manifest,
            recipes=recipes,
            evidence_root=evidence_root,
            output_root=output_root,
            clock=clock,
        )
        result = dict(result)
        result["observed_at"] = _iso(clock)
        return result
    except WorkBlocked as error:
        report = dict(error.report or {})
        report.setdefault("validation_status", "blocked")
        report.setdefault("status", "blocked")
        report["observed_at"] = _iso(clock)
        report["blocked_exception_message"] = str(error)
        return report


def _require_acceptance(validation, manifest, decision):
    if decision != "accept":
        return
    if validation.get("validation_status") != "structurally-validated":
        raise WorkBlocked(
            "acceptance requires a fresh structurally-validated produced result; "
            "prior validation success cannot bypass current checks",
            report={
                **validation,
                "decision": "accept",
                "acceptance_granted": False,
                "store_mutated": False,
                "decision_recorded": False,
                **NO_AUTHORITY,
            },
        )
    if manifest["result_status"] != "produced":
        raise WorkBlocked(
            "acceptance requires result_status produced",
            report={
                **validation,
                "decision": "accept",
                "acceptance_granted": False,
                "decision_recorded": False,
                **NO_AUTHORITY,
            },
        )
    if validation.get("status") != "structurally-validated":
        raise WorkBlocked(
            "acceptance blocked by fresh validation",
            report={**validation, "acceptance_granted": False, **NO_AUTHORITY},
        )


def record_work_decision(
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
    """Validate and persist one operator decision under an explicit decision directory.

    Acceptance requires a fresh structurally-validated produced result. Reject and
    request-changes may record a correctly bound blocked assessment without granting
    acceptance. Failed validation creates no record.

    Identical retries recover an existing historical save without requiring current
    evidence freshness or an in-window reviewed_at. Fresh applicability remains a
    separate review-work-decision concern.
    """
    if clock is None:
        clock = utc_now
    _assert_distinct_roots(
        evidence_root, output_root, decision_dir,
        labels=("evidence root", "output root", "decision directory"),
    )
    structural_request = parse_decision_request(
        request, clock=clock, require_review_time_policy=False,
    )
    packet = _as_packet(packet)
    manifest = parse_result_manifest(result_manifest)
    _assert_request_bindings(structural_request, packet, manifest)

    directory, target = _record_path(decision_dir, structural_request["decision_id"])
    before_names = {path.name for path in directory.iterdir()}

    existing_record = None
    existing_info = None
    existing_receipt = None
    try:
        existing_record, existing_info, existing_receipt = _inspect_decision_target(target)
    except DecisionPersistenceError:
        # Ambiguous or invalid existing entry: fall through only when absent.
        if target.exists() or target.is_symlink():
            raise

    if existing_record is not None:
        if existing_record["request"] == structural_request:
            cleanup = (
                {"cleanup_status": "complete"}
                if existing_info.st_nlink == 1
                else _reconcile_pending(target, existing_info, existing_receipt)
            )
            return _historical_result(
                existing_record, target, persistence="unchanged", cleanup=cleanup,
            )
        if existing_info.st_nlink != 1:
            raise DecisionPersistenceError(
                "existing decision entry must be a regular single-link file when it does "
                "not match the requested record"
            )
        raise DecisionConflict(
            f"different decision already exists for {structural_request['decision_id']}; "
            f"historical record was not overwritten"
        )

    parsed_request = parse_decision_request(
        request, clock=clock, require_review_time_policy=True,
    )

    validation = _run_fresh_validation(
        connection,
        packet=packet,
        manifest=manifest,
        recipes=recipes,
        evidence_root=evidence_root,
        output_root=output_root,
        clock=clock,
    )
    decision = parsed_request["decision"]
    _require_acceptance(validation, manifest, decision)

    recorded_at = _iso(clock)
    record = _build_record(
        request=parsed_request,
        packet=packet,
        manifest=manifest,
        validation=validation,
        recorded_at=recorded_at,
    )

    stored, persistence, cleanup = _write_decision_record(target, record)
    after_names = {path.name for path in directory.iterdir()}
    if persistence == "unchanged":
        return _historical_result(stored, target, persistence=persistence, cleanup=cleanup)

    result = {
        "status": "recorded",
        "persistence": persistence,
        "cleanup_status": cleanup["cleanup_status"],
        "decision": stored,
        "decision_path": str(target),
        "decision_origin": "created",
        "newly_granted_acceptance": decision == "accept",
        "current_applicability_claimed": False,
        "acceptance_granted": decision == "accept",
        "structural_validation_status": stored["fresh_validation"]["status"],
        "store_mutated": False,
        "checkpoint_advanced": False,
        "workflow_advanced": False,
        "action_outcome_created": False,
        "reconciliation_receipt_created": False,
        "directory_entries_added": sorted(after_names - before_names),
        **NO_AUTHORITY,
        "provenance": {
            "reviewer": "supplied-operator-assertion only; not authenticated human identity",
            "reviewed_at": "caller-asserted review time",
            "recorded_at": "runtime validation/save time under the injected or local clock",
            "neither_timestamp_is_authenticated_real_world_execution_time": True,
        },
    }
    if cleanup.get("cleanup_warning"):
        result["cleanup_warning"] = cleanup["cleanup_warning"]
    if decision != "accept":
        result["acceptance_granted"] = False
        result["newly_granted_acceptance"] = False
        result["result_described_as_accepted"] = False
    return result


def show_work_decision(*, decision_dir, decision_id):
    """Read-only retrieval of a saved decision. Does not claim current applicability."""
    _directory, target = _record_path(decision_dir, decision_id)
    if target.is_symlink():
        raise DecisionPersistenceError(
            "decision path must be a regular file target; symlinked decision files are rejected"
        )
    if not target.exists():
        raise DecisionPersistenceError(f"decision record not found: {decision_id}")
    record, _info, _receipt = _inspect_decision_target(target)
    if record is None:
        raise DecisionPersistenceError(f"decision record not found: {decision_id}")
    if record["decision_id"] != ident(decision_id, "decision_id"):
        raise ContractError("stored decision_id does not match the requested identity")
    return {
        "status": "historical",
        "decision": record,
        "current_applicability_claimed": False,
        "store_mutated": False,
        "checkpoint_advanced": False,
        "workflow_advanced": False,
        **NO_AUTHORITY,
        "provenance": {
            "retrieval": "read-only historical record validation",
            "not_current_applicability": True,
        },
    }


def review_work_decision(
    connection,
    *,
    decision_dir,
    decision_id,
    packet,
    result_manifest,
    recipes,
    evidence_root,
    output_root,
    clock=None,
):
    """Fresh applicability review of an existing decision against current evidence.

    Does not alter the historical record, authenticate the reviewer, or elevate
    rejection/request-changes into acceptance. Supersession/revocation is out of scope.
    """
    if clock is None:
        clock = utc_now
    _assert_distinct_roots(
        evidence_root, output_root, decision_dir,
        labels=("evidence root", "output root", "decision directory"),
    )
    historical = show_work_decision(decision_dir=decision_dir, decision_id=decision_id)
    record = historical["decision"]
    _directory, target = _record_path(decision_dir, decision_id)
    before_bytes = target.read_bytes()

    packet = _as_packet(packet)
    manifest = parse_result_manifest(result_manifest)
    reasons = []
    try:
        _assert_request_bindings(record["request"], packet, manifest)
    except ContractError as error:
        reasons.append(str(error))

    validation = None
    if not reasons:
        validation = _run_fresh_validation(
            connection,
            packet=packet,
            manifest=manifest,
            recipes=recipes,
            evidence_root=evidence_root,
            output_root=output_root,
            clock=clock,
        )

    decision = record["request"]["decision"]
    if reasons:
        status = "invalid"
    elif decision != "accept":
        status = "non-acceptance-preserved"
        reasons.append(
            f"historical decision is {decision}; fresh review does not turn it into acceptance "
            f"and does not advance workflow"
        )
        if validation and validation.get("validation_status") == "blocked":
            reasons.extend(validation.get("blockers") or [validation.get("reason", "blocked")])
    elif validation.get("validation_status") == "structurally-validated" and manifest["result_status"] == "produced":
        # Also require checked outputs still match what was bound at acceptance.
        prior = {
            (item["id"], item["path"], item["sha256"], item["revision"])
            for item in record["checked_outputs"]
        }
        current = {
            (item["id"], item["path"], item["sha256"], item["revision"])
            for item in validation.get("checked_outputs") or []
        }
        if prior != current:
            status = "stale"
            reasons.append("checked output identities/digests no longer match the accepted record")
        else:
            status = "applicable"
    else:
        status = "stale"
        reasons.extend(validation.get("blockers") or [validation.get("reason", "fresh validation blocked")])

    after_bytes = target.read_bytes()
    if before_bytes != after_bytes:
        raise DecisionPersistenceError("fresh review mutated the historical decision record")

    return {
        "status": status,
        "decision_id": record["decision_id"],
        "historical_decision": decision,
        "historical_record": record,
        "fresh_validation": validation,
        "reasons": reasons,
        "historical_record_unchanged": True,
        "supersession_or_revocation": "out of scope for this increment",
        "store_mutated": False,
        "checkpoint_advanced": False,
        "workflow_advanced": False,
        "action_outcome_created": False,
        "reconciliation_receipt_created": False,
        **NO_AUTHORITY,
        "provenance": {
            "review": "fresh local re-validation against current evidence; historical record not altered",
            "reviewer_authentication": False,
        },
    }


def load_decision_request(path):
    return load_json(path, "operator decision request")
