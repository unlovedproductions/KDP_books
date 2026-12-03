import argparse
import json
from pathlib import Path
import sys

from .contracts import ContractError, NO_AUTHORITY, load_json
from .identities import ManifestError
from .packs.kdp_pin.planning import RECIPES as KDP_RECIPES
from .packs.kdp_pin.policy import DOMAIN as KDP_DOMAIN
from .packs.research_sample import RECIPES as SAMPLE_RECIPES
from .plan import PlanningBlocked, create_plan
from .records import Checkpoint, Handoff, review_checkpoint, validate_handoff

RECIPES = {KDP_DOMAIN: KDP_RECIPES, "research_sample": SAMPLE_RECIPES}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build plans and validate local records; never execute them")
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("plan", "validate-handoff", "review-checkpoint"):
        command = actions.add_parser(action)
        command.add_argument("--pack", type=Path, action="append", required=True, help="Local manifest; repeat for multiple domains")
        command.add_argument("--request", type=Path, required=True, help="Structured request used to reconstruct the plan")
        if action != "plan":
            command.add_argument("--record", type=Path, required=True)
            command.add_argument("--evidence-root", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        manifests = [load_json(path, "pack manifest") for path in args.pack]
        plan = create_plan(load_json(args.request, "request"), manifests, RECIPES)
        if args.action == "plan":
            result = plan.to_dict()
        else:
            record = load_json(args.record, "record")
            if args.action == "validate-handoff":
                pack = next(manifest for manifest in manifests if manifest["domain_id"] == plan.scope.domain_id)
                result = validate_handoff(Handoff.parse(record), plan, pack, args.evidence_root)
            else:
                result = review_checkpoint(Checkpoint.parse(record), plan, args.evidence_root)
        output = json.dumps(result, indent=2, allow_nan=False)
    except PlanningBlocked as error:
        result = {"status": "blocked", "blockers": [str(error)], **NO_AUTHORITY}
        output = json.dumps(result, indent=2)
    except (ContractError, ManifestError) as error:
        print(json.dumps({"error": "invalid-input", "message": str(error)}), file=sys.stderr)
        return 2
    except Exception:
        print(json.dumps({"error": "unexpected-failure", "message": "Local planning or validation failed."}), file=sys.stderr)
        return 4
    print(output)
    return 3 if result["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
