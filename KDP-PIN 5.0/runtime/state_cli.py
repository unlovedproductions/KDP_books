"""JSON CLI for local operational-store persistence and fresh checkpoint review.

Does not launch agents, call models, contact external services, schedule work,
publish, or resume tasks. Storage success is distinct from review eligibility.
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
from .records import ELIGIBLE
from .store import (
    ReconstructionMismatch, SCHEMA_VERSION, SchemaUnsupported, StoreBusy, StoreConflict,
    StoreError, initialize_store, list_records, open_store, review_stored_checkpoint,
    save_checkpoint, save_handoff, save_plan, show_record,
)

RECIPES = {KDP_DOMAIN: KDP_RECIPES, "research_sample": SAMPLE_RECIPES}


def _packs(paths):
    return [load_json(path, "pack manifest") for path in paths]


def _emit(result, code=0):
    print(json.dumps(result, indent=2, allow_nan=False))
    return code


def _fail(error, message, code):
    print(json.dumps({"error": error, "message": message, **NO_AUTHORITY}), file=sys.stderr)
    return code


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Persist and retrieve local plans, handoffs, and checkpoints; never execute them",
    )
    parser.add_argument("--db", type=Path, required=True, help="Explicit local operational-store path")
    actions = parser.add_subparsers(dest="action", required=True)

    actions.add_parser("init", help="Create a new store or reopen a compatible one non-destructively")

    save_plan_cmd = actions.add_parser("save-plan")
    save_plan_cmd.add_argument("--pack", type=Path, action="append", required=True)
    save_plan_cmd.add_argument("--request", type=Path, required=True)
    save_plan_cmd.add_argument("--expected-previous-revision", type=int)

    save_handoff_cmd = actions.add_parser("save-handoff")
    save_handoff_cmd.add_argument("--domain-id", required=True)
    save_handoff_cmd.add_argument("--plan-revision", type=int, required=True)
    save_handoff_cmd.add_argument("--pack", type=Path, action="append", required=True)
    save_handoff_cmd.add_argument("--record", type=Path, required=True)
    save_handoff_cmd.add_argument("--evidence-root", type=Path)
    save_handoff_cmd.add_argument("--expected-previous-revision", type=int)

    save_checkpoint_cmd = actions.add_parser("save-checkpoint")
    save_checkpoint_cmd.add_argument("--domain-id", required=True)
    save_checkpoint_cmd.add_argument("--plan-revision", type=int, required=True)
    save_checkpoint_cmd.add_argument("--pack", type=Path, action="append", required=True)
    save_checkpoint_cmd.add_argument("--record", type=Path, required=True)
    save_checkpoint_cmd.add_argument("--expected-previous-revision", type=int)

    list_cmd = actions.add_parser("list")
    list_cmd.add_argument("--domain-id", required=True)

    show_cmd = actions.add_parser("show")
    show_cmd.add_argument("--domain-id", required=True)
    show_cmd.add_argument("--record-type", required=True, choices=("plan", "handoff", "checkpoint"))
    show_cmd.add_argument("--record-id", required=True)
    show_cmd.add_argument("--revision", type=int)

    review_cmd = actions.add_parser("review-checkpoint")
    review_cmd.add_argument("--domain-id", required=True)
    review_cmd.add_argument("--checkpoint-id", required=True)
    review_cmd.add_argument("--plan-revision", type=int, required=True)
    review_cmd.add_argument("--evidence-root", type=Path, required=True)
    review_cmd.add_argument("--revision", type=int)

    args = parser.parse_args(argv)
    try:
        if args.action == "init":
            return _emit(initialize_store(args.db))

        readonly = args.action in ("list", "show", "review-checkpoint")
        with open_store(args.db, readonly=readonly) as connection:
            if args.action == "save-plan":
                result = save_plan(
                    connection,
                    load_json(args.request, "request"),
                    _packs(args.pack),
                    RECIPES,
                    expected_previous_revision=args.expected_previous_revision,
                )
                return _emit(result)
            if args.action == "save-handoff":
                result = save_handoff(
                    connection,
                    load_json(args.record, "handoff"),
                    domain_id=args.domain_id,
                    plan_revision=args.plan_revision,
                    recipes=RECIPES,
                    manifests=_packs(args.pack),
                    evidence_root=args.evidence_root,
                    expected_previous_revision=args.expected_previous_revision,
                )
                return _emit(result)
            if args.action == "save-checkpoint":
                result = save_checkpoint(
                    connection,
                    load_json(args.record, "checkpoint"),
                    domain_id=args.domain_id,
                    plan_revision=args.plan_revision,
                    recipes=RECIPES,
                    manifests=_packs(args.pack),
                    expected_previous_revision=args.expected_previous_revision,
                )
                return _emit(result)
            if args.action == "list":
                return _emit(list_records(connection, args.domain_id))
            if args.action == "show":
                return _emit(show_record(
                    connection,
                    args.domain_id,
                    args.record_type,
                    args.record_id,
                    revision=args.revision,
                    recipes=RECIPES if args.record_type == "plan" else None,
                ))
            result = review_stored_checkpoint(
                connection,
                domain_id=args.domain_id,
                checkpoint_id=args.checkpoint_id,
                plan_revision=args.plan_revision,
                recipes=RECIPES,
                evidence_root=args.evidence_root,
                revision=args.revision,
            )
            code = 0 if result["status"] == ELIGIBLE else 3
            return _emit(result, code)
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
            f"Local operational-store command failed (schema {SCHEMA_VERSION}).",
            4,
        )


if __name__ == "__main__":
    raise SystemExit(main())
