"""Explicit allowlist of operator-mediated Cursor work steps.

Not every registered agent or planned step is executable through a generic
prompt. Unsupported capabilities and protected actions are rejected clearly.
"""

from __future__ import annotations

from .contracts import ContractError

# Adapter IDs are stable contract keys, not model or Cursor API identifiers.
ADAPTER_LOCAL_WRITTEN_ASSESSMENT = "local-written-assessment-v1"

# (domain_id, capability, step_id) → adapter metadata
_SUPPORTED = {
    ("kdp_pin", "market-discovery", "market-competition"): {
        "adapter_id": ADAPTER_LOCAL_WRITTEN_ASSESSMENT,
        "work_product": "local-written-assessment",
        "format": "text/markdown; charset=utf-8",
        "output_id": "assessment-market-competition",
        "output_path": "assessment-market-competition.md",
        "output_revision": "1",
        "role_label": "KDP market-competition specialist (KDP.02)",
        "objective_focus": (
            "Produce an evidence-based local written assessment of comparable books, "
            "competition, and market gaps using only the packet's listed source files."
        ),
    },
    ("kdp_pin", "market-discovery", "reader-demand"): {
        "adapter_id": ADAPTER_LOCAL_WRITTEN_ASSESSMENT,
        "work_product": "local-written-assessment",
        "format": "text/markdown; charset=utf-8",
        "output_id": "assessment-reader-demand",
        "output_path": "assessment-reader-demand.md",
        "output_revision": "1",
        "role_label": "KDP reader-demand specialist (KDP.04)",
        "objective_focus": (
            "Produce an evidence-based local written assessment of reader intent and "
            "demand signals using only the packet's listed source files."
        ),
    },
    ("research_sample", "brief-review", "review-brief"): {
        "adapter_id": ADAPTER_LOCAL_WRITTEN_ASSESSMENT,
        "work_product": "local-written-assessment",
        "format": "text/markdown; charset=utf-8",
        "output_id": "assessment-review-brief",
        "output_path": "assessment-review-brief.md",
        "output_revision": "1",
        "role_label": "Synthetic research_sample brief reviewer",
        "objective_focus": (
            "Produce an evidence-based local written assessment of the scoped synthetic "
            "brief and identify evidence gaps using only the packet's listed source files."
        ),
    },
}

_REJECTED_PHASES = frozenset({"human-gate", "protected-action"})
_REJECTED_STEP_IDS = frozenset({
    "human-release-approval",
    "protected-release",
    "documentation-impact",
    "recovery-review",
    "prepare-listing",
    "independent-review",
})


def lookup_supported_work(domain_id, capability, step_id):
    """Return adapter metadata for an explicitly supported step, or raise."""
    key = (domain_id, capability, step_id)
    if key not in _SUPPORTED:
        raise ContractError(
            f"unsupported work step for Cursor packet preparation: "
            f"domain={domain_id} capability={capability} step={step_id}; "
            f"only an explicit allowlist of local written-assessment steps is supported"
        )
    return dict(_SUPPORTED[key])


def assert_step_not_protected(step):
    """Reject human gates, protected actions, and explicitly excluded step IDs."""
    if step.phase in _REJECTED_PHASES:
        raise ContractError(
            f"step {step.id} is a {step.phase} and cannot be prepared as Cursor work"
        )
    if step.authorization_requirement is not None:
        raise ContractError(
            f"step {step.id} requires authorization {step.authorization_requirement} "
            f"and cannot be prepared as Cursor work"
        )
    if step.id in _REJECTED_STEP_IDS:
        raise ContractError(
            f"step {step.id} is excluded from operator-mediated Cursor work preparation"
        )


def supported_keys():
    """Return the allowlist keys for tests and documentation."""
    return tuple(sorted(_SUPPORTED))
