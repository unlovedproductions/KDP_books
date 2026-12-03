import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import NamedTemporaryFile

from .identities import ManifestError
from .packs.kdp_pin.policy import DOMAIN as KDP_DOMAIN, LEGACY_NAMESPACES, validate_kdp
from .schema import SECTIONS, validate_manifest
from .services import SERVICE_DEFINITIONS

DEFAULT_REGISTRY = Path(__file__).resolve().with_name("registry")


class RegistryConflict(ValueError):
    """A different registry record already occupies this pack identity."""


class PersistenceError(OSError):
    """The registry could not safely read or persist a record."""


def _json_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ManifestError(f"duplicate JSON key: {key}")
        obj[key] = value
    return obj


def _non_json_number(value):
    raise ManifestError(f"invalid JSON number: {value}")


def load_manifest(path):
    try:
        return json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=_json_object,
            parse_constant=_non_json_number,
        )
    except ManifestError:
        raise
    except (OSError, ValueError, RecursionError) as error:
        raise ManifestError(f"cannot read manifest: {error}") from error


def validate_pack(manifest):
    kdp = isinstance(manifest, dict) and manifest.get("domain_id") == KDP_DOMAIN
    validate_manifest(
        manifest, reserved_namespaces=LEGACY_NAMESPACES,
        local_aliases=LEGACY_NAMESPACES if kdp else (),
    )
    if kdp:
        validate_kdp(manifest)
    return {
        "domain_id": manifest["domain_id"],
        "pack_version": manifest["version"],
        "validation_status": "passed",
        "registration_status": "not_attempted",
        "execution_capability": "unimplemented",
        "agent_execution": "not_started",
        "unimplemented_capabilities": [
            "agent_activation", "documentation_service", "recovery_service", "memory", *SECTIONS,
        ],
        "operational_readiness": "not_validated",
        "publication_authorized": False,
        "external_actions_authorized": False,
    }


def _registry_path(directory, domain):
    path = Path(directory).absolute()
    if path != path.resolve(strict=True) or not path.is_dir():
        raise PersistenceError("registry must be an existing directory without symlinks or traversal")
    return path / f"{domain}.json"


def _record_bytes(record):
    return (json.dumps(record, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _matching_receipt(content, record):
    if content == _record_bytes(record):
        return {}
    try:
        stored = json.loads(content)
    except (ValueError, RecursionError):
        return None
    receipt = stored.get("_registration") if isinstance(stored, dict) else None
    if (
        isinstance(receipt, dict) and receipt.keys() == {"temporary_name", "device", "inode"}
        and isinstance(receipt["temporary_name"], str)
        and re.fullmatch(r"\.registration-[a-zA-Z0-9_-]+\.tmp", receipt["temporary_name"])
        and type(receipt["device"]) is int and type(receipt["inode"]) is int
        and content == _record_bytes({**record, "_registration": receipt})
    ):
        return receipt
    return None


def _cleanup_pending(pending, success):
    try:
        pending.unlink()
    except OSError as error:
        return {
            "cleanup_status": "pending",
            "cleanup_warning": f"Cannot remove {pending}: {error}. Resolve the cleanup error and retry the identical manifest.",
        }
    return {"cleanup_status": success}


def _reconcile_pending(target, existing, receipt):
    if existing.st_nlink != 2:
        reason = f"expected exactly two hard links, found {existing.st_nlink} hard links"
    elif not receipt:
        reason = "the existing record has no cleanup receipt"
    elif (receipt["device"], receipt["inode"]) != (existing.st_dev, existing.st_ino):
        reason = "the cleanup receipt does not identify the existing file"
    else:
        pending = target.with_name(receipt["temporary_name"])
        try:
            residual = pending.lstat()
        except OSError as error:
            reason = f"cannot inspect the recorded temporary link {pending}: {error}"
        else:
            if stat.S_ISREG(residual.st_mode) and residual.st_nlink == 2 and os.path.samestat(existing, residual):
                return _cleanup_pending(pending, "reconciled")
            reason = f"the recorded temporary link {pending} is not a regular hard link to this record"
    return {
        "cleanup_status": "blocked",
        "cleanup_warning": f"Cleanup blocked for {target}: {reason}. Inspect the registry links before retrying.",
    }


def _write_record(target, record):
    try:
        existing = target.lstat()
    except FileNotFoundError:
        existing = None
    if existing is not None:
        if not stat.S_ISREG(existing.st_mode):
            raise PersistenceError("existing registry entry must be a regular, nonlinked file")
        receipt = _matching_receipt(target.read_bytes(), record)
        if receipt is None:
            if existing.st_nlink != 1:
                raise PersistenceError("existing registry entry must be nonlinked when it does not match the requested record")
            raise RegistryConflict(f"different record already exists for {target.stem}")
        cleanup = (
            {"cleanup_status": "complete"} if existing.st_nlink == 1
            else _reconcile_pending(target, existing, receipt)
        )
        return {"persistence": "unchanged", **cleanup}

    pending = None
    try:
        with NamedTemporaryFile(dir=target.parent, prefix=".registration-", suffix=".tmp", delete=False) as file:
            pending = Path(file.name)
            identity = os.fstat(file.fileno())
            receipt = {"temporary_name": pending.name, "device": identity.st_dev, "inode": identity.st_ino}
            file.write(_record_bytes({**record, "_registration": receipt}))
            file.flush()
            os.fsync(file.fileno())
        os.link(pending, target)
    except BaseException as error:
        if pending is not None:
            try:
                pending.unlink(missing_ok=True)
            except OSError as cleanup_error:
                error.add_note(f"also could not remove temporary file {pending}: {cleanup_error}")
        raise
    return {"persistence": "created", **_cleanup_pending(pending, "complete")}


def register_pack(manifest, registry_dir=DEFAULT_REGISTRY):
    result = validate_pack(manifest)
    result["registration_status"] = "registered"
    record = {**result, "manifest": manifest, "service_definitions": deepcopy(SERVICE_DEFINITIONS)}
    try:
        target = _registry_path(registry_dir, manifest["domain_id"])
        outcome = _write_record(target, record)
    except (PersistenceError, RegistryConflict):
        raise
    except (OSError, TypeError, RuntimeError, ValueError) as error:
        message = "invalid registry path" if isinstance(error, ValueError) else "cannot persist registry record"
        details = "; ".join((str(error), *getattr(error, "__notes__", ())))
        raise PersistenceError(f"{message}: {details}") from error
    return {**result, **outcome, "record_path": str(target)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate or register a local Domain Pack")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("validate").add_argument("manifest", type=Path)
    registration = actions.add_parser("register")
    registration.add_argument("manifest", type=Path)
    registration.add_argument("--registry-dir", type=Path, default=DEFAULT_REGISTRY)
    args = parser.parse_args(argv)
    try:
        manifest = load_manifest(args.manifest)
        if args.action == "validate":
            result = validate_pack(manifest)
        else:
            result = register_pack(manifest, args.registry_dir)
    except (ManifestError, RegistryConflict, PersistenceError) as error:
        if isinstance(error, ManifestError):
            kind, validation, code = "validation", "failed", 2
            status = "not_attempted" if args.action == "validate" else "rejected"
        elif isinstance(error, RegistryConflict):
            kind, validation, status, code = "conflict", "passed", "rejected", 3
        else:
            kind, validation, status, code = "persistence", "passed", "failed", 4
        print(json.dumps({
            "error": kind, "message": str(error), "validation_status": validation,
            "registration_status": status,
        }), file=sys.stderr)
        return code
    print(json.dumps(result, indent=2))
    return 5 if result.get("cleanup_status") in ("pending", "blocked") else 0


if __name__ == "__main__":
    raise SystemExit(main())
