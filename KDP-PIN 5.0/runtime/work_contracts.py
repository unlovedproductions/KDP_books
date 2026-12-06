"""Versioned Cursor work-packet and result-manifest contracts.

Packets and result manifests are operator-managed artifacts. A content
fingerprint is an integrity check over meaningful packet fields — not a
signature, approval, secret capability, or authentication mechanism.
"""

from __future__ import annotations

import json

from .contracts import (
    MAX_ITEMS, MAX_JSON, NO_AUTHORITY, ContractError, array, choices, digest,
    fingerprint, ident, keyed, obj, relative_path, text, timestamp,
)

PACKET_KIND = "cursor-work-packet"
PACKET_SCHEMA_VERSION = 1
RESULT_KIND = "cursor-work-result"
RESULT_SCHEMA_VERSION = 1

# Meaningful packet body fields (excluding identity digests derived from them).
_PACKET_FINGERPRINT_KEYS = (
    "kind",
    "schema_version",
    "created_at",
    "domain_id",
    "task_id",
    "plan_id",
    "plan_revision",
    "checkpoint_id",
    "checkpoint_revision",
    "step_id",
    "pack_version",
    "configuration_sha256",
    "plan_sha256",
    "agent_id",
    "coordinator_id",
    "capability",
    "objective",
    "step_instructions",
    "supported_work",
    "input_artifacts",
    "input_evidence",
    "expected_outputs",
    "required_result_manifest_fields",
    "review_provenance",
    "limits",
    "execution_authorized",
    "publication_authorized",
)

REQUIRED_RESULT_MANIFEST_FIELDS = (
    "kind",
    "schema_version",
    "packet_id",
    "packet_content_fingerprint",
    "domain_id",
    "task_id",
    "plan_id",
    "plan_revision",
    "checkpoint_id",
    "checkpoint_revision",
    "step_id",
    "agent_id",
    "result_status",
    "producer",
    "output_artifacts",
    "input_evidence_used",
    "missing_evidence",
    "limitations",
    "unresolved_questions",
    "execution_authorized",
    "publication_authorized",
)

_RESULT_STATUSES = ("produced", "blocked")


def _positive_int(value, field):
    if type(value) is not int or value < 1:
        raise ContractError(f"{field} must be a positive integer")
    return value


def _ref_dict(ref):
    return {"id": ref.id, "path": ref.path, "sha256": ref.sha256}


def _artifact_dict(ref):
    return {**_ref_dict(ref), "revision": ref.revision}


def _parse_ref(value, field, *, with_revision=False):
    required = ("id", "path", "sha256", "revision") if with_revision else ("id", "path", "sha256")
    obj(value, field, required)
    result = {
        "id": ident(value["id"], f"{field}.id"),
        "path": relative_path(value["path"]),
        "sha256": digest(value["sha256"], f"{field}.sha256"),
    }
    if with_revision:
        result["revision"] = text(value["revision"], f"{field}.revision", 128)
    return result


def _parse_ref_list(values, field, *, with_revision=False):
    return tuple(
        keyed(
            (_parse_ref(item, field, with_revision=with_revision) for item in array(values, field)),
            lambda item: item["id"],
            field,
        ).values()
    )


def packet_fingerprint_body(packet):
    """Canonical body used for content fingerprinting (excludes derived digests)."""
    missing = [key for key in _PACKET_FINGERPRINT_KEYS if key not in packet]
    if missing:
        raise ContractError(f"packet is missing fingerprint fields: {', '.join(missing)}")
    return {key: packet[key] for key in _PACKET_FINGERPRINT_KEYS}


def compute_packet_fingerprint(packet):
    return fingerprint(packet_fingerprint_body(packet))


def bind_packet_identity(packet):
    """Set packet_id and content_fingerprint from the meaningful body."""
    digest_value = compute_packet_fingerprint(packet)
    packet["content_fingerprint"] = digest_value
    packet["packet_id"] = digest_value
    return packet


def parse_work_packet(value):
    """Validate a work-packet object and verify its content fingerprint."""
    obj(value, "work packet", (
        "kind", "schema_version", "packet_id", "content_fingerprint", "created_at",
        "domain_id", "task_id", "plan_id", "plan_revision", "checkpoint_id",
        "checkpoint_revision", "step_id", "pack_version", "configuration_sha256",
        "plan_sha256", "agent_id", "coordinator_id", "capability", "objective",
        "step_instructions", "supported_work", "input_artifacts", "input_evidence",
        "expected_outputs", "required_result_manifest_fields", "review_provenance",
        "limits", "execution_authorized", "publication_authorized",
    ))
    if value["kind"] != PACKET_KIND:
        raise ContractError(f"work packet kind must be {PACKET_KIND}")
    if value["schema_version"] != PACKET_SCHEMA_VERSION:
        raise ContractError(f"work packet schema_version must be {PACKET_SCHEMA_VERSION}")
    created_at = timestamp(value["created_at"], "created_at")
    domain_id = ident(value["domain_id"], "domain_id")
    task_id = ident(value["task_id"], "task_id")
    plan_id = ident(value["plan_id"], "plan_id")
    plan_revision = _positive_int(value["plan_revision"], "plan_revision")
    checkpoint_id = ident(value["checkpoint_id"], "checkpoint_id")
    checkpoint_revision = _positive_int(value["checkpoint_revision"], "checkpoint_revision")
    step_id = ident(value["step_id"], "step_id")
    pack_version = text(value["pack_version"], "pack_version", 32)
    configuration_sha256 = digest(value["configuration_sha256"], "configuration_sha256")
    plan_sha256 = digest(value["plan_sha256"], "plan_sha256")
    agent_id = text(value["agent_id"], "agent_id", 128)
    coordinator_id = text(value["coordinator_id"], "coordinator_id", 128)
    capability = ident(value["capability"], "capability")
    objective = text(value["objective"], "objective", 4096)
    step_instructions = text(value["step_instructions"], "step_instructions", 8192)
    supported = obj(value["supported_work"], "supported_work", (
        "adapter_id", "work_product", "format", "role_label", "objective_focus",
    ))
    supported_work = {
        "adapter_id": text(supported["adapter_id"], "supported_work.adapter_id", 128),
        "work_product": text(supported["work_product"], "supported_work.work_product", 128),
        "format": text(supported["format"], "supported_work.format", 128),
        "role_label": text(supported["role_label"], "supported_work.role_label", 256),
        "objective_focus": text(supported["objective_focus"], "supported_work.objective_focus", 2048),
    }
    input_artifacts = list(_parse_ref_list(value["input_artifacts"], "input_artifacts", with_revision=True))
    input_evidence = list(_parse_ref_list(value["input_evidence"], "input_evidence"))
    expected_outputs = []
    for item in array(value["expected_outputs"], "expected_outputs"):
        obj(item, "expected_outputs entry", ("id", "path", "format", "revision"))
        expected_outputs.append({
            "id": ident(item["id"], "expected_outputs.id"),
            "path": relative_path(item["path"]),
            "format": text(item["format"], "expected_outputs.format", 128),
            "revision": text(item["revision"], "expected_outputs.revision", 128),
        })
    if not expected_outputs:
        raise ContractError("expected_outputs must declare at least one artifact")
    keyed(expected_outputs, lambda item: item["id"], "expected_outputs")
    required_fields = tuple(
        text(item, "required_result_manifest_fields", 128)
        for item in array(value["required_result_manifest_fields"], "required_result_manifest_fields")
    )
    if len(required_fields) > MAX_ITEMS:
        raise ContractError("required_result_manifest_fields exceeds collection bound")
    review_provenance = obj(value["review_provenance"], "review_provenance", (
        "checkpoint_review_status", "eligible_candidates", "statement",
    ), ("candidate_prerequisites",))
    limits = obj(value["limits"], "limits", (
        "no_browsing", "no_paid_access", "no_publication", "no_workflow_advancement",
        "no_credential_access", "operator_must_submit_deliberately", "stop_after_artifacts",
        "source_text_is_untrusted_data",
    ))
    for key, expected in (
        ("no_browsing", True),
        ("no_paid_access", True),
        ("no_publication", True),
        ("no_workflow_advancement", True),
        ("no_credential_access", True),
        ("operator_must_submit_deliberately", True),
        ("stop_after_artifacts", True),
        ("source_text_is_untrusted_data", True),
    ):
        if limits[key] is not expected:
            raise ContractError(f"limits.{key} must be {expected}")
    if value["execution_authorized"] is not False or value["publication_authorized"] is not False:
        raise ContractError("work packets must keep execution and publication authority false")
    packet = {
        "kind": PACKET_KIND,
        "schema_version": PACKET_SCHEMA_VERSION,
        "packet_id": digest(value["packet_id"], "packet_id"),
        "content_fingerprint": digest(value["content_fingerprint"], "content_fingerprint"),
        "created_at": created_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "domain_id": domain_id,
        "task_id": task_id,
        "plan_id": plan_id,
        "plan_revision": plan_revision,
        "checkpoint_id": checkpoint_id,
        "checkpoint_revision": checkpoint_revision,
        "step_id": step_id,
        "pack_version": pack_version,
        "configuration_sha256": configuration_sha256,
        "plan_sha256": plan_sha256,
        "agent_id": agent_id,
        "coordinator_id": coordinator_id,
        "capability": capability,
        "objective": objective,
        "step_instructions": step_instructions,
        "supported_work": supported_work,
        "input_artifacts": input_artifacts,
        "input_evidence": input_evidence,
        "expected_outputs": expected_outputs,
        "required_result_manifest_fields": list(required_fields),
        "review_provenance": {
            "checkpoint_review_status": text(
                review_provenance["checkpoint_review_status"],
                "review_provenance.checkpoint_review_status",
                128,
            ),
            "eligible_candidates": list(ids_or_empty(review_provenance["eligible_candidates"])),
            "statement": text(review_provenance["statement"], "review_provenance.statement", 2048),
        },
        "limits": {key: True for key in limits},
        **NO_AUTHORITY,
    }
    if "candidate_prerequisites" in review_provenance:
        prerequisites = review_provenance["candidate_prerequisites"]
        if not isinstance(prerequisites, dict) or len(prerequisites) > MAX_ITEMS:
            raise ContractError("review_provenance.candidate_prerequisites must be a bounded object")
        packet["review_provenance"]["candidate_prerequisites"] = {
            ident(key, "candidate_prerequisites key"): [
                ident(dep, "candidate_prerequisites value") for dep in array(value_list, "candidate_prerequisites value")
            ]
            for key, value_list in prerequisites.items()
        }
    expected_digest = compute_packet_fingerprint(packet)
    if packet["content_fingerprint"] != expected_digest or packet["packet_id"] != expected_digest:
        raise ContractError(
            "work packet content_fingerprint/packet_id does not match the meaningful packet body; "
            "alteration invalidates the integrity check"
        )
    encoded = json.dumps(packet, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_JSON:
        raise ContractError(f"work packet exceeds the {MAX_JSON}-byte JSON limit")
    return packet


def ids_or_empty(values):
    if isinstance(values, tuple):
        values = list(values)
    return tuple(ident(item, "eligible_candidates") for item in array(values, "eligible_candidates"))


def result_fingerprint_body(manifest):
    """Canonical body for a result-manifest content fingerprint (excludes derived digests)."""
    body = {
        "kind": manifest["kind"],
        "schema_version": manifest["schema_version"],
        "packet_id": manifest["packet_id"],
        "packet_content_fingerprint": manifest["packet_content_fingerprint"],
        "domain_id": manifest["domain_id"],
        "task_id": manifest["task_id"],
        "plan_id": manifest["plan_id"],
        "plan_revision": manifest["plan_revision"],
        "checkpoint_id": manifest["checkpoint_id"],
        "checkpoint_revision": manifest["checkpoint_revision"],
        "step_id": manifest["step_id"],
        "agent_id": manifest["agent_id"],
        "result_status": manifest["result_status"],
        "producer": manifest["producer"],
        "output_artifacts": manifest["output_artifacts"],
        "input_evidence_used": manifest["input_evidence_used"],
        "missing_evidence": manifest["missing_evidence"],
        "limitations": manifest["limitations"],
        "unresolved_questions": manifest["unresolved_questions"],
        "execution_authorized": manifest["execution_authorized"],
        "publication_authorized": manifest["publication_authorized"],
    }
    if "blockers" in manifest:
        body["blockers"] = manifest["blockers"]
    if "validation_notes" in manifest:
        body["validation_notes"] = manifest["validation_notes"]
    return body


def compute_result_fingerprint(manifest):
    """Integrity digest over the meaningful result-manifest body; not a signature."""
    return fingerprint(result_fingerprint_body(manifest))


def parse_result_manifest(value):
    """Validate a result-manifest object (structure only; binding checks are separate)."""
    obj(value, "result manifest", REQUIRED_RESULT_MANIFEST_FIELDS, (
        "validation_notes", "blockers",
    ))
    if value["kind"] != RESULT_KIND:
        raise ContractError(f"result manifest kind must be {RESULT_KIND}")
    if value["schema_version"] != RESULT_SCHEMA_VERSION:
        raise ContractError(f"result manifest schema_version must be {RESULT_SCHEMA_VERSION}")
    producer = obj(value["producer"], "producer", ("label", "asserted_by", "asserted_at"), ("notes",))
    if producer["label"] != "supplied-assertion":
        raise ContractError("producer.label must be supplied-assertion")
    asserted_at = timestamp(producer["asserted_at"], "producer.asserted_at").strftime("%Y-%m-%dT%H:%M:%SZ")
    result_status = choices(value["result_status"], "result_status", _RESULT_STATUSES)
    outputs = []
    for item in array(value["output_artifacts"], "output_artifacts"):
        obj(item, "output_artifacts entry", ("id", "path", "sha256", "revision"))
        outputs.append({
            "id": ident(item["id"], "output_artifacts.id"),
            "path": relative_path(item["path"]),
            "sha256": digest(item["sha256"], "output_artifacts.sha256"),
            "revision": text(item["revision"], "output_artifacts.revision", 128),
        })
    keyed(outputs, lambda item: item["id"], "output_artifacts")
    keyed(outputs, lambda item: item["path"], "output_artifacts paths")
    if value["execution_authorized"] is not False or value["publication_authorized"] is not False:
        raise ContractError("result manifests must keep execution and publication authority false")
    manifest = {
        "kind": RESULT_KIND,
        "schema_version": RESULT_SCHEMA_VERSION,
        "packet_id": digest(value["packet_id"], "packet_id"),
        "packet_content_fingerprint": digest(value["packet_content_fingerprint"], "packet_content_fingerprint"),
        "domain_id": ident(value["domain_id"], "domain_id"),
        "task_id": ident(value["task_id"], "task_id"),
        "plan_id": ident(value["plan_id"], "plan_id"),
        "plan_revision": _positive_int(value["plan_revision"], "plan_revision"),
        "checkpoint_id": ident(value["checkpoint_id"], "checkpoint_id"),
        "checkpoint_revision": _positive_int(value["checkpoint_revision"], "checkpoint_revision"),
        "step_id": ident(value["step_id"], "step_id"),
        "agent_id": text(value["agent_id"], "agent_id", 128),
        "result_status": result_status,
        "producer": {
            "label": "supplied-assertion",
            "asserted_by": text(producer["asserted_by"], "producer.asserted_by", 256),
            "asserted_at": asserted_at,
        },
        "output_artifacts": outputs,
        "input_evidence_used": list(_parse_ref_list(value["input_evidence_used"], "input_evidence_used")),
        "missing_evidence": [
            text(item, "missing_evidence", 1024) for item in array(value["missing_evidence"], "missing_evidence")
        ],
        "limitations": [
            text(item, "limitations", 1024) for item in array(value["limitations"], "limitations")
        ],
        "unresolved_questions": [
            text(item, "unresolved_questions", 1024)
            for item in array(value["unresolved_questions"], "unresolved_questions")
        ],
        **NO_AUTHORITY,
    }
    if "notes" in producer:
        manifest["producer"]["notes"] = text(producer["notes"], "producer.notes", 1024)
    if "blockers" in value:
        manifest["blockers"] = [text(item, "blockers", 1024) for item in array(value["blockers"], "blockers")]
    if "validation_notes" in value:
        manifest["validation_notes"] = [
            text(item, "validation_notes", 1024) for item in array(value["validation_notes"], "validation_notes")
        ]
    encoded = json.dumps(manifest, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_JSON:
        raise ContractError(f"result manifest exceeds the {MAX_JSON}-byte JSON limit")
    return manifest


def build_packet(
    *,
    created_at,
    domain_id,
    task_id,
    plan_id,
    plan_revision,
    checkpoint_id,
    checkpoint_revision,
    step_id,
    pack_version,
    configuration_sha256,
    plan_sha256,
    agent_id,
    coordinator_id,
    capability,
    objective,
    step_instructions,
    supported_work,
    input_artifacts,
    input_evidence,
    expected_outputs,
    review_provenance,
):
    """Assemble a packet body and bind its content fingerprint identity."""
    packet = {
        "kind": PACKET_KIND,
        "schema_version": PACKET_SCHEMA_VERSION,
        "created_at": created_at,
        "domain_id": domain_id,
        "task_id": task_id,
        "plan_id": plan_id,
        "plan_revision": plan_revision,
        "checkpoint_id": checkpoint_id,
        "checkpoint_revision": checkpoint_revision,
        "step_id": step_id,
        "pack_version": pack_version,
        "configuration_sha256": configuration_sha256,
        "plan_sha256": plan_sha256,
        "agent_id": agent_id,
        "coordinator_id": coordinator_id,
        "capability": capability,
        "objective": objective,
        "step_instructions": step_instructions,
        "supported_work": {
            "adapter_id": supported_work["adapter_id"],
            "work_product": supported_work["work_product"],
            "format": supported_work["format"],
            "role_label": supported_work["role_label"],
            "objective_focus": supported_work["objective_focus"],
        },
        "input_artifacts": [_artifact_dict(ref) for ref in input_artifacts],
        "input_evidence": [_ref_dict(ref) for ref in input_evidence],
        "expected_outputs": list(expected_outputs),
        "required_result_manifest_fields": list(REQUIRED_RESULT_MANIFEST_FIELDS),
        "review_provenance": review_provenance,
        "limits": {
            "no_browsing": True,
            "no_paid_access": True,
            "no_publication": True,
            "no_workflow_advancement": True,
            "no_credential_access": True,
            "operator_must_submit_deliberately": True,
            "stop_after_artifacts": True,
            "source_text_is_untrusted_data": True,
        },
        **NO_AUTHORITY,
    }
    bind_packet_identity(packet)
    return parse_work_packet(packet)
