"""JSON/text CLI for operator-controlled Cursor work packets, result intake, and decisions.

Does not launch Cursor, call models, contact external services, schedule work,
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
from .store import (
    ReconstructionMismatch, SCHEMA_VERSION, SchemaUnsupported, StoreBusy, StoreConflict,
    StoreError, open_store,
)
from .work_bridge import WorkBlocked, prepare_work_packet, render_cursor_prompt, validate_work_result
from .work_checkpoint_proposal import propose_work_checkpoint
from .work_decisions import (
    DecisionConflict, DecisionPersistenceError, record_work_decision, review_work_decision,
    show_work_decision,
)

RECIPES = {KDP_DOMAIN: KDP_RECIPES, "research_sample": SAMPLE_RECIPES}


def _emit(result, code=0):
    print(json.dumps(result, indent=2, allow_nan=False))
    return code


def _emit_text(text, code=0):
    sys.stdout.write(text)
    if text and not text.endswith("\n"):
        sys.stdout.write("\n")
    return code


def _fail(error, message, code):
    print(json.dumps({"error": error, "message": message, **NO_AUTHORITY}), file=sys.stderr)
    return code


def _parse_positive_int(raw, field):
    if raw is None:
        raise ContractError(
            f"{field} is required and must be a positive integer; "
            f"omission does not select the latest revision"
        )
    if type(raw) is not str or not raw.isdecimal():
        raise ContractError(f"{field} must be a positive integer")
    value = int(raw)
    if value < 1:
        raise ContractError(f"{field} must be a positive integer")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(
            "Prepare a Cursor work packet, render a copyable prompt, validate a "
            "supplied result, record/show/review an operator decision, or propose a "
            "read-only accepted-result checkpoint; never launches Cursor or advances workflows"
        ),
    )
    parser.add_argument("--db", type=Path, required=True, help="Explicit local operational-store path")
    actions = parser.add_subparsers(dest="action", required=True)

    prepare = actions.add_parser(
        "prepare-work-packet",
        help="Prepare one packet for an explicitly selected eligible supported step",
    )
    prepare.add_argument("--domain-id", required=True)
    prepare.add_argument("--plan-id", required=True)
    prepare.add_argument("--plan-revision", help="Mandatory exact saved plan revision")
    prepare.add_argument("--checkpoint-id", required=True)
    prepare.add_argument("--checkpoint-revision", help="Mandatory exact saved checkpoint revision")
    prepare.add_argument("--step-id", required=True)
    prepare.add_argument("--evidence-root", type=Path, required=True)

    render = actions.add_parser(
        "render-cursor-prompt",
        help="Render a copyable Cursor prompt from a validated packet (no files created)",
    )
    render.add_argument("--packet", type=Path, required=True, help="Work-packet JSON (or prepare envelope)")
    render.add_argument(
        "--output-root",
        type=Path,
        required=True,
        help="Absolute operator-selected output directory path (referenced in the prompt only)",
    )
    render.add_argument(
        "--format",
        choices=("json", "text"),
        default="text",
        help="Emit the prompt as plain text/Markdown (default) or wrap it in JSON",
    )

    validate = actions.add_parser(
        "validate-work-result",
        help="Validate a supplied result manifest and referenced output artifacts",
    )
    validate.add_argument("--packet", type=Path, required=True)
    validate.add_argument("--result", type=Path, required=True, help="Result-manifest JSON")
    validate.add_argument("--evidence-root", type=Path, required=True, help="Authorized input-evidence root")
    validate.add_argument("--output-root", type=Path, required=True, help="Authorized output root")

    record = actions.add_parser(
        "record-work-decision",
        help="Record an explicit operator accept/reject/request-changes decision",
    )
    record.add_argument("--decision-request", type=Path, required=True)
    record.add_argument("--packet", type=Path, required=True)
    record.add_argument("--result", type=Path, required=True)
    record.add_argument("--evidence-root", type=Path, required=True)
    record.add_argument("--output-root", type=Path, required=True)
    record.add_argument(
        "--decision-dir",
        type=Path,
        required=True,
        help="Explicit operator-selected decision directory (distinct from evidence/outputs)",
    )

    show = actions.add_parser(
        "show-work-decision",
        help="Read-only retrieval of a saved decision (does not claim current applicability)",
    )
    show.add_argument("--decision-dir", type=Path, required=True)
    show.add_argument("--decision-id", required=True)

    review = actions.add_parser(
        "review-work-decision",
        help="Fresh applicability review of a saved decision against current evidence",
    )
    review.add_argument("--decision-dir", type=Path, required=True)
    review.add_argument("--decision-id", required=True)
    review.add_argument("--packet", type=Path, required=True)
    review.add_argument("--result", type=Path, required=True)
    review.add_argument("--evidence-root", type=Path, required=True)
    review.add_argument("--output-root", type=Path, required=True)

    propose = actions.add_parser(
        "propose-work-checkpoint",
        help=(
            "Read-only proposal to record one accepted local result in a later checkpoint "
            "revision; writes nothing and does not apply"
        ),
    )
    propose.add_argument("--proposal-request", type=Path, required=True)
    propose.add_argument("--packet", type=Path, required=True)
    propose.add_argument("--result", type=Path, required=True)
    propose.add_argument("--evidence-root", type=Path, required=True)
    propose.add_argument("--output-root", type=Path, required=True)
    propose.add_argument(
        "--decision-dir",
        type=Path,
        required=True,
        help="Explicit operator-selected decision directory (distinct from evidence/outputs)",
    )

    args = parser.parse_args(argv)
    try:
        if args.action == "prepare-work-packet":
            plan_revision = _parse_positive_int(args.plan_revision, "plan_revision")
            checkpoint_revision = _parse_positive_int(args.checkpoint_revision, "checkpoint_revision")
            with open_store(args.db, readonly=True) as connection:
                result = prepare_work_packet(
                    connection,
                    domain_id=args.domain_id,
                    plan_id=args.plan_id,
                    plan_revision=plan_revision,
                    checkpoint_id=args.checkpoint_id,
                    checkpoint_revision=checkpoint_revision,
                    step_id=args.step_id,
                    recipes=RECIPES,
                    evidence_root=args.evidence_root,
                )
            return _emit(result, 0)

        if args.action == "render-cursor-prompt":
            packet = load_json(args.packet, "work packet")
            result = render_cursor_prompt(packet, output_root=args.output_root)
            if args.format == "text":
                return _emit_text(result["prompt"], 0)
            return _emit(result, 0)

        if args.action == "validate-work-result":
            packet = load_json(args.packet, "work packet")
            result_manifest = load_json(args.result, "result manifest")
            with open_store(args.db, readonly=True) as connection:
                result = validate_work_result(
                    connection,
                    packet=packet,
                    result_manifest=result_manifest,
                    recipes=RECIPES,
                    evidence_root=args.evidence_root,
                    output_root=args.output_root,
                )
            return _emit(result, 0)

        if args.action == "show-work-decision":
            result = show_work_decision(
                decision_dir=args.decision_dir,
                decision_id=args.decision_id,
            )
            return _emit(result, 0)

        if args.action == "record-work-decision":
            request = load_json(args.decision_request, "operator decision request")
            packet = load_json(args.packet, "work packet")
            result_manifest = load_json(args.result, "result manifest")
            with open_store(args.db, readonly=True) as connection:
                result = record_work_decision(
                    connection,
                    request=request,
                    packet=packet,
                    result_manifest=result_manifest,
                    recipes=RECIPES,
                    evidence_root=args.evidence_root,
                    output_root=args.output_root,
                    decision_dir=args.decision_dir,
                )
            # Exit 5: immutable decision exists or was created, but cleanup needs attention.
            code = 5 if result.get("cleanup_status") in ("pending", "blocked") else 0
            return _emit(result, code)

        if args.action == "review-work-decision":
            packet = load_json(args.packet, "work packet")
            result_manifest = load_json(args.result, "result manifest")
            with open_store(args.db, readonly=True) as connection:
                result = review_work_decision(
                    connection,
                    decision_dir=args.decision_dir,
                    decision_id=args.decision_id,
                    packet=packet,
                    result_manifest=result_manifest,
                    recipes=RECIPES,
                    evidence_root=args.evidence_root,
                    output_root=args.output_root,
                )
            code = 0 if result["status"] in ("applicable", "non-acceptance-preserved") else 3
            return _emit(result, code)

        if args.action == "propose-work-checkpoint":
            proposal_request = load_json(args.proposal_request, "checkpoint proposal request")
            packet = load_json(args.packet, "work packet")
            result_manifest = load_json(args.result, "result manifest")
            with open_store(args.db, readonly=True) as connection:
                result = propose_work_checkpoint(
                    connection,
                    request=proposal_request,
                    packet=packet,
                    result_manifest=result_manifest,
                    recipes=RECIPES,
                    evidence_root=args.evidence_root,
                    output_root=args.output_root,
                    decision_dir=args.decision_dir,
                )
            code = 0 if result.get("ready_to_apply") else 3
            return _emit(result, code)

        return _fail("invalid-input", f"unsupported action {args.action}", 2)
    except WorkBlocked as error:
        report = error.report or {
            "status": "blocked",
            "blockers": [str(error)],
            **NO_AUTHORITY,
        }
        return _emit(report, 3)
    except DecisionConflict as error:
        return _fail("decision-conflict", str(error), 3)
    except DecisionPersistenceError as error:
        return _fail("storage-failure", str(error), 4)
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
            f"Local work-packet operation failed (store schema {SCHEMA_VERSION}).",
            4,
        )


if __name__ == "__main__":
    raise SystemExit(main())
