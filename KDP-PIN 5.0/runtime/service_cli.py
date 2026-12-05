"""JSON CLI for distinct local Documentation and Recovery assessments.

Does not launch agents, call models, contact external services, schedule work,
publish, resume tasks, or mutate the operational store or evidence files.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .contracts import ContractError, NO_AUTHORITY, load_json
from .identities import ManifestError
from .packs.kdp_pin.planning import RECIPES as KDP_RECIPES
from .packs.kdp_pin.policy import DOMAIN as KDP_DOMAIN
from .packs.research_sample import RECIPES as SAMPLE_RECIPES
from .plan import PlanningBlocked
from .services.documentation import assess_documentation
from .services.recovery import assess_recovery
from .store import (
    ReconstructionMismatch, SCHEMA_VERSION, SchemaUnsupported, StoreBusy, StoreConflict,
    StoreError, open_store,
)

RECIPES = {KDP_DOMAIN: KDP_RECIPES, "research_sample": SAMPLE_RECIPES}


def _emit(result, code=0):
    print(json.dumps(result, indent=2, allow_nan=False))
    return code


def _fail(error, message, code):
    print(json.dumps({"error": error, "message": message, **NO_AUTHORITY}), file=sys.stderr)
    return code


def _parse_checkpoint_revision(raw):
    """Parse mandatory CLI checkpoint revision without float/bool coercion or latest fallback."""
    if raw is None:
        raise ContractError(
            "checkpoint_revision is required and must be a positive integer; "
            "omission does not select the latest checkpoint"
        )
    if type(raw) is not str or not raw.isdecimal():
        raise ContractError("checkpoint_revision must be a positive integer")
    value = int(raw)
    if value < 1:
        raise ContractError("checkpoint_revision must be a positive integer")
    return value


def _assessment_code(result):
    """Exit 0 only when the assessment has no blocking gaps in its declared scope."""
    kind = result.get("kind")
    status = result.get("status")
    if kind == "documentation-assessment":
        if (
            status == "complete-within-declared-scope"
            and not result.get("missing_or_unknown")
            and not result.get("change_impact_coverage")
            and not result.get("unresolved_prerequisites")
        ):
            return 0
        return 3
    if kind == "recovery-assessment":
        return 0 if status == "explained-eligible-for-later-executor-review" else 3
    return 3


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(
            "Run distinct local Documentation or Recovery assessments against saved "
            "operational-store state; never execute planned work"
        ),
    )
    parser.add_argument("--db", type=Path, required=True, help="Explicit local operational-store path")
    actions = parser.add_subparsers(dest="action", required=True)

    doc = actions.add_parser(
        "documentation-assessment",
        help="Inventory explicitly supplied documents for a Documentation-bound saved plan",
    )
    doc.add_argument("--request", type=Path, required=True, help="Documentation assessment request JSON")
    doc.add_argument("--evidence-root", type=Path, required=True, help="Authorized root for listed documents")

    recovery = actions.add_parser(
        "recovery-assessment",
        help="Explain a fresh checkpoint review for a Recovery-bound saved plan",
    )
    recovery.add_argument("--domain-id", required=True)
    recovery.add_argument("--plan-id", required=True)
    recovery.add_argument("--plan-revision", type=int, required=True)
    recovery.add_argument("--checkpoint-id", required=True)
    recovery.add_argument(
        "--checkpoint-revision",
        help=(
            "Mandatory exact saved checkpoint revision (positive integer); "
            "omission does not select the latest checkpoint"
        ),
    )
    recovery.add_argument("--evidence-root", type=Path, required=True)

    args = parser.parse_args(argv)
    try:
        if args.action == "recovery-assessment":
            checkpoint_revision = _parse_checkpoint_revision(args.checkpoint_revision)
        with open_store(args.db, readonly=True) as connection:
            if args.action == "documentation-assessment":
                result = assess_documentation(
                    connection,
                    load_json(args.request, "documentation assessment request"),
                    RECIPES,
                    args.evidence_root,
                )
                return _emit(result, _assessment_code(result))
            result = assess_recovery(
                connection,
                domain_id=args.domain_id,
                plan_id=args.plan_id,
                plan_revision=args.plan_revision,
                checkpoint_id=args.checkpoint_id,
                checkpoint_revision=checkpoint_revision,
                recipes=RECIPES,
                evidence_root=args.evidence_root,
            )
            return _emit(result, _assessment_code(result))
    except (ContractError, ManifestError, PlanningBlocked) as error:
        return _fail("invalid-input", str(error), 2)
    except StoreConflict as error:
        return _fail("conflict", str(error), 3)
    except SchemaUnsupported as error:
        return _fail("unsupported-schema", str(error), 4)
    except ReconstructionMismatch as error:
        return _fail("reconstruction-mismatch", str(error), 4)
    except StoreBusy as error:
        return _fail("storage-busy", str(error), 4)
    except StoreError as error:
        message = str(error)
        kind = "missing-store" if "does not exist" in message else "storage-failure"
        if "missing " in message and "record" in message:
            kind = "missing-record"
        return _fail(kind, message, 4)
    except Exception:
        return _fail(
            "unexpected-failure",
            f"Local service assessment failed (store schema {SCHEMA_VERSION}).",
            4,
        )


if __name__ == "__main__":
    raise SystemExit(main())
