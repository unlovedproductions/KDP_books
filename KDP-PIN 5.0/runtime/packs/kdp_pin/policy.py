import csv
from pathlib import Path
import re

from ...identities import ManifestError

DOMAIN = "kdp_pin"
LEGACY_NAMESPACES = ("KDP", "kdp")
REGISTERS = Path(__file__).resolve().parents[3] / "KDP-PIN-5.0-R1" / "registers"
NUMBERED = re.compile(r"KDP\.(?:0[0-9]|1[0-4])")
SERVICE_PROFILES = {
    "kdp.documentation-agent": ("Documentation Agent", "documentation"),
    "kdp.recovery-agent": ("Recovery Agent", "recovery"),
}


def _rows(name):
    with (REGISTERS / f"{name}.tsv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t", strict=True))


def _members(membership):
    first, _, last = membership.partition("–")
    return {f"KDP.{number:02d}" for number in range(int(first), int(last or first) + 1)}


def validate_kdp(manifest):
    try:
        roles = {
            row["catalog_key_not_source_id"]: row
            for row in _rows("roles")
            if row["namespace"] == "KDP" and NUMBERED.fullmatch(row["catalog_key_not_source_id"])
        }
        squads = {
            f"KDP.{row['id']}": (row["name"], _members(row["membership"]))
            for row in _rows("squads") if row["scope"] == "KDP"
        }
        if set(roles) != {f"KDP.{number:02d}" for number in range(15)} or set(squads) != {
            f"KDP.{letter}" for letter in "ABCDE"
        }:
            raise ValueError("numbered role or squad set is incomplete")
        for identity, row in roles.items():
            groups = {squad for squad, (_, members) in squads.items() if identity in members}
            if groups != ({f"KDP.{row['squad']}"} if row["squad"] else set()):
                raise ValueError(f"{identity} has inconsistent squad membership")
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as error:
        raise ManifestError(f"cannot validate approved KDP registers: {error}") from error

    kinds = {"KDP.00": "commander", "KDP.12": "compliance"}
    expected_profiles = {key: (row["source_name"], kinds.get(key, "specialist")) for key, row in roles.items()}
    profiles = {item["id"]: (item["name"], item["role"]) for item in manifest["agent_profiles"]}
    if profiles != expected_profiles | SERVICE_PROFILES:
        raise ManifestError("KDP must preserve the approved numbered agent profiles and the two named service agents")

    actual_squads = {
        item["id"]: (item["name"], set(item["members"])) for item in manifest["squad_definitions"]
    }
    if actual_squads != squads:
        raise ManifestError("KDP must preserve approved squads A–E and their membership")

    recheck = next((gate for gate in manifest["quality_gates"] if gate["id"] == "kdp_pin.listing-recheck"), {})
    if "R1:A04" not in recheck.get("source_refs", ()) or set(recheck.get("agent_ids", ())) != {"KDP.12", "KDP.13"}:
        raise ManifestError("KDP requires the A04 listing-recheck gate for KDP.12 and KDP.13")
