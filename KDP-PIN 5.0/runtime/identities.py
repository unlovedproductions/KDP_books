import re

SLUG = re.compile(r"[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*")
LOCAL_ID = re.compile(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")


class ManifestError(ValueError):
    """A manifest cannot be registered."""


def slug(value, field):
    if not isinstance(value, str) or len(value) > 48 or not SLUG.fullmatch(value):
        raise ManifestError(f"{field} must be a lowercase ASCII slug (maximum 48 characters)")
    return value


def scoped_identity(value, namespaces, field):
    if isinstance(value, str):
        namespace, _, local = value.partition(".")
        if namespace in namespaces and len(local) <= 64 and LOCAL_ID.fullmatch(local):
            return value
    expected = ", ".join(sorted(namespaces))
    raise ManifestError(f"{field} must be a namespaced identity in this pack ({expected})")
