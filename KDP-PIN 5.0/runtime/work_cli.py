"""JSON/text CLI for operator-controlled Cursor work packets and result intake.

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
            "Prepare a Cursor work packet, render a copyable prompt, or validate a "
            "supplied result manifest; never launches Cursor or advances workflows"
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
    except WorkBlocked as error:
        report = error.report or {
            "status": "blocked",
            "blockers": [str(error)],
            **NO_AUTHORITY,
        }
        return _emit(report, 3)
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
