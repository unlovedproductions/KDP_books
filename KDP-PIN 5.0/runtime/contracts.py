from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from .identities import ManifestError, slug

MAX_JSON = 256 * 1024
MAX_FILE = 32 * 1024 * 1024
MAX_ITEMS = 64
NO_AUTHORITY = {"execution_authorized": False, "publication_authorized": False}
_PROTECTED_PATH = re.compile(
    r"(^|[./_-])(?:env|credentials?|secrets?|tokens?|id_rsa|id_ed25519)([./_-]|$)"
    r"|\.(?:pem|key|p12|pfx)$|(^|/)\.(?:ssh|aws|gnupg|config|kube|git)(/|$)", re.I,
)


class ContractError(ValueError):
    """Malformed or invalid input to a local planning contract."""


def obj(value, field, required=(), optional=()):
    if not isinstance(value, dict):
        raise ContractError(f"{field} must be an object")
    if set(required) - value.keys():
        raise ContractError(f"{field} is missing: {', '.join(sorted(set(required) - value.keys()))}")
    if value.keys() - set(required) - set(optional):
        raise ContractError(f"{field} has unexpected keys")
    return value


def array(value, field):
    if not isinstance(value, list) or len(value) > MAX_ITEMS:
        raise ContractError(f"{field} must be an array of at most {MAX_ITEMS} entries")
    return value


def text(value, field, limit=1024):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ContractError(f"{field} must be a nonblank string of at most {limit} characters")
    return value


def ident(value, field):
    try:
        return slug(value, field)
    except ManifestError as error:
        raise ContractError(str(error)) from error


def digest(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ContractError(f"{field} must be a lowercase SHA-256 digest")
    return value


def timestamp(value, field):
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value, re.ASCII):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    raise ContractError(f"{field} must be a valid UTC timestamp (YYYY-MM-DDTHH:MM:SSZ)")


def utc_now():
    return datetime.now(timezone.utc)


def choices(value, field, allowed):
    if value not in allowed:
        raise ContractError(f"{field} must be one of: {', '.join(allowed)}")
    return value


def keyed(values, key, field):
    result = {}
    for value in values:
        identity = key(value)
        if identity in result:
            raise ContractError(f"{field} contains duplicate ID: {identity}")
        result[identity] = value
    return result


def ids(values, field):
    return tuple(keyed((ident(value, field) for value in array(values, field)), lambda v: v, field))


def decode(data, field):
    def pairs_to_object(pairs):
        return dict(keyed(pairs, lambda pair: pair[0], field).values())

    def reject_constant(_):
        raise ContractError(f"{field} contains a non-JSON number")

    if len(data) > MAX_JSON:
        raise ContractError(f"{field} exceeds the {MAX_JSON}-byte JSON limit")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=pairs_to_object, parse_constant=reject_constant)
    except ContractError:
        raise
    except (ValueError, RecursionError) as error:
        raise ContractError(f"{field} is not valid UTF-8 JSON") from error


def load_json(path, field):
    path = Path(path)
    if _PROTECTED_PATH.search(str(path)) or ".." in path.parts:
        raise ContractError(f"{field} cannot use traversal or protected paths")
    try:
        with _open_file(path) as stream:
            return decode(stream.read(MAX_JSON + 1), field)
    except OSError as error:
        raise ContractError(f"cannot read {field}: {error.strerror}") from error


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def relative_path(value):
    parts = text(value, "reference path", 512).split("/")
    if (
        len(parts) > 16 or any(part in ("", ".", "..") or len(part) > 128 for part in parts)
        or "\\" in value or ":" in value or any(ord(char) < 32 for char in value)
        or _PROTECTED_PATH.search(value)
    ):
        raise ContractError("reference path must be a bounded, relative evidence path without traversal or protected names")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ContractError("reference path must be valid UTF-8") from error
    return value


def _open_file(path, parent=None):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ContractError("not a regular single-link file")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


@dataclass(frozen=True)
class EvidenceRef:
    id: str
    path: str
    sha256: str

    @classmethod
    def parse(cls, value, field):
        obj(value, field, ("id", "path", "sha256"))
        return cls(ident(value["id"], f"{field}.id"), relative_path(value["path"]), digest(value["sha256"], f"{field}.sha256"))


@dataclass(frozen=True)
class ArtifactRef(EvidenceRef):
    revision: str

    @classmethod
    def parse(cls, value, field):
        obj(value, field, ("id", "path", "sha256", "revision"))
        ref = EvidenceRef.parse({k: value[k] for k in ("id", "path", "sha256")}, field)
        return cls(ref.id, ref.path, ref.sha256, text(value["revision"], f"{field}.revision", 128))


def refs(values, field, kind):
    return tuple(keyed((kind.parse(value, field) for value in array(values, field)), lambda r: r.id, field).values())


@dataclass(frozen=True)
class Scope:
    domain_id: str
    plan_id: str
    task_id: str
    pack_version: str
    configuration_sha256: str
    plan_sha256: str

    @classmethod
    def parse(cls, value):
        obj(value, "scope", (
            "domain_id", "plan_id", "task_id", "pack_version", "configuration_sha256", "plan_sha256",
        ))
        return cls(
            *(ident(value[key], f"scope.{key}") for key in ("domain_id", "plan_id", "task_id")),
            text(value["pack_version"], "scope.pack_version", 32),
            digest(value["configuration_sha256"], "scope.configuration_sha256"),
            digest(value["plan_sha256"], "scope.plan_sha256"),
        )


class EvidenceRoot:
    """Read only regular single-link files via no-follow directory descriptors (Linux)."""

    def __init__(self, path):
        path = Path(path).absolute()
        if path.anchor != "/" or ".." in path.parts or path == Path("/") or _PROTECTED_PATH.search(str(path)):
            raise ContractError("evidence root must be a dedicated absolute directory without traversal or protected names")
        self.path = path
        self.fd = None

    @staticmethod
    def _open_dir(parent, path):
        return os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)

    def __enter__(self):
        fd = self._open_dir(None, "/")
        try:
            for part in self.path.parts[1:]:
                child = self._open_dir(fd, part)
                os.close(fd)
                fd = child
        except OSError as error:
            os.close(fd)
            raise ContractError(f"cannot open evidence root without following links: {error.strerror}") from error
        self.fd = fd
        return self

    def __exit__(self, *_):
        os.close(self.fd)
        self.fd = None

    def check(self, ref, *, capture=False):
        parts = relative_path(ref.path).split("/")
        fd = os.dup(self.fd)
        try:
            for part in parts[:-1]:
                child = self._open_dir(fd, part)
                os.close(fd)
                fd = child
            with _open_file(parts[-1], fd) as stream:
                before = os.fstat(stream.fileno())
                limit = MAX_JSON if capture else MAX_FILE
                if before.st_size > limit:
                    raise ContractError(f"file exceeds the {limit}-byte limit")
                hashed, size, data = hashlib.sha256(), 0, bytearray()
                while chunk := stream.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise ContractError(f"file exceeds the {limit}-byte limit")
                    hashed.update(chunk)
                    if capture:
                        data.extend(chunk)
                after = os.fstat(stream.fileno())
                if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                    after.st_size, after.st_mtime_ns, after.st_ctime_ns,
                ) or size != before.st_size:
                    raise ContractError("file changed while reading")
                if hashed.hexdigest() != ref.sha256:
                    raise ContractError("SHA-256 mismatch; provide the exact referenced bytes")
                return bytes(data)
        except (OSError, ContractError) as error:
            detail = error.strerror if isinstance(error, OSError) else str(error)
            raise ContractError(f"{ref.id} ({ref.path}): {detail}") from error
        finally:
            os.close(fd)
