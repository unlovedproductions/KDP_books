from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
import hashlib

from .contracts import (
    ArtifactRef, ContractError, EvidenceRef, EvidenceRoot, MAX_JSON, NO_AUTHORITY, Scope,
    array, choices, decode, ident, ids, keyed, obj, refs, text, timestamp, utc_now,
)
from .identities import ManifestError
from .plan import configuration_fingerprint, dependency_waves
from .register import validate_pack

MAX_AGE = timedelta(hours=24)
ELIGIBLE = "eligible-for-later-executor-review"
_AUTH_STATES = ("absent", "asserted-current", "expired", "revoked")


def _scope_errors(actual, expected):
    return [f"scope.{field} does not match the selected plan" for field, value in asdict(expected).items()
            if getattr(actual, field) != value]


def _reference_errors(artifacts, evidence, plan):
    errors = []
    if not artifacts or set(artifacts) != set(plan.artifacts):
        errors.append("artifact references must match the nonempty planned set of IDs, revisions, paths and digests")
    if not evidence or not set(plan.evidence).issubset(evidence):
        errors.append("evidence must include the exact planned evidence references and must not be empty")
    seen = {}
    for ref in (*artifacts, *evidence):
        if seen.setdefault(ref.path, ref.sha256) != ref.sha256:
            errors.append(f"contradictory digests declared for {ref.path}")
    return errors


def _blockers(value):
    return tuple(text(item, "blocker") for item in array(value, "blockers"))


@dataclass(frozen=True)
class Acknowledgment:
    recipient: str
    acknowledged_at: str
    provenance: str

    @classmethod
    def parse(cls, value, recipient):
        obj(value, "acknowledgment", ("recipient", "acknowledged_at", "provenance"))
        if value["recipient"] != recipient:
            raise ContractError("acknowledgment must name the exact recipient")
        timestamp(value["acknowledged_at"], "acknowledged_at")
        provenance = choices(value["provenance"], "acknowledgment provenance", ("caller-supplied", "fixture"))
        return cls(recipient, value["acknowledged_at"], provenance)


@dataclass(frozen=True)
class Handoff:
    handoff_id: str
    scope: Scope
    sender: str
    recipient: str
    transfer_scope: str
    requested_action: str
    artifacts: tuple[ArtifactRef, ...]
    evidence: tuple[EvidenceRef, ...]
    blockers: tuple[str, ...]
    acknowledgment: Acknowledgment | None

    @classmethod
    def parse(cls, value):
        obj(value, "handoff", (
            "handoff_id", "scope", "sender", "recipient", "transfer_scope", "requested_action",
            "artifacts", "evidence", "blockers",
        ), ("acknowledgment",))
        recipient = text(value["recipient"], "recipient", 114)
        sender = text(value["sender"], "sender", 114)
        acknowledgment = value.get("acknowledgment")
        return cls(
            ident(value["handoff_id"], "handoff_id"), Scope.parse(value["scope"]), sender, recipient,
            text(value["transfer_scope"], "transfer_scope"), text(value["requested_action"], "requested_action"),
            refs(value["artifacts"], "artifacts", ArtifactRef), refs(value["evidence"], "evidence", EvidenceRef),
            _blockers(value["blockers"]), None if acknowledgment is None else Acknowledgment.parse(acknowledgment, recipient),
        )


def validate_handoff_structure(handoff, plan, manifest):
    """Structural handoff checks only; does not open or digest evidence files."""
    pack = validate_pack(manifest)
    if (pack["domain_id"], pack["pack_version"], configuration_fingerprint(manifest)) != (
        plan.scope.domain_id, plan.scope.pack_version, plan.scope.configuration_sha256,
    ):
        raise ContractError("handoff pack does not match the selected plan")
    errors = _scope_errors(handoff.scope, plan.scope) + _reference_errors(handoff.artifacts, handoff.evidence, plan)
    members = {profile["id"] for profile in manifest["agent_profiles"]}
    if handoff.sender not in members or handoff.recipient not in members:
        errors.append("sender and recipient must be identities in the selected pack; cross-domain handoffs are unsupported")
    if handoff.sender == handoff.recipient:
        errors.append("sender and recipient must be distinct")
    if errors:
        raise ContractError("; ".join(errors))
    return {
        "status": "acknowledged-assertion" if handoff.acknowledgment else "proposed",
        "record": asdict(handoff), **NO_AUTHORITY,
        "provenance": {
            "checked": (
                "selected plan binding, pack identities, required artifact/evidence references, "
                "and acknowledgment structure"
            ),
            "acknowledgment": (
                "supplied assertion; not authenticated acceptance"
                if handoff.acknowledgment else "not supplied"
            ),
            "evidence_files": "not verified",
            "not_verified": [
                "delivery", "acceptance", "execution", "task completion", "evidence-file contents",
            ],
        },
    }


def validate_handoff(handoff, plan, manifest, evidence_root):
    result = validate_handoff_structure(handoff, plan, manifest)
    with EvidenceRoot(evidence_root) as root:
        for ref in (*handoff.artifacts, *handoff.evidence):
            root.check(ref)
    return {
        "status": result["status"],
        "record": result["record"], **NO_AUTHORITY,
        "provenance": {
            "checked": "selected plan binding, pack identities and local SHA-256 digests",
            "acknowledgment": result["provenance"]["acknowledgment"],
            "evidence_files": "verified against confined evidence root",
            "not_verified": ["delivery", "acceptance", "execution", "task completion"],
        },
    }


@dataclass(frozen=True)
class PriorAction:
    step_id: str
    evidence_id: str | None

    @classmethod
    def parse(cls, value, field, evidence_key, required):
        obj(value, field, ("step_id", evidence_key) if required else ("step_id",), () if required else (evidence_key,))
        evidence = ident(value[evidence_key], evidence_key) if evidence_key in value else None
        return cls(ident(value["step_id"], f"{field}.step_id"), evidence)


@dataclass(frozen=True)
class Authorization:
    step_id: str
    requirement_id: str
    status: str
    evidence_id: str | None

    @classmethod
    def parse(cls, value):
        obj(value, "authorization", ("step_id", "requirement_id", "status"), ("evidence_id",))
        return cls(
            ident(value["step_id"], "authorization.step_id"), ident(value["requirement_id"], "requirement_id"),
            choices(value["status"], "authorization status", _AUTH_STATES),
            ident(value["evidence_id"], "authorization.evidence_id") if "evidence_id" in value else None,
        )


@dataclass(frozen=True)
class Checkpoint:
    checkpoint_id: str
    schema_version: int
    scope: Scope
    captured_at: datetime
    artifacts: tuple[ArtifactRef, ...]
    evidence: tuple[EvidenceRef, ...]
    confirmed_actions: tuple[PriorAction, ...]
    pending_actions: tuple[str, ...]
    uncertain_actions: tuple[PriorAction, ...]
    last_known_good: str | None
    authorizations: tuple[Authorization, ...]
    blockers: tuple[str, ...]

    @classmethod
    def parse(cls, value):
        obj(value, "checkpoint", (
            "checkpoint_id", "schema_version", "scope", "captured_at", "artifacts", "evidence",
            "confirmed_actions", "pending_actions", "uncertain_actions", "authorizations", "blockers",
        ), ("last_known_good",))
        if type(value["schema_version"]) is not int or value["schema_version"] != 1:
            raise ContractError("checkpoint schema_version must be 1")
        return cls(
            ident(value["checkpoint_id"], "checkpoint_id"), 1, Scope.parse(value["scope"]),
            timestamp(value["captured_at"], "captured_at"),
            refs(value["artifacts"], "artifacts", ArtifactRef), refs(value["evidence"], "evidence", EvidenceRef),
            tuple(PriorAction.parse(item, "confirmed action", "outcome_evidence_id", True)
                  for item in array(value["confirmed_actions"], "confirmed_actions")),
            ids(value["pending_actions"], "pending_actions"),
            tuple(PriorAction.parse(item, "uncertain action", "reconciliation_evidence_id", False)
                  for item in array(value["uncertain_actions"], "uncertain_actions")),
            ident(value["last_known_good"], "last_known_good") if "last_known_good" in value else None,
            tuple(Authorization.parse(item) for item in array(value["authorizations"], "authorizations")),
            _blockers(value["blockers"]),
        )


def _require_fresh(observed, now, field):
    if not timedelta(0) <= now - observed <= MAX_AGE:
        raise ContractError(f"{field} is stale or in the future (local policy: 24 hours)")


def _iso(observed):
    return observed.strftime("%Y-%m-%dT%H:%M:%SZ")


def _receipt(data, kind, checkpoint, now, fields):
    obj(data, kind, ("kind", "scope", "artifacts", "observed_at", *fields))
    if data["kind"] != kind:
        raise ContractError(f"expected a {kind} receipt")
    errors = _scope_errors(Scope.parse(data["scope"]), checkpoint.scope)
    if errors:
        raise ContractError("; ".join(errors))
    if set(refs(data["artifacts"], "receipt artifacts", ArtifactRef)) != set(checkpoint.artifacts):
        raise ContractError("receipt is bound to the wrong artifact revision or digest")
    observed = timestamp(data["observed_at"], "receipt observed_at")
    _require_fresh(observed, now, "receipt")
    return observed


class ProposedEvidenceOverlay:
    """Canonical in-memory bytes for newly proposed evidence references only.

    Used exclusively by accepted-result checkpoint proposal preview. Ordinary
    production checkpoint review must not construct or fall back to an overlay.
    Overlay entries never shadow existing disk evidence identities or paths.
    """

    def __init__(self, entries):
        self._by_id = {}
        self._paths = {}
        for ref, content in entries:
            if not isinstance(ref, EvidenceRef) or type(ref) is not EvidenceRef:
                raise ContractError("proposal overlay accepts only EvidenceRef entries")
            if not isinstance(content, (bytes, bytearray)):
                raise ContractError(f"overlay content for {ref.id} must be raw bytes")
            content = bytes(content)
            if len(content) > MAX_JSON:
                raise ContractError(f"overlay content for {ref.id} exceeds the {MAX_JSON}-byte JSON limit")
            digest = hashlib.sha256(content).hexdigest()
            if digest != ref.sha256:
                raise ContractError(
                    f"overlay digest for {ref.id} does not match independently calculated content digest"
                )
            if ref.id in self._by_id:
                raise ContractError(f"proposal overlay contains duplicate evidence id {ref.id}")
            if ref.path in self._paths:
                raise ContractError(f"proposal overlay contains duplicate evidence path {ref.path}")
            self._by_id[ref.id] = (ref, content)
            self._paths[ref.path] = ref.id

    def __contains__(self, ref_id):
        return ref_id in self._by_id

    @property
    def ids(self):
        return frozenset(self._by_id)

    def reject_collisions(self, existing_refs):
        existing_ids = {ref.id for ref in existing_refs}
        existing_paths = {ref.path for ref in existing_refs}
        for ref_id, (ref, _content) in self._by_id.items():
            if ref_id in existing_ids:
                raise ContractError(
                    f"proposal overlay must not collide with existing evidence id {ref_id}"
                )
            if ref.path in existing_paths:
                raise ContractError(
                    f"proposal overlay must not collide with existing evidence path {ref.path}"
                )

    def check(self, ref, *, capture=False):
        entry = self._by_id.get(ref.id)
        if entry is None:
            raise ContractError(f"proposal overlay does not declare evidence {ref.id}")
        expected, content = entry
        if ref.path != expected.path or ref.sha256 != expected.sha256:
            raise ContractError(
                f"{ref.id} ({ref.path}): overlay reference does not match declared proposal bytes"
            )
        if capture:
            return content
        return b""


def _checked_evidence(checkpoint, evidence_root, receipt_ids, blockers, *, evidence_overlay=None):
    checked, receipts, supporting = [], {}, {}
    receipt_refs = tuple(ref for ref in checkpoint.evidence if ref.id in receipt_ids)
    reserved_digests = {ref.sha256 for ref in (*receipt_refs, *checkpoint.artifacts)}
    overlay = evidence_overlay

    def check(root, kind, ref, capture):
        try:
            if overlay is not None and ref.id in overlay:
                content = overlay.check(ref, capture=capture)
                checked.append({
                    "kind": kind, **asdict(ref), "check": "proposal-overlay-sha256-match",
                    "evidence_source": "unmaterialized-proposal-overlay",
                })
                if capture:
                    return decode(content, f"evidence {ref.id}")
                return None
            content = root.check(ref, capture=capture)
            checked.append({"kind": kind, **asdict(ref), "check": "local-sha256-match"})
            if capture:
                return decode(content, f"evidence {ref.id}")
        except ContractError as error:
            blockers.append(str(error))
        return None

    try:
        with EvidenceRoot(evidence_root) as root:
            for ref in receipt_refs:
                receipts[ref.id] = check(root, "evidence", ref, True)
            support_ids = {data["supporting_evidence_id"] for data in receipts.values()
                           if isinstance(data, dict) and isinstance(data.get("supporting_evidence_id"), str)}
            for ref in checkpoint.artifacts:
                check(root, "artifact", ref, False)
            for ref in checkpoint.evidence:
                if ref.id not in receipt_ids:
                    capture = ref.id in support_ids and ref.sha256 not in reserved_digests
                    result = check(root, "evidence", ref, capture)
                    if capture:
                        supporting[ref.id] = result
    except ContractError as error:
        blockers.append(str(error))
    return checked, receipts, supporting


def review_checkpoint(checkpoint, plan, evidence_root, *, clock=utc_now, evidence_overlay=None):
    """Assess local eligibility only. Receipts and supplied authorization are not live authority.

    evidence_overlay is optional and intended only for proposal preview of unmaterialized
    evidence. Ordinary callers must omit it; missing files then remain hard blockers.
    """
    now = clock()
    binding_errors = _scope_errors(checkpoint.scope, plan.scope) + _reference_errors(checkpoint.artifacts, checkpoint.evidence, plan)
    blockers = list(checkpoint.blockers) + binding_errors
    try:
        _require_fresh(checkpoint.captured_at, now, "checkpoint")
    except ContractError as error:
        blockers.append(str(error))
    steps = {step.id: step for step in plan.steps}
    action_ids = [a.step_id for a in (*checkpoint.confirmed_actions, *checkpoint.uncertain_actions)]
    action_ids.extend(checkpoint.pending_actions)
    if len(set(action_ids)) != len(action_ids):
        blockers.append("contradictory checkpoint: a step appears more than once in action states")
    if missing := steps.keys() - set(action_ids):
        blockers.append(f"checkpoint omits state of: {', '.join(sorted(missing))}")
    if unknown := set(action_ids) - steps.keys():
        blockers.append(f"checkpoint references steps outside the plan: {', '.join(sorted(unknown))}")
    authorizations = {}
    for auth in checkpoint.authorizations:
        if auth.step_id in authorizations:
            blockers.append(f"contradictory authorization records for {auth.step_id}")
        if auth.step_id not in steps or steps[auth.step_id].authorization_requirement != auth.requirement_id:
            blockers.append(f"{auth.step_id}: authorization does not match a protected step and requirement in the plan")
        if auth.status == "absent" and auth.evidence_id is not None:
            blockers.append(f"{auth.step_id}: contradictory authorization (absent with an evidence reference)")
        authorizations[auth.step_id] = auth
    receipt_ids = {a.evidence_id for a in (*checkpoint.confirmed_actions, *checkpoint.uncertain_actions, *checkpoint.authorizations)}
    receipt_ids.add(checkpoint.last_known_good)
    checked, receipts, supporting = [], {}, {}
    if not binding_errors:
        checked, receipts, supporting = _checked_evidence(
            checkpoint, evidence_root, receipt_ids - {None}, blockers, evidence_overlay=evidence_overlay,
        )
    assertions = []

    def receipt(ref, kind, fields):
        data = receipts.get(ref)
        if data is None:
            raise ContractError(f"missing usable {kind} evidence" + (f" for {ref}" if ref else ""))
        observed = _receipt(data, kind, checkpoint, now, fields)
        return data, observed

    def supporting_ref(data, kind, binding_key, binding_value, receipt_time, required_result=None):
        ref = ident(data["supporting_evidence_id"], "supporting_evidence_id")
        result = supporting.get(ref)
        if result is None:
            raise ContractError(f"supporting result {ref} is missing, invalid or duplicates an input artifact or receipt")
        fields = (binding_key, "summary", "disposition") if required_result else (binding_key, "summary")
        result_time = _receipt(result, kind, checkpoint, now, fields)
        if result[binding_key] != binding_value or result_time > receipt_time:
            raise ContractError(f"supporting result {ref} has the wrong binding or contradicts receipt chronology")
        if required_result and result["disposition"] != required_result:
            raise ContractError(f"supporting result {ref} does not record the required {required_result} disposition")
        text(result["summary"], "supporting result summary")
        return ref, result_time

    # Prerequisite assessment uses supporting-result observed_at, not enclosing receipt time.
    local_outcomes = {}
    for actions, uncertain in ((checkpoint.confirmed_actions, False), (checkpoint.uncertain_actions, True)):
        for action in actions:
            step_id = action.step_id
            try:
                if step_id not in steps:
                    raise ContractError("step is outside the plan")
                if steps[step_id].authorization_requirement:
                    raise ContractError("protected prior action outcome cannot be established by local files")
                kind = "local-reconciliation" if uncertain else "local-action-outcome"
                data, receipt_time = receipt(action.evidence_id, kind, ("step_id", "outcome", "supporting_evidence_id"))
                if data["step_id"] != step_id or data["outcome"] != "local-result-recorded":
                    raise ContractError("receipt does not establish a documented local result for this step")
                if ((uncertain and receipt_time < checkpoint.captured_at)
                        or (not uncertain and receipt_time > checkpoint.captured_at)):
                    raise ContractError("receipt chronology contradicts the checkpoint action state")
                required = steps[step_id].required_result
                result_ref, result_time = supporting_ref(
                    data, "local-step-result", "step_id", step_id, receipt_time, required,
                )
                assertion = {"kind": kind, "step_id": step_id, "receipt_id": action.evidence_id,
                             "supporting_evidence_id": result_ref,
                             "result_observed_at": _iso(result_time), "receipt_observed_at": _iso(receipt_time),
                             "provenance": "locally checked record; outcome is asserted"}
                if required:
                    assertion["asserted_disposition"] = required
                assertions.append(assertion)
                local_outcomes[step_id] = result_time
            except ContractError as error:
                label = "uncertain prior action; reconciliation required" if uncertain else "unsubstantiated confirmed action"
                blockers.append(f"{step_id}: {label}: {error}")
    inconsistent = set()
    for step_id, result_time in local_outcomes.items():
        for dep in steps[step_id].depends_on:
            if dep not in local_outcomes:
                blockers.append(f"{step_id}: outcome contradicts unresolved or later prerequisite {dep}")
                inconsistent.add(step_id)
            elif local_outcomes[dep] > result_time:
                blockers.append(
                    f"{step_id}: supporting-result chronology contradicts prerequisite {dep}: "
                    f"{step_id} result observed_at {_iso(result_time)} predates {dep} result "
                    f"observed_at {_iso(local_outcomes[dep])}; a later receipt cannot hide "
                    f"inconsistent supporting-result order"
                )
                inconsistent.add(step_id)
    changed = True
    while changed:
        changed = False
        for step_id in local_outcomes:
            if step_id in inconsistent:
                continue
            if any(dep in inconsistent for dep in steps[step_id].depends_on):
                inconsistent.add(step_id)
                changed = True
    usable_outcomes = {step_id: result_time for step_id, result_time in local_outcomes.items()
                       if step_id not in inconsistent}

    needs_good = bool(checkpoint.uncertain_actions) or "recovery-review" in steps
    if checkpoint.last_known_good or needs_good:
        try:
            data, observed = receipt(checkpoint.last_known_good, "last-known-good", ("artifact_id", "supporting_evidence_id"))
            artifact_id = ident(data["artifact_id"], "last-known-good artifact_id")
            if artifact_id not in {a.id for a in checkpoint.artifacts} or observed > checkpoint.captured_at:
                raise ContractError("last-known-good must establish a planned artifact revision at or before capture")
            support_ref, _support_time = supporting_ref(
                data, "local-artifact-verification", "artifact_id", artifact_id, observed,
            )
            assertions.append({"kind": "last-known-good", "receipt_id": checkpoint.last_known_good,
                               "supporting_evidence_id": support_ref,
                               "provenance": "local applicability assertion"})
        except ContractError as error:
            blockers.append(f"last-known-good: {error}")

    frontier, waiting, requirements = [], {}, {}
    for step_id, step in steps.items():
        if step_id not in checkpoint.pending_actions:
            continue
        unresolved = [dep for dep in step.depends_on if dep not in usable_outcomes]
        requirement = step.authorization_requirement
        if requirement:
            auth = authorizations.get(step_id)
            supplied = auth.status if auth else "absent"
            requirements[step_id] = {"requirement": requirement, "supplied_status": supplied,
                                     "assessment": "deferred: unresolved prerequisites" if unresolved else "blocked"}
        if unresolved or step.phase == "human-gate":
            waiting[step_id] = {"unresolved_prerequisites": unresolved, "human_decision_required": step.phase == "human-gate"}
            continue
        if requirement:
            try:
                if supplied != "asserted-current":
                    raise ContractError(f"required authorization {requirement} is {supplied}")
                data, observed = receipt(auth.evidence_id, "authorization-assertion", (
                    "step_id", "requirement_id", "status", "asserted_by", "issued_at", "expires_at",
                ))
                if (data["step_id"], data["requirement_id"], data["status"]) != (step_id, requirement, supplied):
                    raise ContractError("authorization receipt contradicts scope, requirement or supplied state")
                issued = timestamp(data["issued_at"], "issued_at")
                expires = timestamp(data["expires_at"], "expires_at")
                if expires <= now or not issued <= observed <= now:
                    raise ContractError("authorization assertion is expired or has inconsistent dates")
                decision_deps = [dep for dep in step.depends_on if steps[dep].phase == "human-gate"]
                if any(dep not in usable_outcomes or issued < usable_outcomes[dep] for dep in decision_deps):
                    raise ContractError(
                        "authorization predates the required human decision record "
                        "(compared to the decision supporting-result observed_at)"
                    )
                asserted_by = text(data["asserted_by"], "asserted_by")
                assertions.append({"kind": "authorization", "step_id": step_id, "receipt_id": auth.evidence_id,
                                   "asserted_by": asserted_by, "provenance": "supplied assertion; authority not authenticated"})
                requirements[step_id]["assessment"] = "assertion within dates; live authorization unverified"
            except ContractError as error:
                blockers.append(f"{step_id}: {error}")
                continue
        frontier.append(replace(step, depends_on=()))
    if not frontier and not blockers:
        blockers.append("no pending step is eligible: prerequisites or a human decision remain, or no action is pending")
    candidates = dependency_waves(tuple(frontier), plan.specialist_capacity)[0] if frontier and not blockers else ()
    provenance = {
        "locally_checked": checked, "supplied_assertions": assertions,
        "prerequisite_outcome_records": sorted(usable_outcomes),
        "freshness": "24 hours for checkpoint and receipts, with separate authorization expiry",
        "chronology": (
            "prerequisite order uses each supporting local-step-result observed_at; "
            "receipt observed_at records when that result was filed and cannot hide an earlier inconsistent result; "
            "equal second-precision timestamps satisfy prerequisite order"
        ),
        "not_verified": ["external action outcomes", "authority or live revocation", "execution or release readiness"],
    }
    if evidence_overlay is not None:
        provenance["evidence_overlay"] = {
            "preview": True,
            "unmaterialized_evidence": True,
            "overlay_ids": sorted(evidence_overlay.ids),
            "note": (
                "Declared proposal references resolved from canonical in-memory bytes only; "
                "this is not validation of materialized files and must not be treated as a "
                "production checkpoint review"
            ),
        }
    return {
        "status": "blocked" if blockers else ELIGIBLE, "checkpoint_id": checkpoint.checkpoint_id, "schema_version": 1,
        "scope": asdict(checkpoint.scope), "blockers": blockers, "eligible_candidates": candidates,
        "candidate_prerequisites": {step_id: steps[step_id].depends_on for step_id in candidates},
        "waiting_on_prerequisites": waiting, "authorization_requirements": requirements, **NO_AUTHORITY,
        "provenance": provenance,
    }
