import csv
from copy import deepcopy
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from runtime import register

RUNTIME = Path(__file__).resolve().parents[1]
R1 = RUNTIME.parent / "KDP-PIN-5.0-R1"
KDP = RUNTIME / "packs/kdp_pin/manifest.json"
SAMPLE = RUNTIME / "tests/fixtures/research_sample.json"


def register_rows(filename):
    with (R1 / "registers" / filename).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t", strict=True))


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.kdp = register.load_manifest(KDP)
        self.sample = register.load_manifest(SAMPLE)
        self.output = Path(self.enterContext(TemporaryDirectory()))

    def assert_rejected(self, manifest, message):
        before = set(self.output.iterdir())
        with patch.object(register, "_registry_path", side_effect=AssertionError("registry accessed")):
            with self.assertRaisesRegex(register.ManifestError, message):
                register.register_pack(manifest, self.output)
        self.assertEqual(set(self.output.iterdir()), before)

    def fail_registration_cleanup(self):
        unlink = Path.unlink

        def fail_pending(path, *args, **kwargs):
            if path.parent == self.output and path.name.startswith(".registration-") and path.suffix == ".tmp":
                raise OSError("simulated temporary cleanup failure")
            return unlink(path, *args, **kwargs)

        return patch.object(Path, "unlink", new=fail_pending)

    def registration_cli(self):
        with redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()) as error:
            code = register.main(["register", str(KDP), "--registry-dir", str(self.output)])
        return code, output.getvalue(), error.getvalue()

    def test_validate_and_register_kdp(self):
        self.assertEqual(register.validate_pack(self.kdp)["validation_status"], "passed")
        result = register.register_pack(self.kdp, self.output)
        path = self.output / "kdp_pin.json"
        self.assertEqual(Path(result["record_path"]), path)
        self.assertEqual(result["persistence"], "created")
        self.assertEqual(list(self.output.iterdir()), [path])
        record = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(record["manifest"], self.kdp)
        self.assertEqual(record["registration_status"], "registered")
        for role, definition in record["service_definitions"].items():
            binding = record["manifest"]["service_bindings"][role]
            self.assertEqual(definition["id"], binding["implementation"])
            self.assertEqual(binding["domain_id"], "kdp_pin")
        documentation = record["service_definitions"]["documentation"]
        self.assertIn("owner", documentation["index"])
        self.assertIn("acknowledgment", documentation["handoff"])
        self.assertIn("no-impact rationale", documentation["change_impact"])
        recovery = record["service_definitions"]["recovery"]
        self.assertIn("verified state", recovery["safe_resumption"])
        self.assertIn("uncertain evidence", recovery["blocked_resumption"])
        self.assertIn("leave it blocked", recovery["uncertain_actions"])

    def test_status_distinguishes_validation_registration_and_readiness(self):
        validation = register.validate_pack(self.sample)
        registration = register.register_pack(self.sample, self.output)
        self.assertEqual(validation["registration_status"], "not_attempted")
        self.assertEqual(registration["registration_status"], "registered")
        for report in (validation, registration):
            self.assertEqual(report["validation_status"], "passed")
            self.assertEqual(report["execution_capability"], "unimplemented")
            self.assertEqual(report["agent_execution"], "not_started")
            self.assertEqual(report["operational_readiness"], "not_validated")
            self.assertIs(report["publication_authorized"], False)
            self.assertIs(report["external_actions_authorized"], False)
            self.assertTrue({
                "documentation_service", "recovery_service", "agent_activation", "approval_rules",
                "workflows", "scoring_rules", "tool_requirements", "quality_gates", "commands",
            } <= set(report["unimplemented_capabilities"]))

    def test_missing_service_bindings_or_agent_profiles(self):
        for role in ("documentation", "recovery"):
            with self.subTest(role=role, missing="binding"):
                manifest = deepcopy(self.kdp)
                del manifest["service_bindings"][role]
                self.assert_rejected(manifest, f"missing: {role}")
            with self.subTest(role=role, missing="profile"):
                manifest = deepcopy(self.kdp)
                manifest["agent_profiles"] = [p for p in manifest["agent_profiles"] if p["role"] != role]
                self.assert_rejected(manifest, f"{role}.agent_id has unresolved agent reference")

    def test_shared_agent_and_docs_coordinator_only_route_are_rejected(self):
        recovery = self.sample["service_bindings"]["recovery"]
        recovery["agent_id"] = "research_sample.docs"
        self.assert_rejected(self.sample, "distinct agent identities")
        recovery["agent_id"] = "research_sample.coordinator"
        self.assert_rejected(self.sample, "must bind the pack's sole recovery agent")
        self.sample["service_bindings"]["recovery"] = ["research_sample.docs", "research_sample.coordinator"]
        self.assert_rejected(self.sample, "recovery must be an object")

    def test_manifest_validation_checks_types_not_just_keys(self):
        for field, value, message in (
            ("schema_version", True, "schema_version must be 1"),
            ("name", " ", "name must be a nonblank string"),
            ("version", "5.0", "version must be"),
            ("commands", [], "commands must be a nonempty array"),
            ("scoring_rules", ["unimplemented"], "scoring_rules.* must be an object"),
        ):
            with self.subTest(field=field):
                manifest = deepcopy(self.sample)
                manifest[field] = value
                self.assert_rejected(manifest, message)
        self.sample["service_bindings"]["recovery"]["implementation"] = "untrusted_package.recover"
        self.assert_rejected(self.sample, "must name local.recovery")

    def test_duplicates_unresolved_and_invalid_identities(self):
        manifest = deepcopy(self.sample)
        manifest["agent_profiles"].append(deepcopy(manifest["agent_profiles"][0]))
        self.assert_rejected(manifest, "agent_profiles contains duplicate")
        manifest = deepcopy(self.sample)
        manifest["squad_definitions"].append(deepcopy(manifest["squad_definitions"][0]))
        self.assert_rejected(manifest, "manifest identities contains duplicate")
        for member, message in (
            ("research_sample.absent", "unresolved agent reference"),
            ("research_sample../escape", "must be a namespaced identity"),
            ("research_sample.coordinator", "members contains duplicate"),
        ):
            with self.subTest(member=member):
                manifest = deepcopy(self.sample)
                manifest["squad_definitions"][0]["members"].append(member)
                self.assert_rejected(manifest, message)

    def test_domain_isolation_including_legacy_namespaces(self):
        for role in ("documentation", "recovery"):
            with self.subTest(role=role):
                manifest = deepcopy(self.kdp)
                manifest["service_bindings"][role]["domain_id"] = "research_sample"
                self.assert_rejected(manifest, "domain_id must match")
        self.sample["memory_namespace"] = "kdp_pin"
        self.assert_rejected(self.sample, "memory_namespace must match")
        self.sample["memory_namespace"] = "research_sample"
        self.sample["service_bindings"]["recovery"]["agent_id"] = "kdp.recovery-agent"
        self.assert_rejected(self.sample, "must be a namespaced identity")
        self.sample["service_bindings"]["recovery"]["agent_id"] = "research_sample.restore"
        self.sample["squad_definitions"][0]["members"] = ["KDP.12"]
        self.assert_rejected(self.sample, "must be a namespaced identity")
        self.sample["domain_id"] = self.sample["memory_namespace"] = "kdp"
        self.assert_rejected(self.sample, "reserved identity namespace")

    def test_second_domain_registers_alongside_kdp(self):
        register.register_pack(self.kdp, self.output)
        self.assertEqual(register.validate_pack(self.sample)["domain_id"], "research_sample")
        register.register_pack(self.sample, self.output)
        self.assertEqual({path.name for path in self.output.iterdir()}, {"kdp_pin.json", "research_sample.json"})
        sample = json.loads((self.output / "research_sample.json").read_text(encoding="utf-8"))
        self.assertEqual(sample["manifest"], self.sample)
        self.assertEqual(len(sample["manifest"]["agent_profiles"]), 3)

    def test_kdp_catalog_and_a04_match_the_imported_registers(self):
        approved_roles = {
            row["catalog_key_not_source_id"]: row for row in register_rows("roles.tsv")
            if re.fullmatch(r"KDP\.\d{2}", row["catalog_key_not_source_id"])
        }
        profiles = {profile["id"]: profile for profile in self.kdp["agent_profiles"]}
        self.assertEqual(set(profiles) - set(approved_roles), {"kdp.documentation-agent", "kdp.recovery-agent"})
        self.assertEqual(len(approved_roles), 15)
        for identity, approved in approved_roles.items():
            self.assertEqual(profiles[identity]["name"], approved["source_name"])
        self.assertEqual(profiles["KDP.00"]["role"], "commander")
        self.assertEqual(profiles["KDP.12"]["role"], "compliance")
        self.assertIn("authority to block release readiness", approved_roles["KDP.12"]["verbatim_definition"])
        expected_squads = {
            f"KDP.{row['id']}": (
                row["name"], {key for key, role in approved_roles.items() if role["squad"] == row["id"]}
            )
            for row in register_rows("squads.tsv") if row["scope"] == "KDP"
        }
        squads = {squad["id"]: (squad["name"], set(squad["members"])) for squad in self.kdp["squad_definitions"]}
        self.assertEqual(squads, expected_squads)
        self.assertEqual(squads["KDP.D"][1], {"KDP.12"})
        with (R1 / "trace/authorized_changes.tsv").open(encoding="utf-8", newline="") as stream:
            a04 = next(row for row in csv.reader(stream, delimiter="\t", strict=True) if row[0] == "A04")
        self.assertIn("Publisher approval for the release follows the recheck", a04[2])
        gate = next(item for item in self.kdp["quality_gates"] if "R1:A04" in item["source_refs"])
        self.assertEqual(set(gate["agent_ids"]), {"KDP.12", "KDP.13"})
        self.assertIn("reopen later changes", gate["summary"])
        self.kdp["quality_gates"].remove(gate)
        self.assert_rejected(self.kdp, "requires the A04 listing-recheck")

    def test_kdp_declaration_citations_resolve_in_approved_r1(self):
        master = (R1 / "KDP-PIN-5.0-RECONSTRUCTED-MASTER-SYSTEM-SPECIFICATION.md").read_text(encoding="utf-8")
        for field in (
            "workflows", "tool_requirements", "evidence_requirements", "scoring_rules", "quality_gates",
            "approval_rules", "output_contracts", "commands", "success_metrics",
        ):
            for entry in self.kdp[field]:
                self.assertTrue(entry["source_refs"])
                for ref in entry["source_refs"]:
                    with self.subTest(ref=ref, field=field):
                        if ref.startswith("R1:P"):
                            self.assertIn(f'<a id="{ref[3:].lower()}"></a>', master)
                        elif ref.startswith("R1:chapter-"):
                            self.assertIn(f"\n## {ref[-2:]} · ", master)
                        else:
                            self.assertIn(f"**{ref[3:]} · ", master)

    def test_kdp_policy_rejects_catalog_drift(self):
        for mutate, message in (
            (lambda m: m["agent_profiles"][0].update(role="specialist"), "approved numbered agent profiles"),
            (lambda m: m["agent_profiles"][12].update(role="specialist"), "approved numbered agent profiles"),
            (lambda m: m["squad_definitions"][3]["members"].append("KDP.13"), "approved squads"),
        ):
            with self.subTest(message=message):
                manifest = deepcopy(self.kdp)
                mutate(manifest)
                self.assert_rejected(manifest, message)

    def test_validation_does_not_read_or_write_registry(self):
        output = StringIO()
        with patch.object(register, "_registry_path", side_effect=AssertionError("registry accessed")):
            with redirect_stdout(output):
                self.assertEqual(register.main(["validate", str(KDP)]), 0)
        self.assertEqual(json.loads(output.getvalue())["registration_status"], "not_attempted")
        self.assertEqual(list(self.output.iterdir()), [])

    def test_idempotence_and_conflict_preserve_record(self):
        register.register_pack(self.kdp, self.output)
        path = self.output / "kdp_pin.json"
        original, original_stat = path.read_bytes(), path.stat()
        reordered = dict(reversed(list(self.kdp.items())))
        self.assertEqual(register.register_pack(reordered, self.output)["persistence"], "unchanged")
        self.kdp["version"] = "5.0.1"
        with self.assertRaises(register.RegistryConflict):
            register.register_pack(self.kdp, self.output)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(path.stat().st_ino, original_stat.st_ino)
        self.assertEqual(path.stat().st_mtime_ns, original_stat.st_mtime_ns)
        self.assertEqual(list(self.output.iterdir()), [path])

    def test_cleanup_failure_retains_complete_record_and_identical_retry_reconciles(self):
        path = self.output / "kdp_pin.json"
        with self.fail_registration_cleanup():
            first = self.registration_cli()

        original, original_stat = path.read_bytes(), path.stat()
        pending, = set(self.output.iterdir()) - {path}
        self.assertTrue(pending.samefile(path))
        self.assertEqual(original_stat.st_nlink, 2)
        record = json.loads(original)
        record.pop("_registration", None)
        self.assertEqual(record, json.loads(json.dumps({
            **register.validate_pack(self.kdp), "registration_status": "registered",
            "manifest": self.kdp, "service_definitions": register.SERVICE_DEFINITIONS,
        })))

        retry = self.registration_cli()
        self.assertEqual((first[0], retry[0]), (5, 0), (first[2], retry[2]))
        for outcome, persistence, cleanup in (
            (first, "created", "pending"), (retry, "unchanged", "reconciled"),
        ):
            _, output, error = outcome
            self.assertEqual(error, "")
            report = json.loads(output)
            self.assertEqual(report["registration_status"], "registered")
            self.assertEqual(report["persistence"], persistence)
            self.assertEqual(report["cleanup_status"], cleanup)
            self.assertEqual(Path(report["record_path"]), path)
        self.assertIn("simulated temporary cleanup failure", json.loads(first[1])["cleanup_warning"])
        self.assertIn(str(pending), json.loads(first[1])["cleanup_warning"])
        self.assertEqual(list(self.output.iterdir()), [path])
        self.assertEqual(path.stat().st_nlink, 1)
        self.assertTrue(os.path.samestat(path.stat(), original_stat))
        self.assertEqual(path.stat().st_mtime_ns, original_stat.st_mtime_ns)
        self.assertEqual(path.read_bytes(), original)
        again = register.register_pack(self.kdp, self.output)
        self.assertEqual((again["persistence"], again["cleanup_status"]), ("unchanged", "complete"))

    def test_repeated_cleanup_failure_leaves_same_record_and_pending_link(self):
        path = self.output / "kdp_pin.json"
        with self.fail_registration_cleanup():
            first = register.register_pack(self.kdp, self.output)
            original, original_stat = path.read_bytes(), path.stat()
            entries = set(self.output.iterdir())
            repeated = register.register_pack(self.kdp, self.output)

        self.assertEqual(first["persistence"], "created")
        self.assertEqual(repeated["registration_status"], "registered")
        self.assertEqual(repeated["persistence"], "unchanged")
        self.assertEqual(repeated["cleanup_status"], "pending")
        self.assertIn("simulated temporary cleanup failure", repeated["cleanup_warning"])
        self.assertEqual(set(self.output.iterdir()), entries)
        self.assertEqual(len(entries), 2)
        self.assertEqual(path.stat().st_nlink, 2)
        self.assertTrue(os.path.samestat(path.stat(), original_stat))
        self.assertEqual(path.stat().st_mtime_ns, original_stat.st_mtime_ns)
        self.assertEqual(path.read_bytes(), original)

    def test_misleading_temporary_hard_link_is_blocked(self):
        register.register_pack(self.kdp, self.output)
        path = self.output / "kdp_pin.json"
        original = path.read_bytes()
        misleading = self.output / ".registration-plausible.tmp"
        os.link(path, misleading)

        code, output, error = self.registration_cli()
        self.assertEqual((code, error), (5, ""))
        report = json.loads(output)
        self.assertEqual(report["registration_status"], "registered")
        self.assertEqual(report["persistence"], "unchanged")
        self.assertEqual(report["cleanup_status"], "blocked")
        self.assertIn("recorded temporary link", report["cleanup_warning"])
        self.assertEqual(set(self.output.iterdir()), {path, misleading})
        self.assertTrue(misleading.samefile(path))
        self.assertEqual(misleading.read_bytes(), original)

    def test_cleanup_rejects_an_extra_link_even_with_valid_receipt(self):
        path = self.output / "kdp_pin.json"
        with self.fail_registration_cleanup():
            register.register_pack(self.kdp, self.output)
        pending, = set(self.output.iterdir()) - {path}
        unrelated = self.output / "unrelated.json"
        os.link(path, unrelated)
        original = path.read_bytes()

        retry = register.register_pack(self.kdp, self.output)

        self.assertEqual(retry["cleanup_status"], "blocked")
        self.assertIn("found 3 hard links", retry["cleanup_warning"])
        self.assertEqual(set(self.output.iterdir()), {path, pending, unrelated})
        for entry in self.output.iterdir():
            self.assertTrue(entry.samefile(path))
            self.assertEqual(entry.read_bytes(), original)

    def test_cleanup_rejects_replaced_pending_name_without_touching_it(self):
        path = self.output / "kdp_pin.json"
        with self.fail_registration_cleanup():
            register.register_pack(self.kdp, self.output)
        pending, = set(self.output.iterdir()) - {path}
        unrelated = self.output / "unrelated.json"
        pending.rename(unrelated)
        original = path.read_bytes()

        for kind in ("different inode", "symlink"):
            with self.subTest(kind=kind):
                if kind == "different inode":
                    pending.write_bytes(original)
                else:
                    pending.symlink_to(path)
                before = pending.lstat()
                retry = register.register_pack(self.kdp, self.output)
                self.assertEqual(retry["cleanup_status"], "blocked")
                self.assertIn("recorded temporary link", retry["cleanup_warning"])
                self.assertTrue(os.path.samestat(pending.lstat(), before))
                self.assertEqual(pending.read_bytes(), original)
                self.assertEqual(unrelated.read_bytes(), original)
                self.assertEqual(path.stat().st_nlink, 2)
                pending.unlink()

    def test_conflicting_retry_does_not_remove_cleanup_evidence(self):
        path = self.output / "kdp_pin.json"
        with self.fail_registration_cleanup():
            register.register_pack(self.kdp, self.output)
        pending, = set(self.output.iterdir()) - {path}
        unrelated = self.output / ".registration-unrelated.tmp"
        unrelated.write_bytes(b"untouched")
        original, original_stat = path.read_bytes(), path.stat()
        self.kdp["version"] = "5.0.1"

        with self.assertRaises(register.PersistenceError):
            register.register_pack(self.kdp, self.output)

        self.assertEqual(set(self.output.iterdir()), {path, pending, unrelated})
        self.assertTrue(os.path.samestat(path.stat(), original_stat))
        self.assertTrue(pending.samefile(path))
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(unrelated.read_bytes(), b"untouched")

    def test_legacy_record_stays_idempotent_but_has_no_unlink_authority(self):
        path = self.output / "kdp_pin.json"
        original = (json.dumps({
            **register.validate_pack(self.kdp), "registration_status": "registered",
            "manifest": self.kdp, "service_definitions": register.SERVICE_DEFINITIONS,
        }, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
        path.write_bytes(original)
        original_stat = path.stat()
        result = register.register_pack(self.kdp, self.output)
        self.assertEqual((result["persistence"], result["cleanup_status"]), ("unchanged", "complete"))
        self.assertEqual(path.read_bytes(), original)
        self.assertTrue(os.path.samestat(path.stat(), original_stat))
        self.assertEqual(path.stat().st_mtime_ns, original_stat.st_mtime_ns)

        pending = self.output / ".registration-legacy.tmp"
        os.link(path, pending)
        result = register.register_pack(self.kdp, self.output)
        self.assertEqual((result["registration_status"], result["cleanup_status"]), ("registered", "blocked"))
        self.assertIn("no cleanup receipt", result["cleanup_warning"])
        self.assertTrue(pending.samefile(path))
        self.assertEqual(pending.read_bytes(), original)

    def test_write_error_is_not_concealed_by_cleanup_failure(self):
        for operation in ("fsync", "link"):
            with self.subTest(operation=operation):
                with patch.object(register.os, operation, side_effect=OSError("original write error")), \
                     self.fail_registration_cleanup():
                    code, output, error = self.registration_cli()
                self.assertEqual((code, output), (4, ""))
                report = json.loads(error)
                self.assertEqual(report["registration_status"], "failed")
                self.assertIn("original write error", report["message"])
                self.assertIn("simulated temporary cleanup failure", report["message"])
                pending, = self.output.iterdir()
                self.assertTrue(pending.name.startswith(".registration-"))
                self.assertFalse((self.output / "kdp_pin.json").exists())
                pending.unlink()

    def test_validation_and_persistence_failures_leave_no_partial_record(self):
        register.register_pack(self.kdp, self.output)
        path = self.output / "kdp_pin.json"
        original = path.read_bytes()
        invalid = deepcopy(self.sample)
        invalid["commands"] = {}
        self.assert_rejected(invalid, "commands must be a nonempty array")
        for operation in ("fsync", "link"):
            with self.subTest(operation=operation):
                with patch.object(register.os, operation, side_effect=OSError("simulated failure")):
                    with self.assertRaisesRegex(register.PersistenceError, "simulated failure"):
                        register.register_pack(self.sample, self.output)
                self.assertEqual(list(self.output.iterdir()), [path])
                self.assertEqual(path.read_bytes(), original)
        self.assertEqual(register.register_pack(self.sample, self.output)["persistence"], "created")

    def test_registry_path_confinement(self):
        for invalid_id in ("../escape", "/absolute", "some/dir", "a\\b", "abc.json", "a\n"):
            with self.subTest(invalid_id=invalid_id):
                manifest = deepcopy(self.sample)
                manifest["domain_id"] = invalid_id
                self.assert_rejected(manifest, "domain_id must be")
        other = Path(self.enterContext(TemporaryDirectory()))
        outside = other / "outside.json"
        outside.write_text("outside content", encoding="utf-8")
        record = self.output / "kdp_pin.json"
        record.symlink_to(outside)
        with self.assertRaisesRegex(register.PersistenceError, "nonlinked"):
            register.register_pack(self.kdp, self.output)
        record.unlink()
        os.link(outside, record)
        with self.assertRaisesRegex(register.PersistenceError, "nonlinked"):
            register.register_pack(self.kdp, self.output)
        target_directory = self.output / "redirect"
        target_directory.symlink_to(other, target_is_directory=True)
        for directory in (target_directory, self.output / ".." / self.output.name, self.output / "absent"):
            with self.subTest(directory=directory), self.assertRaises(register.PersistenceError):
                register.register_pack(self.sample, directory)
        self.assertEqual(outside.read_text(encoding="utf-8"), "outside content")
        self.assertEqual(list(other.iterdir()), [outside])

    def test_cli_reports_validation_conflict_and_persistence_failures(self):
        invalid = self.output / "bad.json"
        invalid.write_text('{"domain_id":"one","domain_id":"two"}', encoding="utf-8")
        for args, code, error_kind, status in (
            (["validate", str(invalid)], 2, "validation", "not_attempted"),
            (["register", str(invalid), "--registry-dir", str(self.output)], 2, "validation", "rejected"),
            (["register", str(KDP), "--registry-dir", str(self.output / "missing")], 4, "persistence", "failed"),
        ):
            with self.subTest(code=code), redirect_stderr(StringIO()) as error:
                self.assertEqual(register.main(args), code)
            report = json.loads(error.getvalue())
            self.assertEqual(report["error"], error_kind)
            self.assertEqual(report["registration_status"], status)
        path = self.output / "kdp_pin.json"
        path.write_text("untouched conflicting record", encoding="utf-8")
        with redirect_stderr(StringIO()) as error:
            self.assertEqual(register.main(["register", str(KDP), "--registry-dir", str(self.output)]), 3)
        self.assertEqual(json.loads(error.getvalue())["validation_status"], "passed")
        self.assertEqual(path.read_text(encoding="utf-8"), "untouched conflicting record")

    def test_registration_is_local_and_does_not_launch_or_schedule_work(self):
        script = """
import asyncio
import os
from pathlib import Path
import sys
import threading
from unittest.mock import patch
from runtime.register import load_manifest, register_pack

manifest = load_manifest(sys.argv[1])
registry = Path(sys.argv[2])

def audit(event, args):
    if event.startswith(('socket.', 'subprocess.', 'os.spawn', 'os.exec', 'os.fork', 'os.posix_spawn')) or event == 'os.system':
        raise AssertionError(f'Unexpected execution event: {event}')
    if event == 'open' and not isinstance(args[0], int) and args[2] & (os.O_ACCMODE | os.O_CREAT | os.O_TRUNC):
        path = Path(args[0]).resolve()
        if path != registry and path.parent != registry:
            raise AssertionError(f'Write outside registry: {args[0]}')

sys.addaudithook(audit)
with patch.object(threading.Thread, 'start', side_effect=AssertionError('Thread launch')), \\
     patch.object(asyncio.BaseEventLoop, 'call_at', side_effect=AssertionError('Scheduling')):
    assert register_pack(manifest, registry)['persistence'] == 'created'
"""
        result = subprocess.run(
            [sys.executable, "-B", "-S", "-c", script, str(KDP), str(self.output)],
            cwd=RUNTIME.parent, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([path.name for path in self.output.iterdir()], ["kdp_pin.json"])
