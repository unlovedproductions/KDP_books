from dataclasses import asdict, dataclass, replace

from .contracts import (
    ArtifactRef, ContractError, EvidenceRef, NO_AUTHORITY, Scope, choices,
    fingerprint, ident, ids, keyed, obj, refs, text,
)
from .register import validate_pack
from .services import SERVICE_DEFINITIONS

DOCUMENTATION = ("impact", "handoff")
RECOVERY = ("interruption", "checkpoint", "uncertain-action", "resumption-review")


class PlanningBlocked(ValueError):
    """The well-formed request cannot select a plan."""


@dataclass(frozen=True)
class Step:
    id: str
    phase: str
    reason: str
    agent_id: str | None = None
    depends_on: tuple[str, ...] = ()
    authorization_requirement: str | None = None
    required_result: str | None = None


@dataclass(frozen=True)
class Plan:
    scope: Scope
    objective: str
    capability: str
    artifacts: tuple[ArtifactRef, ...]
    evidence: tuple[EvidenceRef, ...]
    coordinator: Step
    steps: tuple[Step, ...]
    specialist_capacity: int
    conditional_waves: tuple[tuple[str, ...], ...]
    details: dict

    def to_dict(self):
        waves = self.conditional_waves
        initial = [s.id for s in self.steps if s.id in waves[0] and s.agent_id]
        result = asdict(self)
        result["steps"] = [
            {**asdict(step), "status": "prerequisites-unresolved" if step.depends_on else "planned"}
            for step in self.steps
        ]
        return {
            **result, "status": "planned", "initial_candidates": initial, **NO_AUTHORITY,
            "provenance": {
                "pack": "validated local manifest; registration/readiness not checked",
                "artifacts_and_evidence": "supplied references; contents not checked during planning",
                "conditional_waves": "assume earlier prerequisites are satisfied; not proof of safe parallel execution",
            },
        }


def _domain(request, packs):
    explicit = ident(request["domain_id"], "domain_id") if "domain_id" in request else None
    active = ids(request.get("active_domains", []), "active_domains")
    for domain in ((explicit,) if explicit else ()) + active:
        if domain not in packs:
            raise PlanningBlocked(f"unknown domain: {domain}")
    if explicit:
        if active and explicit not in active:
            raise PlanningBlocked(f"explicit domain {explicit} conflicts with active-domain context")
        return explicit
    if len(active) != 1:
        raise PlanningBlocked("clarification needed: specify one domain or supply one active domain")
    return active[0]


def _service_step(pack, role, trigger, predecessors=()):
    contract = SERVICE_DEFINITIONS[role]
    if role == "documentation":
        keys = ("change_impact", "evidence", "handoff") if trigger == "handoff" else ("change_impact", "evidence")
        step_id = "documentation-impact"
    else:
        keys = ("checkpoint", "last_known_good", "uncertain_actions", "blocked_resumption")
        step_id = "recovery-review"
    reason = " ".join(contract[key] for key in keys)
    return Step(step_id, "specialist", f"{trigger}: {reason}", pack["service_bindings"][role]["agent_id"], predecessors)


def dependency_waves(steps, capacity):
    if type(capacity) is not int or not 1 <= capacity <= 3:
        raise ContractError("specialist_capacity must be an integer from 1 to 3")
    remaining = keyed(steps, lambda step: step.id, "plan steps")
    if not remaining:
        raise ContractError("plan must contain at least one step")
    for step in steps:
        if len(set(step.depends_on)) != len(step.depends_on):
            raise ContractError(f"duplicate dependencies for {step.id}")
        unknown = set(step.depends_on) - remaining.keys()
        if unknown:
            raise ContractError(f"{step.id} depends on unknown step(s) in this plan: {', '.join(sorted(unknown))}")
    waves, finished = [], set()
    while remaining:
        wave, agents, slots = [], set(), 0
        for step in remaining.values():
            if not finished.issuperset(step.depends_on) or step.agent_id in agents:
                continue
            if step.phase == "specialist":
                if slots == capacity:
                    continue
                slots += 1
            wave.append(step.id)
            if step.agent_id:
                agents.add(step.agent_id)
        if not wave:
            raise ContractError(f"dependency cycle among: {', '.join(remaining)}")
        waves.append(tuple(wave))
        finished.update(wave)
        for step_id in wave:
            del remaining[step_id]
    return tuple(waves)


def _add_dependencies(steps, value):
    if not isinstance(value, dict) or len(value) > len(steps):
        raise ContractError("dependencies must map steps in this plan to prerequisite step IDs")
    for step_id in value:
        ident(step_id, "dependencies step ID")
        if step_id not in {step.id for step in steps}:
            raise ContractError(f"dependencies names unknown step {step_id}")
    return tuple(
        replace(step, depends_on=tuple(dict.fromkeys((*step.depends_on, *ids(value.get(step.id, []), f"{step.id} dependencies")))))
        for step in steps
    )


def configuration_fingerprint(pack):
    return fingerprint({"manifest": pack, "service_definitions": SERVICE_DEFINITIONS, "planner_schema": 1})


def create_plan(request, manifests, recipes):
    """Validate supplied manifests and build a deterministic, non-executing plan."""
    obj(request, "request", ("task_id", "objective", "capability", "artifacts", "evidence"), (
        "plan_id", "domain_id", "active_domains", "dependencies", "specialist_capacity",
        "documentation", "recovery", "parameters",
    ))
    task = ident(request["task_id"], "task_id")
    plan_id = ident(request.get("plan_id", task), "plan_id")
    objective = text(request["objective"], "objective")
    capability = ident(request["capability"], "capability")
    artifacts = refs(request["artifacts"], "artifacts", ArtifactRef)
    evidence = refs(request["evidence"], "evidence", EvidenceRef)
    doc = choices(request["documentation"], "documentation", DOCUMENTATION) if "documentation" in request else None
    recovery = choices(request["recovery"], "recovery", RECOVERY) if "recovery" in request else None
    capacity = request.get("specialist_capacity", 1)
    if type(capacity) is not int or not 1 <= capacity <= 3:
        raise ContractError("specialist_capacity must be an integer from 1 to 3")
    manifests = tuple(manifests)
    for manifest in manifests:
        validate_pack(manifest)
    packs = keyed(manifests, lambda m: m["domain_id"], "packs")
    domain = _domain(request, packs)
    pack = packs[domain]
    parameters = request.get("parameters", {})
    if capability == "documentation-impact":
        doc = doc or "impact"
    if capability == "resumption-review":
        recovery = recovery or "resumption-review"
    if capability in ("documentation-impact", "resumption-review"):
        obj(parameters, "parameters")
        steps, details = (), {}
    else:
        recipe = recipes.get(domain, {}).get(capability)
        if recipe is None:
            raise PlanningBlocked(f"unsupported capability {capability} for {domain}; no workflow was guessed")
        steps, details = recipe(parameters, artifacts, evidence)
    if recovery:
        review = _service_step(pack, "recovery", recovery)
        steps = (review, *(replace(step, depends_on=(review.id,)) if not step.depends_on else step for step in steps))
    if doc:
        doc_step = _service_step(pack, "documentation", doc, tuple(step.id for step in steps if step.agent_id))
        steps = (
            *(replace(step, depends_on=(*step.depends_on, doc_step.id)) if step.phase == "human-gate" else step for step in steps),
            doc_step,
        )
    profiles = {profile["id"]: profile["role"] for profile in pack["agent_profiles"]}
    commanders = [agent for agent, role in profiles.items() if role == "commander"]
    if len(commanders) != 1:
        raise PlanningBlocked(f"{domain} needs exactly one accountable commander for this planner")
    coordinator = Step("coordination", "coordination", "Own the request scope, dependencies and handoff decisions.", commanders[0])
    steps = _add_dependencies(steps, request.get("dependencies", {}))
    for step in steps:
        ident(step.id, "step ID")
        text(step.reason, "selection reason")
        choices(step.phase, "step phase", ("specialist", "coordination", "human-gate", "protected-action"))
        role = profiles.get(step.agent_id)
        if step.phase == "specialist" and (role is None or role == "commander"):
            raise ContractError(f"{step.id} needs a non-commander specialist identity in {domain}")
        if step.phase == "coordination" and step.agent_id != coordinator.agent_id:
            raise ContractError(f"{step.id} must use the accountable commander in {domain}")
        if step.phase in ("human-gate", "protected-action") and step.agent_id is not None:
            raise ContractError(f"{step.id} must not be assigned to an agent")
        if (step.phase == "protected-action") != (step.authorization_requirement is not None):
            raise ContractError(f"{step.id} has an inconsistent authorization requirement")
    waves = dependency_waves(steps, capacity)
    plan_digest = fingerprint({"request": request, "domain": domain, "steps": [asdict(step) for step in steps], "details": details})
    return Plan(Scope(domain, plan_id, task, pack["version"], configuration_fingerprint(pack), plan_digest), objective, capability,
                artifacts, evidence, coordinator, steps, capacity, waves, details)
