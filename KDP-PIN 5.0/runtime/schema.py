import re

from .identities import ManifestError, scoped_identity, slug
from .services import SERVICE_DEFINITIONS

SECTIONS = (
    "workflows", "tool_requirements", "evidence_requirements", "scoring_rules",
    "quality_gates", "approval_rules", "output_contracts", "commands", "success_metrics",
)
VERSION = re.compile(r"(0|[1-9][0-9]{0,8})(\.(0|[1-9][0-9]{0,8})){2}")
SOURCE_REF = re.compile(r"[A-Za-z][A-Za-z0-9_-]*:[A-Za-z0-9][A-Za-z0-9_-]*")


def _object(value, required, field, optional=()):
    if not isinstance(value, dict):
        raise ManifestError(f"{field} must be an object")
    keys = value.keys()
    missing = set(required) - keys
    unknown = keys - set(required) - set(optional)
    if missing:
        raise ManifestError(f"{field} is missing: {', '.join(sorted(missing))}")
    if unknown:
        raise ManifestError(f"{field} has unexpected keys: {', '.join(sorted(map(str, unknown)))}")


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ManifestError(f"{field} must be a nonblank string")


def _items(value, field):
    if not isinstance(value, list) or not value:
        raise ManifestError(f"{field} must be a nonempty array")
    return value


def _unique(values, field):
    if len(set(values)) != len(values):
        raise ManifestError(f"{field} contains duplicate entries")


def _agent_ref(value, field, namespaces, agents):
    identity = scoped_identity(value, namespaces, field)
    if identity not in agents:
        raise ManifestError(f"{field} has unresolved agent reference: {identity}")
    return identity


def _agent_refs(value, field, namespaces, agents):
    refs = [_agent_ref(ref, field, namespaces, agents) for ref in _items(value, field)]
    _unique(refs, field)


def _declaration(item, field, namespaces, agents):
    _object(item, ("id", "summary"), field, ("source_refs", "agent_ids"))
    identity = scoped_identity(item["id"], namespaces, f"{field}.id")
    _text(item["summary"], f"{field}.summary")
    if "source_refs" in item:
        refs = _items(item["source_refs"], f"{field}.source_refs")
        if any(not isinstance(ref, str) or not SOURCE_REF.fullmatch(ref) for ref in refs):
            raise ManifestError(f"{field}.source_refs must contain source:locator labels")
        _unique(refs, f"{field}.source_refs")
    if "agent_ids" in item:
        _agent_refs(item["agent_ids"], f"{field}.agent_ids", namespaces, agents)
    return identity


def _services(bindings, domain, namespaces, agents):
    _object(bindings, SERVICE_DEFINITIONS, "service_bindings")
    bound = {}
    for role, definition in SERVICE_DEFINITIONS.items():
        field = f"service_bindings.{role}"
        binding = bindings[role]
        _object(binding, ("agent_id", "domain_id", "implementation"), field)
        if binding["domain_id"] != domain:
            raise ManifestError(f"{field}.domain_id must match the containing pack")
        bound[role] = _agent_ref(binding["agent_id"], f"{field}.agent_id", namespaces, agents)
        if binding["implementation"] != definition["id"]:
            raise ManifestError(f"{field}.implementation must name {definition['id']}")
    if len(set(bound.values())) != len(bound):
        raise ManifestError("Documentation and Recovery must bind distinct agent identities")
    for role, identity in bound.items():
        if [agent for agent, kind in agents.items() if kind == role] != [identity]:
            raise ManifestError(f"service_bindings.{role} must bind the pack's sole {role} agent")


def validate_manifest(manifest, *, reserved_namespaces=(), local_aliases=()):
    """Validate I02/P1047 data; aliases are supplied by local policy, never the manifest."""
    _object(manifest, (
        "schema_version", "domain_id", "name", "version", "description", "agent_profiles",
        "squad_definitions", "memory_namespace", "service_bindings", *SECTIONS,
    ), "manifest")
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        raise ManifestError("schema_version must be 1")
    domain = slug(manifest["domain_id"], "domain_id")
    namespaces = (domain, *local_aliases)
    if domain in reserved_namespaces:
        raise ManifestError(f"domain_id is a reserved identity namespace: {domain}")
    if manifest["memory_namespace"] != domain:
        raise ManifestError("memory_namespace must match domain_id")
    version = manifest["version"]
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise ManifestError("version must be a numeric major.minor.patch string")
    for field in ("name", "description"):
        _text(manifest[field], field)

    identities = []
    agents = {}
    for index, profile in enumerate(_items(manifest["agent_profiles"], "agent_profiles")):
        field = f"agent_profiles[{index}]"
        _object(profile, ("id", "name", "role"), field)
        identity = scoped_identity(profile["id"], namespaces, f"{field}.id")
        _text(profile["name"], f"{field}.name")
        agents[identity] = slug(profile["role"], f"{field}.role")
        identities.append(identity)
    _unique(identities, "agent_profiles")

    for index, squad in enumerate(_items(manifest["squad_definitions"], "squad_definitions")):
        field = f"squad_definitions[{index}]"
        _object(squad, ("id", "name", "members"), field)
        identities.append(scoped_identity(squad["id"], namespaces, f"{field}.id"))
        _text(squad["name"], f"{field}.name")
        _agent_refs(squad["members"], f"{field}.members", namespaces, agents)

    _services(manifest["service_bindings"], domain, namespaces, agents)
    for section in SECTIONS:
        for index, item in enumerate(_items(manifest[section], section)):
            identities.append(_declaration(item, f"{section}[{index}]", namespaces, agents))
    _unique(identities, "manifest identities")
