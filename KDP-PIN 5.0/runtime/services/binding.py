"""Shared read-only plan and Domain Pack service binding for local assessments.

Does not execute work, mutate the store, or combine Documentation and Recovery identities.
"""

from __future__ import annotations

from dataclasses import asdict

from ..contracts import ContractError, NO_AUTHORITY, ident, text
from . import SERVICE_DEFINITIONS

STEP_IDS = {
    "documentation": "documentation-impact",
    "recovery": "recovery-review",
}


def require_service_role(role):
    if role not in SERVICE_DEFINITIONS:
        raise ContractError(f"unknown service role: {role}")
    return role


def load_bound_plan_service(connection, *, domain_id, plan_id, plan_revision, recipes, role):
    """Retrieve and reconstruct a saved plan; verify the selected Domain Pack service step."""
    # Lazy import: avoid plan↔services circular import while DEFINITION loads.
    from ..plan import create_plan
    from ..store import StoreError, show_record

    role = require_service_role(role)
    domain_id = ident(domain_id, "domain_id")
    plan_id = ident(plan_id, "plan_id")
    if type(plan_revision) is not int or plan_revision < 1:
        raise ContractError("plan_revision must be a positive integer")
    if recipes is None:
        raise StoreError("recipes are required to reconstruct a saved plan")

    shown = show_record(
        connection, domain_id, "plan", plan_id, revision=plan_revision, recipes=recipes,
    )
    payload = shown["payload"]
    if payload.get("kind") != "saved-plan":
        raise StoreError("payload is not a saved-plan record")
    reconstruction = shown.get("reconstruction")
    if not reconstruction or reconstruction.get("status") != "compatible":
        raise StoreError("saved plan is not reconstructible for assessment")

    manifest = payload["manifest"]
    request = payload["request"]
    if manifest.get("domain_id") != domain_id:
        raise ContractError("saved plan manifest domain does not match the requested domain")
    binding = manifest.get("service_bindings", {}).get(role)
    if not isinstance(binding, dict):
        raise ContractError(f"saved manifest is missing service_bindings.{role}")
    expected_impl = SERVICE_DEFINITIONS[role]["id"]
    if binding.get("implementation") != expected_impl:
        raise ContractError(
            f"service_bindings.{role}.implementation must be {expected_impl}"
        )
    if binding.get("domain_id") != domain_id:
        raise ContractError(f"service_bindings.{role}.domain_id must match domain {domain_id}")
    agent_id = text(binding.get("agent_id"), f"service_bindings.{role}.agent_id", 114)

    plan = create_plan(request, [manifest], recipes)
    if plan.scope.domain_id != domain_id or plan.scope.plan_id != plan_id:
        raise ContractError("reconstructed plan identity does not match the requested binding")
    if asdict(plan.scope) != reconstruction["scope"]:
        raise ContractError("reconstructed plan scope disagrees with the validated store reconstruction")

    step_id = STEP_IDS[role]
    selected = [step for step in plan.steps if step.id == step_id]
    if not selected:
        raise ContractError(
            f"saved plan does not select the {role} service step {step_id}; "
            "assessment requires an explicit demand-driven service selection"
        )
    if len(selected) != 1:
        raise ContractError(f"ambiguous {role} service selection in the saved plan")
    step = selected[0]
    if step.agent_id != agent_id:
        raise ContractError(
            f"plan step {step_id} is bound to {step.agent_id!r}, "
            f"not the pack {role} agent {agent_id!r}"
        )
    if step.agent_id is None:
        raise ContractError(f"plan step {step_id} has no agent identity")

    other_role = "recovery" if role == "documentation" else "documentation"
    other_binding = manifest.get("service_bindings", {}).get(other_role)
    if isinstance(other_binding, dict) and other_binding.get("agent_id") == agent_id:
        raise ContractError("Documentation and Recovery must remain distinct agent identities")

    return {
        "domain_id": domain_id,
        "role": role,
        "plan": plan,
        "plan_record": shown["record"],
        "payload": payload,
        "reconstruction": reconstruction,
        "manifest": manifest,
        "binding": {
            "agent_id": agent_id,
            "domain_id": domain_id,
            "implementation": expected_impl,
        },
        "step": step,
        "authority": dict(NO_AUTHORITY),
    }
