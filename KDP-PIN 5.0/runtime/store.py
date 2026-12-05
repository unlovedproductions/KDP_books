"""Local operational store for plans, handoffs, and checkpoints.

This is bounded SQLite persistence for caller-selected local paths. It is not a
Recovery Agent, executor, semantic-memory system, or multi-user access control.
Digests detect local corruption and mismatch within the caller's trust boundary;
they are not signatures against a hostile process that can rewrite both payload
and digest. One logical writer is assumed; locked/busy databases yield a bounded
error without background retry. Power-loss durability and backup recovery are
not claimed from application-level rollback tests alone.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import stat

from .contracts import (
    ContractError, NO_AUTHORITY, Scope, decode, fingerprint, ident, text, utc_now,
)
from .identities import ManifestError
from .plan import PlanningBlocked, create_plan
from .records import (
    Checkpoint, Handoff, review_checkpoint, validate_handoff, validate_handoff_structure,
)
from .register import validate_pack

SCHEMA_VERSION = 1
STORE_KIND = "kdp-pin-operational-store"
BUSY_TIMEOUT_MS = 100
MAX_PAYLOAD = 256 * 1024
RECORD_TYPES = ("plan", "handoff", "checkpoint")

_DDL = """
CREATE TABLE meta (
    key TEXT PRIMARY KEY NOT NULL,
    value TEXT NOT NULL
);
CREATE TABLE records (
    domain_id TEXT NOT NULL,
    record_type TEXT NOT NULL CHECK (record_type IN ('plan', 'handoff', 'checkpoint')),
    record_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    task_id TEXT NOT NULL,
    plan_id TEXT NOT NULL,
    plan_revision INTEGER NOT NULL CHECK (plan_revision >= 1),
    pack_version TEXT NOT NULL,
    configuration_sha256 TEXT NOT NULL,
    plan_sha256 TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    payload_digest TEXT NOT NULL,
    stored_at TEXT NOT NULL,
    PRIMARY KEY (domain_id, record_type, record_id, revision)
);
CREATE TABLE latest (
    domain_id TEXT NOT NULL,
    record_type TEXT NOT NULL,
    record_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    PRIMARY KEY (domain_id, record_type, record_id),
    FOREIGN KEY (domain_id, record_type, record_id, revision)
        REFERENCES records (domain_id, record_type, record_id, revision)
);
CREATE INDEX records_by_domain ON records (domain_id, record_type, record_id, revision);
"""


class StoreError(ValueError):
    """Invalid store access, missing store, or storage failure."""


class StoreConflict(StoreError):
    """Conflicting or stale revision for a local record identity."""


class StoreBusy(StoreError):
    """The local database is locked or busy; no background retry is performed."""


class SchemaUnsupported(StoreError):
    """The store schema version is not supported by this runtime."""


class ReconstructionMismatch(StoreError):
    """Saved plan inputs no longer reconstruct to the stored fingerprints."""


def _canonical_digest(value):
    raw = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_PAYLOAD:
        raise ContractError(f"record payload exceeds the {MAX_PAYLOAD}-byte JSON limit")
    return fingerprint(value), raw.decode("utf-8")


def _iso(clock):
    return clock().strftime("%Y-%m-%dT%H:%M:%SZ")


def _symlink_in_parents(path):
    current = Path("/")
    for part in Path(path).parts[1:]:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _resolve_db_path(path, *, must_exist):
    path = Path(path).absolute()
    if ".." in path.parts or path == Path("/"):
        raise StoreError("database path must be an absolute local path without traversal")
    parent = path.parent
    if not parent.exists():
        raise StoreError("database parent directory must already exist")
    if _symlink_in_parents(parent):
        raise StoreError("database parent directory must not use symlinks or traversal")
    try:
        if parent.resolve(strict=True) != parent:
            raise StoreError("database parent directory must not use symlinks or traversal")
    except OSError as error:
        raise StoreError("database parent directory must already exist") from error
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file():
            raise StoreError("database destination must be a regular non-symlink file when present")
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise StoreError("database destination must be a regular single-link file")
    elif must_exist:
        raise StoreError("operational store does not exist at the given path")
    return path


def _looks_like_store(path):
    try:
        with open(path, "rb") as stream:
            return stream.read(16).startswith(b"SQLite format 3")
    except OSError:
        return False


def _connect(path, *, readonly, create=False):
    path = _resolve_db_path(path, must_exist=not create)
    try:
        if readonly:
            connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=BUSY_TIMEOUT_MS / 1000)
        else:
            connection = sqlite3.connect(str(path), timeout=BUSY_TIMEOUT_MS / 1000)
    except sqlite3.OperationalError as error:
        message = str(error).lower()
        if "locked" in message or "busy" in message:
            raise StoreBusy(f"database is locked or busy: {error}") from error
        raise StoreError(f"cannot open operational store: {error}") from error
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(f"PRAGMA busy_timeout = {int(BUSY_TIMEOUT_MS)}")
    return connection


def _meta(connection):
    try:
        return {row["key"]: row["value"] for row in connection.execute("SELECT key, value FROM meta")}
    except sqlite3.OperationalError as error:
        raise _map_sqlite(error) from error
    except sqlite3.DatabaseError as error:
        raise StoreError(f"store meta is unreadable: {error}") from error


def _require_schema(connection):
    meta = _meta(connection)
    if meta.get("store_kind") != STORE_KIND:
        raise StoreError("file is not a KDP-PIN operational store")
    try:
        version = int(meta["schema_version"])
    except (KeyError, TypeError, ValueError) as error:
        raise SchemaUnsupported("store schema_version is missing or invalid") from error
    if version != SCHEMA_VERSION:
        raise SchemaUnsupported(
            f"unsupported store schema_version {version}; this runtime supports {SCHEMA_VERSION}"
        )
    return meta


@contextmanager
def _transaction(connection):
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def _map_sqlite(error):
    message = str(error).lower()
    if "locked" in message or "busy" in message:
        return StoreBusy(f"database is locked or busy: {error}")
    return StoreError(f"storage failure: {error}")


def initialize_store(path, *, clock=utc_now):
    """Create a new operational store, or reopen a compatible one non-destructively."""
    path = _resolve_db_path(Path(path).absolute(), must_exist=False)
    if path.exists():
        if not _looks_like_store(path):
            raise StoreError("refusing to overwrite an unrelated existing file")
        connection = _connect(path, readonly=True)
        try:
            meta = _require_schema(connection)
        finally:
            connection.close()
        return {
            "status": "already-initialized",
            "schema_version": int(meta["schema_version"]),
            "store_kind": STORE_KIND,
            "path": str(path),
            "created_at": meta.get("created_at"),
            "outcome": "compatible-store-reopened-without-modification",
            **NO_AUTHORITY,
        }
    connection = _connect(path, readonly=False, create=True)
    try:
        try:
            with _transaction(connection):
                connection.executescript(_DDL)
                created = _iso(clock)
                connection.execute(
                    "INSERT INTO meta(key, value) VALUES (?, ?), (?, ?), (?, ?)",
                    ("store_kind", STORE_KIND, "schema_version", str(SCHEMA_VERSION), "created_at", created),
                )
        except sqlite3.Error as error:
            raise _map_sqlite(error) from error
        return {
            "status": "created",
            "schema_version": SCHEMA_VERSION,
            "store_kind": STORE_KIND,
            "path": str(path),
            "created_at": created,
            "outcome": "new-operational-store",
            **NO_AUTHORITY,
        }
    except Exception:
        connection.close()
        if path.exists():
            try:
                path.unlink()
            except OSError:
                pass
        raise
    finally:
        connection.close()


@contextmanager
def open_store(path, *, readonly=False):
    """Open an initialized store. Read-only opens never create or migrate."""
    connection = _connect(path, readonly=readonly, create=False)
    try:
        _require_schema(connection)
        yield connection
    finally:
        connection.close()


def _require_stored_positive_revision(value, field):
    """Validate a stored or decoded revision before conversion, comparison, or return.

    Operational record, latest-pointer, and parent-plan revisions must be exact
    positive integers. Reject floats (including integral-looking JSON values such
    as 1.0), strings, bools, null, zero, negatives, and other unsupported types.
    Validate the value Python actually received from SQLite or JSON decoding;
    SQLite INTEGER affinity alone does not guarantee every stored value is an
    integer. Caller-supplied API revisions continue to use
    `_normalize_positive_revision` / `_normalize_expected_previous`.
    """
    if type(value) is not int or value < 1:
        raise StoreError(
            f"stored {field} is not a positive integer; "
            "refusing conversion, comparison, parent selection, or return as valid metadata"
        )
    return value


def _latest_revision(connection, domain_id, record_type, record_id):
    row = connection.execute(
        "SELECT revision FROM latest WHERE domain_id = ? AND record_type = ? AND record_id = ?",
        (domain_id, record_type, record_id),
    ).fetchone()
    if row is None:
        return None
    return _require_stored_positive_revision(row["revision"], "latest.revision")


def _get_row(connection, domain_id, record_type, record_id, revision):
    row = connection.execute(
        """
        SELECT * FROM records
        WHERE domain_id = ? AND record_type = ? AND record_id = ? AND revision = ?
        """,
        (domain_id, record_type, record_id, revision),
    ).fetchone()
    if row is None:
        raise StoreError(
            f"missing {record_type} record {record_id!r} revision {revision} in domain {domain_id!r}"
        )
    return row


def _decode_payload(row):
    payload = decode(row["payload_json"].encode("utf-8"), "stored payload")
    digest, _ = _canonical_digest(payload)
    if digest != row["payload_digest"]:
        raise StoreError("stored payload digest mismatch; refusing automatic repair")
    return payload


def _record_metadata(row):
    return {
        "domain_id": row["domain_id"],
        "record_type": row["record_type"],
        "record_id": row["record_id"],
        "revision": _require_stored_positive_revision(row["revision"], "revision"),
        "task_id": row["task_id"],
        "plan_id": row["plan_id"],
        "plan_revision": _require_stored_positive_revision(row["plan_revision"], "plan_revision"),
        "pack_version": row["pack_version"],
        "configuration_sha256": row["configuration_sha256"],
        "plan_sha256": row["plan_sha256"],
        "payload_digest": row["payload_digest"],
        "stored_at": row["stored_at"],
    }


def _normalize_expected_previous(value):
    if value is None:
        return None
    if type(value) is not int:
        raise ContractError("expected_previous_revision must be a non-negative integer or omitted")
    if value < 0:
        raise ContractError("expected_previous_revision must be a non-negative integer or omitted")
    return value


def _normalize_positive_revision(value, field):
    if type(value) is not int or value < 1:
        raise ContractError(f"{field} must be a positive integer")
    return value


def _canonical_equal(left, right):
    return _canonical_digest(left)[0] == _canonical_digest(right)[0]


def _find_row(connection, domain_id, record_type, record_id, revision):
    return connection.execute(
        """
        SELECT * FROM records
        WHERE domain_id = ? AND record_type = ? AND record_id = ? AND revision = ?
        """,
        (domain_id, record_type, record_id, revision),
    ).fetchone()


def _scope_metadata_errors(row, scope):
    expected = {
        "domain_id": scope.domain_id,
        "task_id": scope.task_id,
        "plan_id": scope.plan_id,
        "pack_version": scope.pack_version,
        "configuration_sha256": scope.configuration_sha256,
        "plan_sha256": scope.plan_sha256,
    }
    return [
        f"stored metadata {field} does not match payload"
        for field, value in expected.items()
        if row[field] != value
    ]


def _parent_binding_errors(parent, *, domain_id, scope, plan_revision):
    if not isinstance(parent, dict):
        return ["stored payload is missing parent_plan binding"]
    expected = {
        "domain_id": domain_id,
        "plan_id": scope.plan_id,
        "plan_revision": plan_revision,
        "plan_sha256": scope.plan_sha256,
        "configuration_sha256": scope.configuration_sha256,
        "pack_version": scope.pack_version,
        "task_id": scope.task_id,
    }
    errors = []
    for field, value in expected.items():
        actual = parent.get(field)
        if field == "plan_revision":
            if type(actual) is not int or actual < 1:
                errors.append("stored parent_plan.plan_revision is invalid")
                continue
        if actual != value:
            errors.append(f"stored parent_plan.{field} does not match record binding")
    return errors


def _assert_plan_payload_bindings(row, payload):
    if not isinstance(payload, dict) or payload.get("kind") != "saved-plan":
        raise StoreError("stored plan payload kind mismatch")
    if payload.get("schema_version") != 1:
        raise StoreError("unsupported saved plan payload schema")
    try:
        scope = Scope.parse(payload["scope"])
    except (ContractError, KeyError, TypeError) as error:
        raise StoreError(f"stored plan payload scope is invalid: {error}") from error
    revision = _require_stored_positive_revision(row["revision"], "revision")
    plan_revision = _require_stored_positive_revision(row["plan_revision"], "plan_revision")
    errors = _scope_metadata_errors(row, scope)
    if row["record_id"] != scope.plan_id:
        errors.append("stored plan record_id does not match payload scope")
    if revision != plan_revision:
        errors.append("stored plan revision does not match plan_revision metadata")
    if errors:
        raise StoreError("; ".join(dict.fromkeys(errors)))
    return scope


def _assert_row_consistent(connection, row, payload, *, recipes=None):
    record_type = row["record_type"]
    _require_stored_positive_revision(row["revision"], "revision")
    row_plan_revision = _require_stored_positive_revision(row["plan_revision"], "plan_revision")
    if record_type == "plan":
        scope = _assert_plan_payload_bindings(row, payload)
        reconstruction = None
        if recipes is not None:
            reconstruction = reconstruct_plan(payload, recipes)
            if not _canonical_equal(payload.get("plan"), reconstruction["plan"]):
                raise ReconstructionMismatch(
                    "generated-plan snapshot inconsistent with reconstruction"
                )
            if not _canonical_equal(payload.get("scope"), reconstruction["scope"]):
                raise ReconstructionMismatch(
                    "saved plan scope inconsistent with reconstruction"
                )
        return {"scope": scope, "reconstruction": reconstruction}
    if record_type == "handoff":
        if not isinstance(payload, dict) or payload.get("kind") != "saved-handoff":
            raise StoreError("stored handoff payload kind mismatch")
        if payload.get("schema_version") != 1:
            raise StoreError("unsupported saved handoff payload schema")
        try:
            handoff = Handoff.parse(payload["record"])
        except (ContractError, KeyError, TypeError) as error:
            raise StoreError(f"stored handoff payload is invalid: {error}") from error
        errors = _scope_metadata_errors(row, handoff.scope)
        if row["record_id"] != handoff.handoff_id:
            errors.append("stored handoff record_id does not match payload")
        errors.extend(
            _parent_binding_errors(
                payload.get("parent_plan"),
                domain_id=row["domain_id"],
                scope=handoff.scope,
                plan_revision=row_plan_revision,
            )
        )
        if errors:
            raise StoreError("; ".join(dict.fromkeys(errors)))
        parent_row, parent_payload = _require_parent_plan(
            connection, row["domain_id"], handoff.scope, row_plan_revision,
        )
        return {"handoff": handoff, "parent_row": parent_row, "parent_payload": parent_payload}
    if record_type == "checkpoint":
        if not isinstance(payload, dict) or payload.get("kind") != "saved-checkpoint":
            raise StoreError("stored checkpoint payload kind mismatch")
        if payload.get("schema_version") != 1:
            raise StoreError("unsupported saved checkpoint payload schema")
        try:
            checkpoint = Checkpoint.parse(payload["record"])
        except (ContractError, KeyError, TypeError) as error:
            raise StoreError(f"stored checkpoint payload is invalid: {error}") from error
        errors = _scope_metadata_errors(row, checkpoint.scope)
        if row["record_id"] != checkpoint.checkpoint_id:
            errors.append("stored checkpoint record_id does not match payload")
        errors.extend(
            _parent_binding_errors(
                payload.get("parent_plan"),
                domain_id=row["domain_id"],
                scope=checkpoint.scope,
                plan_revision=row_plan_revision,
            )
        )
        if errors:
            raise StoreError("; ".join(dict.fromkeys(errors)))
        parent_row, parent_payload = _require_parent_plan(
            connection, row["domain_id"], checkpoint.scope, row_plan_revision,
        )
        return {
            "checkpoint": checkpoint,
            "parent_row": parent_row,
            "parent_payload": parent_payload,
        }
    raise StoreError(f"unsupported stored record_type {record_type!r}")


def _insert_record(connection, *, domain_id, record_type, record_id, revision, task_id, plan_id,
                   plan_revision, pack_version, configuration_sha256, plan_sha256, payload, stored_at):
    digest, payload_json = _canonical_digest(payload)
    try:
        connection.execute(
            """
            INSERT INTO records (
                domain_id, record_type, record_id, revision, task_id, plan_id, plan_revision,
                pack_version, configuration_sha256, plan_sha256, payload_json, payload_digest, stored_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                domain_id, record_type, record_id, revision, task_id, plan_id, plan_revision,
                pack_version, configuration_sha256, plan_sha256, payload_json, digest, stored_at,
            ),
        )
        connection.execute(
            """
            INSERT INTO latest (domain_id, record_type, record_id, revision)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(domain_id, record_type, record_id) DO UPDATE SET revision = excluded.revision
            """,
            (domain_id, record_type, record_id, revision),
        )
    except sqlite3.IntegrityError as error:
        raise StoreConflict(f"conflicting record identity or revision: {error}") from error
    return digest


def _next_revision(connection, domain_id, record_type, record_id, expected_previous_revision):
    latest = _latest_revision(connection, domain_id, record_type, record_id)
    if latest is None:
        if expected_previous_revision not in (None, 0):
            raise StoreConflict("cannot create a first revision while expecting a previous revision")
        return 1, "created"
    if expected_previous_revision is None:
        raise StoreConflict(
            f"{record_type} {record_id!r} already exists at revision {latest}; "
            "supply expected_previous_revision to advance, or repeat the identical save"
        )
    if expected_previous_revision != latest:
        raise StoreConflict(f"stale expected revision {expected_previous_revision}; latest is {latest}")
    return latest + 1, "new-revision"


def _idempotent_existing(connection, domain_id, record_type, record_id, revision, payload,
                         *, recipes=None):
    row = _get_row(connection, domain_id, record_type, record_id, revision)
    existing = _decode_payload(row)
    # Refuse to treat a corrupted existing row as a successful identical retry.
    _assert_row_consistent(connection, row, existing, recipes=recipes)
    digest, _ = _canonical_digest(payload)
    # Compare canonical digests only: JSON round-trips list-ify tuples without changing meaning.
    if digest != row["payload_digest"] or not _canonical_equal(payload, existing):
        raise StoreConflict(f"conflicting payload for {record_type} {record_id!r} revision {revision}")
    metadata = _record_metadata(row)
    binding_errors = _scope_metadata_errors(row, Scope.parse(
        existing["scope"] if record_type == "plan" else existing["record"]["scope"]
    ))
    if binding_errors:
        raise StoreError("; ".join(binding_errors))
    return {
        "status": "already-present",
        "outcome": "identical-retry",
        "record": metadata,
        "payload": existing,
        **NO_AUTHORITY,
        "provenance": {
            "storage": "local operational sqlite record; not executed work",
            "idempotency": (
                "local record-write property only; does not prove an external action is safe to repeat"
            ),
        },
    }


def _save_versioned(connection, *, domain_id, record_type, record_id, scope, plan_revision, payload,
                    expected_previous_revision, clock, extra=None, plan_revision_is_self=False,
                    recipes=None):
    expected = _normalize_expected_previous(expected_previous_revision)
    latest = _latest_revision(connection, domain_id, record_type, record_id)
    if latest is not None and expected in (None, latest):
        try:
            result = _idempotent_existing(
                connection, domain_id, record_type, record_id, latest, payload, recipes=recipes,
            )
            if extra:
                result.update(extra)
            return result
        except StoreConflict:
            if expected is None:
                raise
    if expected is not None:
        intended = expected + 1
        existing = _find_row(connection, domain_id, record_type, record_id, intended)
        if existing is not None:
            result = _idempotent_existing(
                connection, domain_id, record_type, record_id, intended, payload, recipes=recipes,
            )
            if extra:
                result.update(extra)
            return result
    revision, outcome = _next_revision(
        connection, domain_id, record_type, record_id, expected,
    )
    bound_plan_revision = revision if plan_revision_is_self else _normalize_positive_revision(
        plan_revision, "plan_revision",
    )
    stored_at = _iso(clock)
    digest = _insert_record(
        connection,
        domain_id=domain_id,
        record_type=record_type,
        record_id=record_id,
        revision=revision,
        task_id=scope.task_id,
        plan_id=scope.plan_id,
        plan_revision=bound_plan_revision,
        pack_version=scope.pack_version,
        configuration_sha256=scope.configuration_sha256,
        plan_sha256=scope.plan_sha256,
        payload=payload,
        stored_at=stored_at,
    )
    result = {
        "status": outcome,
        "outcome": f"saved-{record_type}" if outcome == "created" else f"saved-{record_type}-revision",
        "record": {
            "domain_id": domain_id,
            "record_type": record_type,
            "record_id": record_id,
            "revision": revision,
            "task_id": scope.task_id,
            "plan_id": scope.plan_id,
            "plan_revision": bound_plan_revision,
            "pack_version": scope.pack_version,
            "configuration_sha256": scope.configuration_sha256,
            "plan_sha256": scope.plan_sha256,
            "payload_digest": digest,
            "stored_at": stored_at,
        },
        "payload": payload,
        **NO_AUTHORITY,
        "provenance": payload["provenance"],
    }
    if extra:
        result.update(extra)
    return result


def save_plan(connection, request, manifests, recipes, *, expected_previous_revision=None, clock=utc_now):
    """Validate and persist an immutable plan snapshot with reconstruction inputs."""
    plan = create_plan(request, manifests, recipes)
    domain_id = plan.scope.domain_id
    packs = {manifest["domain_id"]: manifest for manifest in manifests}
    manifest = packs[domain_id]
    validate_pack(manifest)
    payload = {
        "kind": "saved-plan",
        "statement": "This is a saved plan snapshot, not executed work.",
        "schema_version": 1,
        "request": request,
        "manifest": manifest,
        "plan": plan.to_dict(),
        "scope": asdict(plan.scope),
        "reconstruction": {
            "planner_schema": 1,
            "configuration_sha256": plan.scope.configuration_sha256,
            "plan_sha256": plan.scope.plan_sha256,
        },
        "provenance": {
            "storage": "local operational sqlite record; not executed work",
            "checked": "create_plan validation and configuration/plan fingerprints",
            "not_verified": ["execution", "publication", "agent launch"],
        },
    }
    try:
        with _transaction(connection):
            return _save_versioned(
                connection,
                domain_id=domain_id,
                record_type="plan",
                record_id=plan.scope.plan_id,
                scope=plan.scope,
                plan_revision=0,
                payload=payload,
                expected_previous_revision=expected_previous_revision,
                clock=clock,
                plan_revision_is_self=True,
                recipes=recipes,
            )
    except sqlite3.Error as error:
        raise _map_sqlite(error) from error


def _require_parent_plan(connection, domain_id, scope, plan_revision):
    plan_revision = _normalize_positive_revision(plan_revision, "plan_revision")
    row = _get_row(connection, domain_id, "plan", scope.plan_id, plan_revision)
    payload = _decode_payload(row)
    saved_scope = _assert_plan_payload_bindings(row, payload)
    if saved_scope != scope:
        raise ContractError("record scope does not match the saved parent plan")
    if (
        row["domain_id"] != domain_id
        or row["pack_version"] != scope.pack_version
        or row["configuration_sha256"] != scope.configuration_sha256
        or row["plan_sha256"] != scope.plan_sha256
        or row["task_id"] != scope.task_id
        or row["plan_id"] != scope.plan_id
    ):
        raise ContractError("record binding does not match the saved parent plan identity")
    return row, payload


def _checkpoint_dict(checkpoint):
    def prior(action, evidence_key):
        item = {"step_id": action.step_id}
        if action.evidence_id is not None:
            item[evidence_key] = action.evidence_id
        return item

    data = {
        "checkpoint_id": checkpoint.checkpoint_id,
        "schema_version": checkpoint.schema_version,
        "scope": asdict(checkpoint.scope),
        "captured_at": checkpoint.captured_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "artifacts": [asdict(item) for item in checkpoint.artifacts],
        "evidence": [asdict(item) for item in checkpoint.evidence],
        "confirmed_actions": [prior(item, "outcome_evidence_id") for item in checkpoint.confirmed_actions],
        "pending_actions": list(checkpoint.pending_actions),
        "uncertain_actions": [prior(item, "reconciliation_evidence_id") for item in checkpoint.uncertain_actions],
        "authorizations": [
            {key: value for key, value in asdict(item).items() if value is not None}
            for item in checkpoint.authorizations
        ],
        "blockers": list(checkpoint.blockers),
    }
    if checkpoint.last_known_good is not None:
        data["last_known_good"] = checkpoint.last_known_good
    return data


def save_handoff(connection, handoff_value, *, domain_id, plan_revision, recipes,
                 expected_previous_revision=None, manifests=None, evidence_root=None, clock=utc_now):
    """Persist a typed handoff bound to an existing saved plan. Does not acknowledge."""
    domain_id = ident(domain_id, "domain_id")
    plan_revision = _normalize_positive_revision(plan_revision, "plan_revision")
    handoff = Handoff.parse(handoff_value)
    if handoff.scope.domain_id != domain_id:
        raise ContractError("handoff domain_id does not match the explicit storage domain")
    try:
        with _transaction(connection):
            _parent_row, parent_payload = _require_parent_plan(
                connection, domain_id, handoff.scope, plan_revision,
            )
            if manifests is not None:
                packs = {manifest["domain_id"]: manifest for manifest in manifests}
                if domain_id not in packs:
                    raise ContractError("manifest for the storage domain is required")
                manifest = packs[domain_id]
            else:
                manifest = parent_payload["manifest"]
            plan = create_plan(parent_payload["request"], [manifest], recipes)
            if evidence_root is not None:
                checked = validate_handoff(handoff, plan, manifest, evidence_root)
                evidence_files = checked["provenance"]["evidence_files"]
                checked_text = checked["provenance"]["checked"]
                not_verified = list(checked["provenance"]["not_verified"])
            else:
                checked = validate_handoff_structure(handoff, plan, manifest)
                evidence_files = (
                    "evidence-file contents were not verified during this save; "
                    "checked file digests are not claimed"
                )
                checked_text = checked["provenance"]["checked"]
                not_verified = list(checked["provenance"]["not_verified"])
            payload = {
                "kind": "saved-handoff",
                "statement": "Saved handoff record; acknowledgment is not authenticated acceptance.",
                "schema_version": 1,
                "record": asdict(handoff),
                "parent_plan": {
                    "domain_id": domain_id,
                    "plan_id": handoff.scope.plan_id,
                    "plan_revision": int(plan_revision),
                    "plan_sha256": handoff.scope.plan_sha256,
                    "configuration_sha256": handoff.scope.configuration_sha256,
                    "pack_version": handoff.scope.pack_version,
                    "task_id": handoff.scope.task_id,
                },
                "provenance": {
                    "acknowledgment": checked["provenance"]["acknowledgment"],
                    "artifacts_and_evidence": (
                        "bounded references and digests only; bodies are not copied into the store"
                    ),
                    "checked": checked_text,
                    "evidence_files": evidence_files,
                    "not_verified": not_verified,
                },
            }
            return _save_versioned(
                connection,
                domain_id=domain_id,
                record_type="handoff",
                record_id=handoff.handoff_id,
                scope=handoff.scope,
                plan_revision=plan_revision,
                payload=payload,
                expected_previous_revision=expected_previous_revision,
                clock=clock,
                recipes=recipes,
                extra={
                    "acknowledgment_status": (
                        "acknowledged-assertion" if handoff.acknowledgment else "proposed"
                    ),
                },
            )
    except sqlite3.Error as error:
        raise _map_sqlite(error) from error


def save_checkpoint(connection, checkpoint_value, *, domain_id, plan_revision, recipes,
                    expected_previous_revision=None, manifests=None, clock=utc_now):
    """Persist a structurally valid checkpoint without approving eligibility."""
    domain_id = ident(domain_id, "domain_id")
    plan_revision = _normalize_positive_revision(plan_revision, "plan_revision")
    checkpoint = Checkpoint.parse(checkpoint_value)
    if checkpoint.scope.domain_id != domain_id:
        raise ContractError("checkpoint domain_id does not match the explicit storage domain")
    try:
        with _transaction(connection):
            _parent_row, parent_payload = _require_parent_plan(
                connection, domain_id, checkpoint.scope, plan_revision,
            )
            if manifests is not None:
                packs = {manifest["domain_id"]: manifest for manifest in manifests}
                if domain_id not in packs:
                    raise ContractError("manifest for the storage domain is required")
                manifest = packs[domain_id]
            else:
                manifest = parent_payload["manifest"]
            plan = create_plan(parent_payload["request"], [manifest], recipes)
            if asdict(plan.scope) != asdict(checkpoint.scope):
                raise ContractError("checkpoint scope does not match reconstructed parent plan")
            payload = {
                "kind": "saved-checkpoint",
                "statement": (
                    "Saved checkpoint record; storage is not eligibility, execution authority, "
                    "or publication authority."
                ),
                "schema_version": 1,
                "record": _checkpoint_dict(checkpoint),
                "parent_plan": {
                    "domain_id": domain_id,
                    "plan_id": checkpoint.scope.plan_id,
                    "plan_revision": int(plan_revision),
                    "plan_sha256": checkpoint.scope.plan_sha256,
                    "configuration_sha256": checkpoint.scope.configuration_sha256,
                    "pack_version": checkpoint.scope.pack_version,
                    "task_id": checkpoint.scope.task_id,
                },
                "provenance": {
                    "eligibility": "not assessed at save time; fresh review is required",
                    "artifacts_and_evidence": (
                        "bounded references and digests only; bodies are not copied into the store"
                    ),
                    "uncertain_actions_and_blockers": "preserved as supplied",
                    "not_verified": [
                        "task completion", "retry candidacy", "execution", "publication",
                        "fresh evidence state",
                    ],
                },
            }
            return _save_versioned(
                connection,
                domain_id=domain_id,
                record_type="checkpoint",
                record_id=checkpoint.checkpoint_id,
                scope=checkpoint.scope,
                plan_revision=plan_revision,
                payload=payload,
                expected_previous_revision=expected_previous_revision,
                clock=clock,
                recipes=recipes,
            )
    except sqlite3.Error as error:
        raise _map_sqlite(error) from error


def list_records(connection, domain_id):
    domain_id = ident(domain_id, "domain_id")
    rows = connection.execute(
        """
        SELECT r.* FROM records r
        INNER JOIN latest l
          ON l.domain_id = r.domain_id
         AND l.record_type = r.record_type
         AND l.record_id = r.record_id
         AND l.revision = r.revision
        WHERE r.domain_id = ?
        ORDER BY r.record_type, r.record_id
        """,
        (domain_id,),
    ).fetchall()
    return {
        "status": "listed",
        "domain_id": domain_id,
        "records": [_record_metadata(row) for row in rows],
        **NO_AUTHORITY,
        "provenance": {
            "storage": "latest revision metadata only; payloads not expanded",
            "validation": (
                "metadata inventory only; listed records did not undergo full payload "
                "or reconstruction validation"
            ),
            "isolation": (
                "logical domain isolation inside a local store; "
                "not authenticated multi-user access control"
            ),
        },
    }


def reconstruct_plan(payload, recipes):
    if not isinstance(payload, dict) or payload.get("kind") != "saved-plan":
        raise StoreError("payload is not a saved-plan record")
    if payload.get("schema_version") != 1:
        raise StoreError("unsupported saved plan payload schema")
    if recipes is None:
        raise StoreError("recipes are required to reconstruct a saved plan")
    request = payload["request"]
    manifest = payload["manifest"]
    validate_pack(manifest)
    try:
        plan = create_plan(request, [manifest], recipes)
    except (ContractError, PlanningBlocked, ManifestError) as error:
        raise ReconstructionMismatch(f"plan reconstruction failed: {error}") from error
    saved_scope = Scope.parse(payload["scope"])
    if plan.scope.configuration_sha256 != saved_scope.configuration_sha256:
        raise ReconstructionMismatch(
            "reconstructed configuration fingerprint differs from the saved plan snapshot"
        )
    if plan.scope.plan_sha256 != saved_scope.plan_sha256:
        raise ReconstructionMismatch(
            "reconstructed plan fingerprint differs from the saved plan snapshot"
        )
    if asdict(plan.scope) != asdict(saved_scope):
        raise ReconstructionMismatch("reconstructed plan scope differs from the saved snapshot")
    reconstructed = plan.to_dict()
    if "plan" in payload and not _canonical_equal(payload["plan"], reconstructed):
        raise ReconstructionMismatch(
            "generated-plan snapshot inconsistent with reconstruction"
        )
    return {
        "status": "compatible",
        "scope": asdict(plan.scope),
        "plan": reconstructed,
        "statement": "Reconstructed from saved request and manifest; not executed work.",
    }


def show_record(connection, domain_id, record_type, record_id, *, revision=None, recipes=None):
    domain_id = ident(domain_id, "domain_id")
    record_type = text(record_type, "record_type", 32)
    if record_type not in RECORD_TYPES:
        raise ContractError(f"record_type must be one of: {', '.join(RECORD_TYPES)}")
    record_id = ident(record_id, "record_id")
    if revision is None:
        latest = _latest_revision(connection, domain_id, record_type, record_id)
        if latest is None:
            raise StoreError(f"missing {record_type} record {record_id!r} in domain {domain_id!r}")
        revision = latest
    else:
        revision = _normalize_positive_revision(revision, "revision")
    row = _get_row(connection, domain_id, record_type, record_id, revision)
    payload = _decode_payload(row)
    if record_type == "plan" and recipes is None:
        raise StoreError("recipes are required to validate a saved plan on retrieval")
    consistent = _assert_row_consistent(connection, row, payload, recipes=recipes)
    result = {
        "status": "retrieved",
        "record": _record_metadata(row),
        "payload": payload,
        **NO_AUTHORITY,
        "provenance": {
            "storage": "local operational sqlite record",
            "digest": "verified against stored payload_digest",
            "bindings": "row metadata compared to payload identities and parent bindings",
            "evidence_files": "not required for ordinary retrieval",
            "authenticity": (
                "local consistency only; not cryptographic authenticity against a coherent rewriter"
            ),
        },
    }
    if record_type == "plan":
        result["reconstruction"] = consistent["reconstruction"]
    return result


def review_stored_checkpoint(connection, *, domain_id, checkpoint_id, plan_revision, recipes,
                             evidence_root, revision=None, clock=utc_now):
    """Fresh review of a saved checkpoint using current evidence and clock.

    Does not mutate the saved checkpoint. Never grants execution or publication authority.
    """
    domain_id = ident(domain_id, "domain_id")
    checkpoint_id = ident(checkpoint_id, "checkpoint_id")
    plan_revision = _normalize_positive_revision(plan_revision, "plan_revision")
    shown = show_record(
        connection, domain_id, "checkpoint", checkpoint_id, revision=revision, recipes=recipes,
    )
    payload = shown["payload"]
    if payload.get("kind") != "saved-checkpoint":
        raise StoreError("payload is not a saved-checkpoint record")
    parent = payload["parent_plan"]
    if parent["domain_id"] != domain_id or parent["plan_revision"] != plan_revision:
        raise ContractError("checkpoint parent plan binding does not match the requested plan revision")
    plan_shown = show_record(
        connection, domain_id, "plan", parent["plan_id"], revision=plan_revision, recipes=recipes,
    )
    if plan_shown["reconstruction"]["status"] != "compatible":
        raise ReconstructionMismatch("parent plan is not reconstructible for fresh review")
    checkpoint = Checkpoint.parse(payload["record"])
    if checkpoint.scope.plan_sha256 != parent["plan_sha256"]:
        raise ContractError("checkpoint plan digest does not match its saved parent binding")
    plan = create_plan(plan_shown["payload"]["request"], [plan_shown["payload"]["manifest"]], recipes)
    review = review_checkpoint(checkpoint, plan, evidence_root, clock=clock)
    return {
        "status": review["status"],
        "storage": {
            "checkpoint_record": shown["record"],
            "plan_record": plan_shown["record"],
            "review_mutated_store": False,
        },
        "review": review,
        "execution_authorized": False,
        "publication_authorized": False,
        "provenance": {
            "review": (
                "fresh local review against current evidence and clock; prior eligibility is not trusted"
            ),
            "storage": "saved checkpoint timestamps and payload were not mutated",
            "authority": "persistence and review never grant execution or publication authority",
        },
    }
