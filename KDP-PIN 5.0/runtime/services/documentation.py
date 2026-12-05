"""Local Documentation Agent contract and bounded documentation assessment.

DEFINITION participates in configuration fingerprints — do not alter casually.
Assessment inventories caller-supplied documents; it does not edit sources,
approve reviews, create acknowledgments, or mark tasks complete.
"""

from __future__ import annotations

from dataclasses import asdict
import json

from ..contracts import (
    ContractError, EvidenceRef, EvidenceRoot, MAX_JSON, NO_AUTHORITY,
    array, choices, digest, fingerprint, ident, keyed, obj, relative_path, refs,
    text, utc_now,
)

DEFINITION = {
    "id": "local.documentation",
    "contract_version": 1,
    "index": "Inventory domain documents with path, named owner, authoritative source, revision, and review status.",
    "evidence": "Reference the exact source revision and verification artifacts; mark missing or unverified evidence.",
    "change_impact": "Identify affected documents, owners, dependencies and claims; record required updates or a no-impact rationale.",
    "handoff": "Record sender, named recipient, scope, revision, evidence, requested action and acknowledgment; close only with evidence or report a blocker.",
    "scope": "Only authorized documentation in the bound domain, respecting file and technical ownership.",
    "restrictions": (
        "Do not change application behavior, architecture, credentials or other domains.",
        "Do not override technical owners, perform deployment or publication, or claim unverified execution.",
    ),
}

ASSESSMENT_SCHEMA_VERSION = 1
UNKNOWN = "unknown"
REVIEW_STATUSES = ("draft", "pending-review", "reviewed", "unknown")
RELATION_KINDS = ("depends-on", "supersedes", "related", "impacts")
MAX_FIELD = 512
MAX_STATEMENT = 1024
MAX_ASSESSMENT_JSON = MAX_JSON


def _unknown_or_text(value, field, limit=MAX_FIELD):
    if value == UNKNOWN:
        return UNKNOWN
    return text(value, field, limit)


def _parse_relationship(value, field, document_ids):
    obj(value, field, ("target_id", "kind"), ("reason",))
    target = ident(value["target_id"], f"{field}.target_id")
    if target not in document_ids:
        raise ContractError(f"{field}.target_id references unknown document {target}")
    kind = choices(value["kind"], f"{field}.kind", RELATION_KINDS)
    reason = None
    if "reason" in value:
        reason = text(value["reason"], f"{field}.reason", MAX_STATEMENT)
    return {"target_id": target, "kind": kind, "reason": reason, "provenance": "caller-supplied"}


def _parse_impact(value, field, document_ids):
    obj(value, field, ("document_id", "statement"), ("rationale_kind",))
    document_id = ident(value["document_id"], f"{field}.document_id")
    if document_id not in document_ids:
        raise ContractError(f"{field}.document_id references unknown document {document_id}")
    statement = text(value["statement"], f"{field}.statement", MAX_STATEMENT)
    rationale_kind = "declared-impact"
    if "rationale_kind" in value:
        rationale_kind = choices(
            value["rationale_kind"], f"{field}.rationale_kind",
            ("declared-impact", "no-impact-rationale"),
        )
    return {
        "document_id": document_id,
        "statement": statement,
        "rationale_kind": rationale_kind,
        "provenance": "caller-supplied assertion",
    }


def _parse_document(value, field, document_ids):
    obj(value, field, (
        "id", "path", "declared_revision", "expected_sha256", "owner",
        "authoritative_source", "review_status",
    ), ("relationships", "changed_document_ids", "impact_statements", "evidence"))
    doc_id = ident(value["id"], f"{field}.id")
    path = relative_path(value["path"])
    declared_revision = _unknown_or_text(value["declared_revision"], f"{field}.declared_revision", 128)
    expected = digest(value["expected_sha256"], f"{field}.expected_sha256")
    owner = _unknown_or_text(value["owner"], f"{field}.owner", 114)
    source = _unknown_or_text(value["authoritative_source"], f"{field}.authoritative_source", MAX_FIELD)
    review_status = choices(value["review_status"], f"{field}.review_status", REVIEW_STATUSES)
    relationships = [
        _parse_relationship(item, f"{field}.relationships", document_ids)
        for item in array(value.get("relationships", []), f"{field}.relationships")
    ]
    changed = []
    for item in array(value.get("changed_document_ids", []), f"{field}.changed_document_ids"):
        changed_id = ident(item, f"{field}.changed_document_ids")
        if changed_id not in document_ids:
            raise ContractError(f"{field}.changed_document_ids references unknown document {changed_id}")
        changed.append(changed_id)
    if len(set(changed)) != len(changed):
        raise ContractError(f"{field}.changed_document_ids contains duplicates")
    impacts = [
        _parse_impact(item, f"{field}.impact_statements", document_ids)
        for item in array(value.get("impact_statements", []), f"{field}.impact_statements")
    ]
    evidence = refs(value.get("evidence", []), f"{field}.evidence", EvidenceRef)
    return {
        "id": doc_id,
        "path": path,
        "declared_revision": declared_revision,
        "expected_sha256": expected,
        "owner": owner,
        "authoritative_source": source,
        "review_status": review_status,
        "relationships": relationships,
        "changed_document_ids": changed,
        "impact_statements": impacts,
        "evidence": [asdict(ref) for ref in evidence],
    }


def parse_documentation_request(request):
    """Strict versioned Documentation assessment request. Rejects malformed input."""
    obj(request, "documentation assessment request", (
        "schema_version", "domain_id", "plan_id", "plan_revision", "documents",
    ))
    if type(request["schema_version"]) is not int or request["schema_version"] != ASSESSMENT_SCHEMA_VERSION:
        raise ContractError("documentation assessment schema_version must be 1")
    domain_id = ident(request["domain_id"], "domain_id")
    plan_id = ident(request["plan_id"], "plan_id")
    if type(request["plan_revision"]) is not int or request["plan_revision"] < 1:
        raise ContractError("plan_revision must be a positive integer")
    raw_docs = array(request["documents"], "documents")
    if not raw_docs:
        raise ContractError("documents must contain at least one document")
    prelim = []
    for index, item in enumerate(raw_docs):
        if not isinstance(item, dict) or "id" not in item:
            raise ContractError(f"documents[{index}] must be an object with id")
        prelim.append(ident(item["id"], f"documents[{index}].id"))
    document_ids = set(keyed(prelim, lambda value: value, "documents").keys())
    documents = []
    for index, item in enumerate(raw_docs):
        documents.append(_parse_document(item, f"documents[{index}]", document_ids))
    keyed(documents, lambda doc: doc["id"], "documents")
    by_path = {}
    for doc in documents:
        prior = by_path.get(doc["path"])
        if prior is not None and prior["expected_sha256"] != doc["expected_sha256"]:
            raise ContractError(f"contradictory expected digests declared for path {doc['path']}")
        by_path[doc["path"]] = doc
    return {
        "schema_version": ASSESSMENT_SCHEMA_VERSION,
        "domain_id": domain_id,
        "plan_id": plan_id,
        "plan_revision": request["plan_revision"],
        "documents": documents,
    }


def _check_ref(root, ref_dict, *, kind):
    ref = EvidenceRef.parse(ref_dict, kind)
    try:
        root.check(ref, capture=False)
        return {
            "id": ref.id,
            "path": ref.path,
            "expected_sha256": ref.sha256,
            "check": "local-sha256-match",
            "accessible": True,
            "digest_match": True,
            "error": None,
        }
    except ContractError as error:
        message = str(error)
        missing = "No such file" in message or "cannot open" in message.lower() or "No such" in message
        digest_mismatch = "SHA-256 mismatch" in message
        return {
            "id": ref.id,
            "path": ref.path,
            "expected_sha256": ref.sha256,
            "check": "local-verification-failed",
            "accessible": not missing,
            "digest_match": False,
            "error": message,
            "gap_kind": "digest-mismatch" if digest_mismatch else ("missing-file" if missing else "verification-failed"),
        }


def _inspect_documents(documents, evidence_root):
    inventory = []
    gaps = []
    with EvidenceRoot(evidence_root) as root:
        for doc in documents:
            local = _check_ref(
                root,
                {"id": doc["id"], "path": doc["path"], "sha256": doc["expected_sha256"]},
                kind=f"document {doc['id']}",
            )
            evidence_checks = [
                _check_ref(root, item, kind=f"document {doc['id']} evidence")
                for item in doc["evidence"]
            ]
            declared = {
                "owner": doc["owner"],
                "authoritative_source": doc["authoritative_source"],
                "declared_revision": doc["declared_revision"],
                "review_status": doc["review_status"],
                "provenance": "caller-supplied assertions; not independently verified ownership or approval",
            }
            entry = {
                "id": doc["id"],
                "path": doc["path"],
                "declared": declared,
                "local_verification": local,
                "evidence_checks": evidence_checks,
                "relationships": doc["relationships"],
                "changed_document_ids": doc["changed_document_ids"],
                "impact_statements": doc["impact_statements"],
            }
            inventory.append(entry)
            if doc["owner"] == UNKNOWN:
                gaps.append({"document_id": doc["id"], "gap": "unknown-owner", "severity": "declared"})
            if doc["authoritative_source"] == UNKNOWN:
                gaps.append({"document_id": doc["id"], "gap": "unknown-authoritative-source", "severity": "declared"})
            if doc["declared_revision"] == UNKNOWN:
                gaps.append({"document_id": doc["id"], "gap": "unknown-revision", "severity": "declared"})
            if doc["review_status"] == UNKNOWN:
                gaps.append({"document_id": doc["id"], "gap": "unknown-review-status", "severity": "declared"})
            if not local["digest_match"]:
                gaps.append({
                    "document_id": doc["id"],
                    "gap": local.get("gap_kind", "verification-failed"),
                    "severity": "local-check",
                    "detail": local["error"],
                })
            for check in evidence_checks:
                if not check["digest_match"]:
                    gaps.append({
                        "document_id": doc["id"],
                        "evidence_id": check["id"],
                        "gap": check.get("gap_kind", "verification-failed"),
                        "severity": "local-check",
                        "detail": check["error"],
                    })
            if doc["review_status"] == "reviewed" and not doc["evidence"]:
                gaps.append({
                    "document_id": doc["id"],
                    "gap": "reviewed-without-supporting-evidence",
                    "severity": "declared",
                })
    return inventory, gaps


def _impact_coverage(documents):
    """Derive affected documents only from explicit declarations; never invent no-impact."""
    affected = []
    coverage_unknown = []
    for doc in documents:
        has_declared_impact = bool(doc["impact_statements"] or doc["changed_document_ids"] or doc["relationships"])
        if not has_declared_impact:
            coverage_unknown.append({
                "document_id": doc["id"],
                "change_impact_coverage": "unknown",
                "reason": (
                    "no relationships, changed_document_ids, or impact_statements were supplied; "
                    "an empty list is not a no-impact conclusion"
                ),
            })
            continue
        for relation in doc["relationships"]:
            affected.append({
                "source_document_id": doc["id"],
                "affected_document_id": relation["target_id"],
                "basis": "declared-relationship",
                "kind": relation["kind"],
                "reason": relation["reason"],
                "provenance": "caller-supplied",
            })
        for changed_id in doc["changed_document_ids"]:
            affected.append({
                "source_document_id": doc["id"],
                "affected_document_id": changed_id,
                "basis": "declared-changed-document",
                "kind": "changed",
                "reason": None,
                "provenance": "caller-supplied",
            })
        for impact in doc["impact_statements"]:
            affected.append({
                "source_document_id": doc["id"],
                "affected_document_id": impact["document_id"],
                "basis": impact["rationale_kind"],
                "kind": "impact-statement",
                "reason": impact["statement"],
                "provenance": "caller-supplied assertion",
            })
    return affected, coverage_unknown


def _follow_up(gaps, coverage_unknown, provisional_prerequisites):
    actions = []
    for gap in gaps:
        actions.append({
            "action": "resolve-documentation-gap",
            "document_id": gap.get("document_id"),
            "gap": gap["gap"],
            "severity": gap["severity"],
            "permission": False,
        })
    for item in coverage_unknown:
        actions.append({
            "action": "supply-change-impact-coverage-or-no-impact-rationale",
            "document_id": item["document_id"],
            "permission": False,
        })
    for step_id in provisional_prerequisites:
        actions.append({
            "action": "resolve-unfinished-prerequisite-before-treating-documentation-as-complete",
            "prerequisite_step_id": step_id,
            "permission": False,
        })
    return actions


def assess_documentation(connection, request, recipes, evidence_root, *, clock=utc_now):
    """Inventory explicitly listed documents against a saved Documentation-bound plan.

    Opens no write path. Does not edit documents, approve reviews, or complete tasks.
    """
    # Lazy import: services.DEFINITION must load before plan/store (circular via schema).
    from .binding import load_bound_plan_service

    parsed = parse_documentation_request(request)
    bound = load_bound_plan_service(
        connection,
        domain_id=parsed["domain_id"],
        plan_id=parsed["plan_id"],
        plan_revision=parsed["plan_revision"],
        recipes=recipes,
        role="documentation",
    )
    plan = bound["plan"]
    step = bound["step"]
    provisional_prerequisites = list(step.depends_on)
    provisional = bool(provisional_prerequisites)
    inventory, gaps = _inspect_documents(parsed["documents"], evidence_root)
    affected, coverage_unknown = _impact_coverage(parsed["documents"])
    follow_up = _follow_up(gaps, coverage_unknown, provisional_prerequisites)

    blocking_gaps = [
        gap for gap in gaps
        if gap["gap"] in {
            "missing-file", "digest-mismatch", "verification-failed",
            "reviewed-without-supporting-evidence",
        }
    ]
    required_unknown = [
        gap for gap in gaps
        if gap["gap"] in {
            "unknown-owner", "unknown-authoritative-source", "unknown-revision",
            "unknown-review-status",
        }
    ]
    blocked = bool(blocking_gaps or required_unknown or coverage_unknown)
    observed_at = clock().strftime("%Y-%m-%dT%H:%M:%SZ")
    assessment_id = fingerprint({
        "kind": "documentation-assessment",
        "schema_version": ASSESSMENT_SCHEMA_VERSION,
        "domain_id": parsed["domain_id"],
        "plan_id": parsed["plan_id"],
        "plan_revision": parsed["plan_revision"],
        "plan_sha256": plan.scope.plan_sha256,
        "observed_at": observed_at,
        "documents": [
            {"id": doc["id"], "path": doc["path"], "expected_sha256": doc["expected_sha256"]}
            for doc in parsed["documents"]
        ],
    })
    result = {
        "kind": "documentation-assessment",
        "assessment_id": assessment_id,
        "schema_version": ASSESSMENT_SCHEMA_VERSION,
        "status": "blocked" if blocked else ("provisional" if provisional else "complete-within-declared-scope"),
        "observation_time": observed_at,
        "domain_id": parsed["domain_id"],
        "plan_binding": {
            "plan_id": plan.scope.plan_id,
            "task_id": plan.scope.task_id,
            "plan_revision": parsed["plan_revision"],
            "pack_version": plan.scope.pack_version,
            "configuration_sha256": plan.scope.configuration_sha256,
            "plan_sha256": plan.scope.plan_sha256,
            "storage_record": bound["plan_record"],
        },
        "service": {
            "role": "documentation",
            "agent_id": bound["binding"]["agent_id"],
            "implementation": bound["binding"]["implementation"],
            "step_id": step.id,
            "domain_id": bound["binding"]["domain_id"],
        },
        "document_inventory": inventory,
        "missing_or_unknown": gaps,
        "affected_documents": affected,
        "change_impact_coverage": coverage_unknown,
        "required_follow_up": follow_up,
        "unresolved_prerequisites": provisional_prerequisites,
        "provisional": provisional,
        "execution_authorized": False,
        "publication_authorized": False,
        "provenance": {
            "assessment": (
                "deterministic local documentation inventory; not autonomous agent execution"
            ),
            "assessment_id": (
                "ephemeral observation digest for this invocation; not a durable deduplication key"
            ),
            "declared_fields": (
                "owner, authoritative_source, declared_revision, review_status, relationships, "
                "changed_document_ids, and impact_statements are caller-supplied assertions"
            ),
            "local_checks": (
                "accessibility and SHA-256 of explicitly listed document and evidence paths only; "
                "no recursive repository scan"
            ),
            "digest_match_limits": (
                "a digest match proves matching bytes, not correctness, approval, currency, "
                "or outside-world authority"
            ),
            "change_impact": (
                "affected documents are derived only from explicit declarations; "
                "missing coverage is unknown, never inferred no-impact"
            ),
            "store": "opened read-only; database and source documents were not modified",
            "not_performed": [
                "document edits",
                "substantive book content generation",
                "review approval",
                "acknowledgment creation",
                "task completion",
                "publication",
            ],
        },
        **NO_AUTHORITY,
    }
    encoded = json.dumps(result, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_ASSESSMENT_JSON:
        raise ContractError(
            f"documentation assessment exceeds the {MAX_ASSESSMENT_JSON}-byte JSON limit"
        )
    return result
