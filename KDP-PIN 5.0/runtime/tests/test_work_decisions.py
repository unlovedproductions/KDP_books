"""Regression coverage for operator work-result decisions (increment 6 / 6.1).

Fixture reviewer labels are test assertions, not real owner decisions.
"""

from copy import deepcopy
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from runtime.contracts import ContractError, fingerprint
from runtime.planning_cli import RECIPES
from runtime.store import open_store
from runtime.work_bridge import WorkBlocked, validate_work_result
from runtime.work_contracts import compute_result_fingerprint, parse_result_manifest
from runtime.work_decisions import (
    DecisionConflict, DecisionPersistenceError, parse_decision_request,
    record_work_decision, review_work_decision, show_work_decision,
)

from test_planning import FUTURE, NOW
from test_work_bridge import WorkFixture


class DecisionFixture(WorkFixture):
    def decision_dir(self):
        if not hasattr(self, "_decision_dir"):
            self._decision_dir = Path(self.enterContext(TemporaryDirectory(prefix="kdp-decisions-")))
        return self._decision_dir

    def prepared_packet_and_result(self, **result_overrides):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        out, ref = self.write_fixture_assessment(packet)
        manifest = self.fixture_result(packet, ref, **result_overrides)
        return packet, out, ref, manifest

    def disclosures_for(self, manifest):
        body = {
            "missing_evidence": list(manifest["missing_evidence"]),
            "limitations": list(manifest["limitations"]),
            "unresolved_questions": list(manifest["unresolved_questions"]),
        }
        return {
            **body,
            "disclosures_fingerprint": fingerprint(body),
        }

    def decision_request(self, packet, manifest, *, decision="accept", decision_id="decision-accept-1", **overrides):
        parsed = parse_result_manifest(manifest)
        request = {
            "kind": "operator-work-decision-request",
            "schema_version": 1,
            "decision_id": decision_id,
            "domain_id": packet["domain_id"],
            "packet_id": packet["packet_id"],
            "packet_content_fingerprint": packet["content_fingerprint"],
            "result_manifest_fingerprint": compute_result_fingerprint(parsed),
            "plan_id": packet["plan_id"],
            "plan_revision": packet["plan_revision"],
            "checkpoint_id": packet["checkpoint_id"],
            "checkpoint_revision": packet["checkpoint_revision"],
            "step_id": packet["step_id"],
            "agent_id": packet["agent_id"],
            "decision": decision,
            "reviewer": {
                "label": "fixture-operator",
                "assertion_kind": "supplied-operator-assertion",
            },
            "reviewed_at": NOW,
            "rationale": "Fixture operator assertion for local tests; not a real owner decision.",
            "requested_changes": (
                ["Clarify competitive density citations"] if decision == "request-changes" else []
            ),
            "acknowledged_result_disclosures": self.disclosures_for(parsed),
            "execution_authorized": False,
            "publication_authorized": False,
        }
        request.update(overrides)
        return request

    def record(self, request, packet, manifest, output_root, **overrides):
        params = {
            "request": request,
            "packet": packet,
            "result_manifest": manifest,
            "recipes": RECIPES,
            "evidence_root": self.root,
            "output_root": output_root,
            "decision_dir": self.decision_dir(),
            "clock": lambda: datetime.fromisoformat(NOW),
        }
        params.update(overrides)
        with open_store(self.db, readonly=True) as connection:
            return record_work_decision(connection, **params)

    def review(self, decision_id, packet, manifest, output_root, **overrides):
        params = {
            "decision_dir": self.decision_dir(),
            "decision_id": decision_id,
            "packet": packet,
            "result_manifest": manifest,
            "recipes": RECIPES,
            "evidence_root": self.root,
            "output_root": output_root,
            "clock": lambda: datetime.fromisoformat(NOW),
        }
        params.update(overrides)
        with open_store(self.db, readonly=True) as connection:
            return review_work_decision(connection, **params)


class DecisionContractTests(DecisionFixture):
    def test_accept_reject_request_changes_requests(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        for decision, decision_id in (
            ("accept", "decision-accept-1"),
            ("reject", "decision-reject-1"),
            ("request-changes", "decision-changes-1"),
        ):
            request = self.decision_request(
                packet, manifest, decision=decision, decision_id=decision_id,
            )
            parsed = parse_decision_request(request, clock=lambda: datetime.fromisoformat(NOW))
            self.assertEqual(decision, parsed["decision"])
            self.assertEqual("supplied-operator-assertion", parsed["reviewer"]["assertion_kind"])

    def test_missing_decision_rationale_and_invalid_timestamps(self):
        packet, _out, _ref, manifest = self.prepared_packet_and_result()
        base = self.decision_request(packet, manifest)
        missing = deepcopy(base)
        del missing["decision"]
        with self.assertRaisesRegex(ContractError, "missing"):
            parse_decision_request(missing, clock=lambda: datetime.fromisoformat(NOW))
        blank = deepcopy(base)
        blank["rationale"] = "   "
        with self.assertRaisesRegex(ContractError, "rationale"):
            parse_decision_request(blank, clock=lambda: datetime.fromisoformat(NOW))
        future = deepcopy(base)
        future["reviewed_at"] = FUTURE
        with self.assertRaisesRegex(ContractError, "future"):
            parse_decision_request(future, clock=lambda: datetime.fromisoformat(NOW))
        bad = deepcopy(base)
        bad["decision"] = "approve"
        with self.assertRaisesRegex(ContractError, "decision"):
            parse_decision_request(bad, clock=lambda: datetime.fromisoformat(NOW))

    def test_request_changes_requires_nonempty_list(self):
        packet, _out, _ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(
            packet, manifest, decision="request-changes", decision_id="decision-changes-2",
            requested_changes=[],
        )
        with self.assertRaisesRegex(ContractError, "nonempty requested_changes"):
            parse_decision_request(request, clock=lambda: datetime.fromisoformat(NOW))

    def test_acknowledgment_must_match_bound_disclosures(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest)
        request["acknowledged_result_disclosures"]["missing_evidence"] = []
        request["acknowledged_result_disclosures"]["disclosures_fingerprint"] = fingerprint({
            "missing_evidence": [],
            "limitations": request["acknowledged_result_disclosures"]["limitations"],
            "unresolved_questions": request["acknowledged_result_disclosures"]["unresolved_questions"],
        })
        parsed = parse_decision_request(request, clock=lambda: datetime.fromisoformat(NOW))
        with self.assertRaisesRegex(ContractError, "acknowledged_result_disclosures.missing_evidence"):
            self.record(parsed, packet, manifest, out)

    def test_cross_binding_failures(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, domain_id="research_sample")
        with self.assertRaisesRegex(ContractError, "domain_id"):
            self.record(request, packet, manifest, out)
        request = self.decision_request(packet, manifest, packet_id="a" * 64)
        with self.assertRaisesRegex(ContractError, "packet_id"):
            self.record(request, packet, manifest, out)
        request = self.decision_request(packet, manifest, step_id="reader-demand")
        with self.assertRaisesRegex(ContractError, "step_id"):
            self.record(request, packet, manifest, out)
        request = self.decision_request(packet, manifest, plan_revision=9)
        with self.assertRaisesRegex(ContractError, "plan_revision"):
            self.record(request, packet, manifest, out)


class FreshAcceptanceTests(DecisionFixture):
    def test_structurally_valid_plus_explicit_acceptance(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest)
        db_before = self.db.read_bytes()
        result = self.record(request, packet, manifest, out)
        self.assertEqual("recorded", result["status"])
        self.assertTrue(result["acceptance_granted"])
        self.assertEqual("accept", result["decision"]["request"]["decision"])
        self.assertEqual("structurally-validated", result["structural_validation_status"])
        self.assertFalse(result["checkpoint_advanced"])
        self.assertFalse(result["workflow_advanced"])
        self.assertFalse(result["action_outcome_created"])
        self.assertEqual(db_before, self.db.read_bytes())

    def test_producer_blocked_cannot_be_accepted(self):
        packet, out, ref, manifest = self.prepared_packet_and_result(
            result_status="blocked",
            blockers=["Insufficient local evidence for assessment"],
        )
        request = self.decision_request(packet, manifest, decision_id="decision-accept-blocked")
        with self.assertRaises(WorkBlocked):
            self.record(request, packet, manifest, out)
        self.assertEqual([], list(self.decision_dir().glob("*.json")))

    def test_modified_or_missing_output_blocks_acceptance(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-accept-missing")
        (out / ref["path"]).unlink()
        with self.assertRaises(WorkBlocked):
            self.record(request, packet, manifest, out)
        (out / ref["path"]).write_bytes(b"# Tampered output\n")
        with self.assertRaises(WorkBlocked):
            self.record(request, packet, manifest, out)

    def test_changed_input_blocks_acceptance(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-accept-stale-input")
        (self.root / packet["input_evidence"][0]["path"]).write_bytes(b"Changed evidence\n")
        with self.assertRaises(WorkBlocked):
            self.record(request, packet, manifest, out)

    def test_prior_validation_success_cannot_bypass_fresh_checks(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        with open_store(self.db, readonly=True) as connection:
            first = validate_work_result(
                connection, packet=packet, result_manifest=manifest, recipes=RECIPES,
                evidence_root=self.root, output_root=out,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertEqual("structurally-validated", first["status"])
        (out / ref["path"]).write_bytes(b"# Changed after prior validation\n")
        request = self.decision_request(packet, manifest, decision_id="decision-accept-stale-cache")
        with self.assertRaises(WorkBlocked):
            self.record(request, packet, manifest, out)

    def test_unsupported_and_protected_remain_excluded(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(
            packet, manifest, decision_id="decision-accept-protected", step_id="protected-release",
        )
        with self.assertRaisesRegex(ContractError, "step_id|protected|unsupported"):
            self.record(request, packet, manifest, out)

    def test_reject_and_request_changes_preserve_blocked_assessment(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        (out / ref["path"]).write_bytes(b"# Broken output for reject path\n")
        for decision, decision_id in (
            ("reject", "decision-reject-blocked"),
            ("request-changes", "decision-changes-blocked"),
        ):
            request = self.decision_request(
                packet, manifest, decision=decision, decision_id=decision_id,
            )
            result = self.record(request, packet, manifest, out)
            self.assertEqual("recorded", result["status"])
            self.assertFalse(result["acceptance_granted"])
            self.assertFalse(result.get("result_described_as_accepted", False))
            self.assertEqual("blocked", result["decision"]["fresh_validation"]["status"])
            self.assertIn("blockers", result["decision"]["fresh_validation"]["report"])


class PersistenceTests(DecisionFixture):
    def test_complete_immutable_record_and_idempotent_retry(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-persist-1")
        first = self.record(request, packet, manifest, out)
        path = Path(first["decision_path"])
        bytes_before = path.read_bytes()
        recorded_at = first["decision"]["recorded_at"]
        second = self.record(
            request, packet, manifest, out,
            clock=lambda: datetime.fromisoformat(NOW) + timedelta(minutes=5),
        )
        self.assertEqual("unchanged", second["persistence"])
        self.assertEqual(bytes_before, path.read_bytes())
        self.assertEqual(recorded_at, second["decision"]["recorded_at"])

    def test_conflict_preserves_original(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-conflict-1")
        first = self.record(request, packet, manifest, out)
        original = Path(first["decision_path"]).read_bytes()
        conflict = deepcopy(request)
        conflict["rationale"] = "Different rationale for the same decision identity."
        with self.assertRaises(DecisionConflict):
            self.record(conflict, packet, manifest, out)
        self.assertEqual(original, Path(first["decision_path"]).read_bytes())

    def test_validation_failure_leaves_directory_unchanged(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        decision_dir = self.decision_dir()
        before = {p.name: p.read_bytes() for p in decision_dir.iterdir()}
        request = self.decision_request(packet, manifest, decision_id="decision-fail-1")
        (out / ref["path"]).unlink()
        with self.assertRaises(WorkBlocked):
            self.record(request, packet, manifest, out)
        after = {p.name: p.read_bytes() for p in decision_dir.iterdir()}
        self.assertEqual(before, after)

    def test_write_failure_leaves_no_false_complete_record(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-write-fail")
        decision_dir = self.decision_dir()
        with patch("runtime.work_decisions.os.link", side_effect=OSError("simulated link failure")):
            with self.assertRaises(DecisionPersistenceError):
                self.record(request, packet, manifest, out)
        self.assertEqual([], list(decision_dir.glob("decision-write-fail.json")))
        self.assertEqual([], list(decision_dir.glob(".decision-*.tmp")))

    def test_path_overlap_and_traversal_rejected(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-path-1")
        with self.assertRaisesRegex(ContractError, "distinct|nest"):
            self.record(request, packet, manifest, out, decision_dir=self.root)
        with self.assertRaisesRegex(ContractError, "decision_id|slug"):
            parse_decision_request(
                self.decision_request(packet, manifest, decision_id="../escape"),
                clock=lambda: datetime.fromisoformat(NOW),
            )

    def test_tampered_stored_fingerprint_rejected(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-tamper-1")
        result = self.record(request, packet, manifest, out)
        path = Path(result["decision_path"])
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["request"]["rationale"] = "Tampered rationale"
        path.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex((ContractError, DecisionPersistenceError), "fingerprint|invalid"):
            show_work_decision(decision_dir=self.decision_dir(), decision_id="decision-tamper-1")


class HistoricalVersusCurrentTests(DecisionFixture):
    def test_historical_retrieval_and_stale_after_tamper(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-hist-1")
        recorded = self.record(request, packet, manifest, out)
        shown = show_work_decision(decision_dir=self.decision_dir(), decision_id="decision-hist-1")
        self.assertEqual("historical", shown["status"])
        self.assertFalse(shown["current_applicability_claimed"])
        self.assertEqual(recorded["decision"]["content_fingerprint"], shown["decision"]["content_fingerprint"])
        before = Path(recorded["decision_path"]).read_bytes()
        (out / ref["path"]).write_bytes(b"# Tampered after acceptance\n")
        reviewed = self.review("decision-hist-1", packet, manifest, out)
        self.assertEqual("stale", reviewed["status"])
        self.assertTrue(reviewed["historical_record_unchanged"])
        self.assertEqual(before, Path(recorded["decision_path"]).read_bytes())

    def test_different_ids_do_not_supersede(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        accept = self.decision_request(packet, manifest, decision="accept", decision_id="decision-a")
        reject = self.decision_request(packet, manifest, decision="reject", decision_id="decision-b")
        first = self.record(accept, packet, manifest, out)
        second = self.record(reject, packet, manifest, out)
        self.assertEqual("accept", first["decision"]["request"]["decision"])
        self.assertEqual("reject", second["decision"]["request"]["decision"])
        shown_a = show_work_decision(decision_dir=self.decision_dir(), decision_id="decision-a")
        shown_b = show_work_decision(decision_dir=self.decision_dir(), decision_id="decision-b")
        self.assertEqual("accept", shown_a["decision"]["request"]["decision"])
        self.assertEqual("reject", shown_b["decision"]["request"]["decision"])
        self.assertFalse(first["workflow_advanced"])
        self.assertFalse(second["workflow_advanced"])


class IntegrationBoundaryTests(DecisionFixture):
    def test_synthetic_domain_shares_contract(self):
        self.save_sample_brief()
        packet = self.prepare("review-brief", domain_id="research_sample")["packet"]
        out, ref = self.write_fixture_assessment(packet)
        manifest = self.fixture_result(packet, ref)
        request = self.decision_request(
            packet, manifest, decision_id="decision-sample-1",
        )
        result = self.record(request, packet, manifest, out)
        self.assertEqual("research_sample", result["decision"]["bindings"]["domain_id"])
        self.assertEqual("accept", result["decision"]["request"]["decision"])

    def test_store_inputs_outputs_and_services_unchanged(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        db_before = self.db.read_bytes()
        evidence_before = {
            p.relative_to(self.root): p.read_bytes()
            for p in self.root.rglob("*") if p.is_file() and p != self.db
        }
        output_before = {p.name: p.read_bytes() for p in out.iterdir()}
        request = self.decision_request(packet, manifest, decision_id="decision-side-1")
        self.record(request, packet, manifest, out)
        self.assertEqual(db_before, self.db.read_bytes())
        evidence_after = {
            p.relative_to(self.root): p.read_bytes()
            for p in self.root.rglob("*") if p.is_file() and p != self.db
        }
        self.assertEqual(evidence_before, evidence_after)
        self.assertEqual(output_before, {p.name: p.read_bytes() for p in out.iterdir()})

    def test_cli_record_show_review_exit_codes(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-cli-1")
        decision_dir = self.decision_dir()
        req_path = self.root / "decision-request.json"
        packet_path = self.root / "packet.json"
        result_path = self.root / "result.json"
        req_path.write_text(json.dumps(request), encoding="utf-8")
        packet_path.write_text(json.dumps(packet), encoding="utf-8")
        result_path.write_text(json.dumps(manifest), encoding="utf-8")
        frozen = datetime.fromisoformat(NOW)
        with patch("runtime.work_decisions.utc_now", return_value=frozen):
            with patch("runtime.work_bridge.utc_now", return_value=frozen):
                code, payload, _out, _err = self.work_cli(
                    "record-work-decision",
                    "--decision-request", req_path,
                    "--packet", packet_path,
                    "--result", result_path,
                    "--evidence-root", self.root,
                    "--output-root", out,
                    "--decision-dir", decision_dir,
                )
        self.assertEqual(0, code)
        self.assertEqual("recorded", payload["status"])
        code, shown, _out, _err = self.work_cli(
            "show-work-decision",
            "--decision-dir", decision_dir,
            "--decision-id", "decision-cli-1",
        )
        self.assertEqual(0, code)
        self.assertEqual("historical", shown["status"])
        (out / ref["path"]).write_bytes(b"# Stale for CLI review\n")
        with patch("runtime.work_decisions.utc_now", return_value=frozen):
            with patch("runtime.work_bridge.utc_now", return_value=frozen):
                code, reviewed, _out, _err = self.work_cli(
                    "review-work-decision",
                    "--decision-dir", decision_dir,
                    "--decision-id", "decision-cli-1",
                    "--packet", packet_path,
                    "--result", result_path,
                    "--evidence-root", self.root,
                    "--output-root", out,
                )
        self.assertEqual(3, code)
        self.assertEqual("stale", reviewed["status"])


class HistoricalIdempotencyRepairTests(DecisionFixture):
    """Increment 6.1 defect A: identical save retries must not depend on evidence freshness."""

    def test_identical_retry_after_output_change_returns_historical(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-hist-retry-output")
        first = self.record(request, packet, manifest, out)
        path = Path(first["decision_path"])
        before = path.read_bytes()
        recorded_at = first["decision"]["recorded_at"]
        (out / ref["path"]).write_bytes(b"# Changed after historical acceptance\n")
        second = self.record(request, packet, manifest, out)
        self.assertEqual("unchanged", second["persistence"])
        self.assertEqual("historical-existing", second["decision_origin"])
        self.assertFalse(second["newly_granted_acceptance"])
        self.assertFalse(second["current_applicability_claimed"])
        self.assertEqual(before, path.read_bytes())
        self.assertEqual(recorded_at, second["decision"]["recorded_at"])

    def test_identical_retry_after_25_hours_returns_historical(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-hist-retry-age")
        first = self.record(request, packet, manifest, out)
        path = Path(first["decision_path"])
        before = path.read_bytes()
        later = datetime.fromisoformat(NOW) + timedelta(hours=25)
        second = self.record(request, packet, manifest, out, clock=lambda: later)
        self.assertEqual("unchanged", second["persistence"])
        self.assertEqual("historical-existing", second["decision_origin"])
        self.assertEqual(before, path.read_bytes())
        self.assertEqual(first["decision"]["recorded_at"], second["decision"]["recorded_at"])

    def test_fresh_review_reports_stale_separately_after_historical_retry(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-hist-fresh-sep")
        first = self.record(request, packet, manifest, out)
        before = Path(first["decision_path"]).read_bytes()
        (out / ref["path"]).write_bytes(b"# Stale for separate fresh review\n")
        recovered = self.record(request, packet, manifest, out)
        self.assertEqual("historical-existing", recovered["decision_origin"])
        reviewed = self.review("decision-hist-fresh-sep", packet, manifest, out)
        self.assertEqual("stale", reviewed["status"])
        self.assertEqual(before, Path(first["decision_path"]).read_bytes())

    def test_new_acceptance_with_stale_evidence_still_blocked(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-new-stale")
        (out / ref["path"]).write_bytes(b"# Never accepted\n")
        with self.assertRaises(WorkBlocked):
            self.record(request, packet, manifest, out)
        self.assertEqual([], list(self.decision_dir().glob("decision-new-stale.json")))

    def test_new_acceptance_with_expired_review_timestamp_invalid(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-new-expired")
        stale_clock = datetime.fromisoformat(NOW) + timedelta(hours=25)
        with self.assertRaisesRegex(ContractError, "24-hour review-time policy"):
            self.record(request, packet, manifest, out, clock=lambda: stale_clock)

    def test_conflict_wins_over_stale_evidence(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-conflict-stale")
        first = self.record(request, packet, manifest, out)
        original = Path(first["decision_path"]).read_bytes()
        (out / ref["path"]).write_bytes(b"# Stale during conflict\n")
        conflict = deepcopy(request)
        conflict["rationale"] = "Different rationale under the same decision identity."
        with self.assertRaises(DecisionConflict):
            self.record(conflict, packet, manifest, out)
        self.assertEqual(original, Path(first["decision_path"]).read_bytes())

    def test_altered_bindings_cannot_use_historical_retry(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-bind-guard")
        first = self.record(request, packet, manifest, out)
        original = Path(first["decision_path"]).read_bytes()
        altered = deepcopy(request)
        altered["result_manifest_fingerprint"] = "a" * 64
        with self.assertRaisesRegex((ContractError, DecisionConflict), "result_manifest_fingerprint|different decision"):
            self.record(altered, packet, manifest, out)
        self.assertEqual(original, Path(first["decision_path"]).read_bytes())


class CleanupReconciliationRepairTests(DecisionFixture):
    """Increment 6.1 defect B: cleanup-pending records must be safely retriable."""

    def fail_decision_cleanup(self):
        unlink = Path.unlink

        def fail_pending(path, *args, **kwargs):
            if path.name.startswith(".decision-") and path.suffix == ".tmp":
                raise OSError("simulated temporary cleanup failure")
            return unlink(path, *args, **kwargs)

        return patch.object(Path, "unlink", new=fail_pending)

    def test_cleanup_failure_then_identical_retry_reconciles(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-cleanup-1")
        decision_dir = self.decision_dir()
        with self.fail_decision_cleanup():
            first = self.record(request, packet, manifest, out)
        path = Path(first["decision_path"])
        original, original_stat = path.read_bytes(), path.stat()
        pending, = set(decision_dir.iterdir()) - {path}
        self.assertEqual("recorded", first["status"])
        self.assertEqual("created", first["persistence"])
        self.assertEqual("pending", first["cleanup_status"])
        self.assertIn("simulated temporary cleanup failure", first["cleanup_warning"])
        self.assertTrue(pending.samefile(path))
        self.assertEqual(original_stat.st_nlink, 2)

        retry = self.record(request, packet, manifest, out)
        self.assertEqual("unchanged", retry["persistence"])
        self.assertEqual("reconciled", retry["cleanup_status"])
        self.assertEqual("historical-existing", retry["decision_origin"])
        self.assertEqual(list(decision_dir.iterdir()), [path])
        self.assertEqual(path.stat().st_nlink, 1)
        self.assertTrue(os.path.samestat(path.stat(), original_stat))
        self.assertEqual(path.stat().st_mtime_ns, original_stat.st_mtime_ns)
        self.assertEqual(path.read_bytes(), original)
        again = self.record(request, packet, manifest, out)
        self.assertEqual(("unchanged", "complete"), (again["persistence"], again["cleanup_status"]))

    def test_repeated_cleanup_failure_remains_explicit(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-cleanup-repeat")
        decision_dir = self.decision_dir()
        with self.fail_decision_cleanup():
            first = self.record(request, packet, manifest, out)
            path = Path(first["decision_path"])
            original, original_stat = path.read_bytes(), path.stat()
            entries = set(decision_dir.iterdir())
            repeated = self.record(request, packet, manifest, out)
        self.assertEqual("pending", repeated["cleanup_status"])
        self.assertIn("simulated temporary cleanup failure", repeated["cleanup_warning"])
        self.assertEqual(set(decision_dir.iterdir()), entries)
        self.assertEqual(path.stat().st_nlink, 2)
        self.assertTrue(os.path.samestat(path.stat(), original_stat))
        self.assertEqual(path.stat().st_mtime_ns, original_stat.st_mtime_ns)
        self.assertEqual(path.read_bytes(), original)

    def test_arbitrary_extra_links_and_misleading_names_do_not_delete(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-cleanup-extra")
        decision_dir = self.decision_dir()
        with self.fail_decision_cleanup():
            first = self.record(request, packet, manifest, out)
        path = Path(first["decision_path"])
        pending, = set(decision_dir.iterdir()) - {path}
        original = path.read_bytes()
        unrelated = decision_dir / "unrelated.json"
        os.link(path, unrelated)
        retry = self.record(request, packet, manifest, out)
        self.assertEqual("blocked", retry["cleanup_status"])
        self.assertIn("hard links", retry["cleanup_warning"])
        self.assertEqual(set(decision_dir.iterdir()), {path, pending, unrelated})
        for entry in (path, pending, unrelated):
            self.assertEqual(entry.read_bytes(), original)

        unrelated.unlink()
        pending.unlink()
        misleading = decision_dir / ".decision-not-the-receipt.tmp"
        os.link(path, misleading)
        blocked = self.record(request, packet, manifest, out)
        self.assertEqual("blocked", blocked["cleanup_status"])
        self.assertTrue(misleading.exists())
        self.assertEqual(path.read_bytes(), original)

    def test_replaced_temp_and_symlink_remain_untouched(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-cleanup-replace")
        decision_dir = self.decision_dir()
        with self.fail_decision_cleanup():
            first = self.record(request, packet, manifest, out)
        path = Path(first["decision_path"])
        pending, = set(decision_dir.iterdir()) - {path}
        original = path.read_bytes()
        moved = decision_dir / "moved-aside.json"
        pending.rename(moved)
        fake = decision_dir / pending.name
        fake.write_bytes(b"not the decision record")
        before = fake.lstat()
        retry = self.record(request, packet, manifest, out)
        self.assertEqual("blocked", retry["cleanup_status"])
        self.assertTrue(os.path.samestat(fake.lstat(), before))
        self.assertEqual(fake.read_bytes(), b"not the decision record")
        self.assertEqual(moved.read_bytes(), original)
        fake.unlink()
        moved.rename(pending)
        receipt = json.loads(original)["_decision_persistence"]
        # Replace the residual hard link with a symlink at the receipt name. The final
        # record becomes single-link again; cleanup must not delete the symlink.
        pending.unlink()
        link = decision_dir / receipt["temporary_name"]
        link.symlink_to(path)
        retry_symlink = self.record(request, packet, manifest, out)
        self.assertEqual("complete", retry_symlink["cleanup_status"])
        self.assertTrue(link.is_symlink())
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(path.stat().st_nlink, 1)

        # When a two-link residual still exists and the receipt name is a symlink, block.
        extra = decision_dir / "extra-link.json"
        os.link(path, extra)
        blocked = self.record(request, packet, manifest, out)
        self.assertEqual("blocked", blocked["cleanup_status"])
        self.assertTrue(link.is_symlink())
        self.assertTrue(extra.exists())
        self.assertEqual(path.read_bytes(), original)

    def test_conflicting_request_does_not_remove_cleanup_evidence(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-cleanup-conflict")
        decision_dir = self.decision_dir()
        with self.fail_decision_cleanup():
            first = self.record(request, packet, manifest, out)
        path = Path(first["decision_path"])
        pending, = set(decision_dir.iterdir()) - {path}
        decoy = decision_dir / ".decision-unrelated.tmp"
        decoy.write_bytes(b"untouched")
        original, original_stat = path.read_bytes(), path.stat()
        conflict = deepcopy(request)
        conflict["rationale"] = "Conflict must preserve cleanup evidence."
        with self.assertRaises((DecisionConflict, DecisionPersistenceError)):
            self.record(conflict, packet, manifest, out)
        self.assertEqual(set(decision_dir.iterdir()), {path, pending, decoy})
        self.assertEqual(path.read_bytes(), original)
        self.assertTrue(os.path.samestat(path.stat(), original_stat))
        self.assertEqual(decoy.read_bytes(), b"untouched")

    def test_legacy_ordinary_records_remain_readable_and_idempotent(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-legacy-ok")
        first = self.record(request, packet, manifest, out)
        path = Path(first["decision_path"])
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload.pop("_decision_persistence", None)
        legacy = (json.dumps(payload, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
        path.write_bytes(legacy)
        original_stat = path.stat()
        shown = show_work_decision(decision_dir=self.decision_dir(), decision_id="decision-legacy-ok")
        self.assertEqual("historical", shown["status"])
        retry = self.record(request, packet, manifest, out)
        self.assertEqual(("unchanged", "complete"), (retry["persistence"], retry["cleanup_status"]))
        self.assertEqual(path.read_bytes(), legacy)
        self.assertEqual(path.stat().st_mtime_ns, original_stat.st_mtime_ns)

    def test_unverifiable_legacy_residual_links_blocked(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-legacy-residual")
        first = self.record(request, packet, manifest, out)
        path = Path(first["decision_path"])
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload.pop("_decision_persistence", None)
        legacy = (json.dumps(payload, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
        path.write_bytes(legacy)
        pending = self.decision_dir() / ".decision-legacy.tmp"
        os.link(path, pending)
        retry = self.record(request, packet, manifest, out)
        self.assertEqual("blocked", retry["cleanup_status"])
        self.assertIn("cleanup receipt", retry["cleanup_warning"])
        self.assertTrue(pending.samefile(path))
        self.assertEqual(pending.read_bytes(), legacy)

    def test_failure_before_final_creation_leaves_no_complete_record(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-prefinal-fail")
        decision_dir = self.decision_dir()
        with patch("runtime.work_decisions.os.link", side_effect=OSError("original write error")), \
                self.fail_decision_cleanup():
            with self.assertRaises(DecisionPersistenceError) as raised:
                self.record(request, packet, manifest, out)
        message = str(raised.exception)
        self.assertIn("original write error", message)
        self.assertIn("simulated temporary cleanup failure", message)
        self.assertEqual([], list(decision_dir.glob("decision-prefinal-fail.json")))


class PathConfinementRepairTests(DecisionFixture):
    """Increment 6.1 defect C: validate caller-supplied paths before resolving symlinks."""

    def test_symlinked_decision_root_rejected_before_write(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-symlink-root")
        with TemporaryDirectory(prefix="kdp-dec-real-") as real_raw, TemporaryDirectory(prefix="kdp-dec-link-") as link_parent:
            real = Path(real_raw)
            link = Path(link_parent) / "decisions-link"
            link.symlink_to(real)
            before = {p.name: p.read_bytes() for p in real.iterdir()}
            with self.assertRaisesRegex((ContractError, DecisionPersistenceError), "symlink"):
                self.record(request, packet, manifest, out, decision_dir=link)
            self.assertEqual(before, {p.name: p.read_bytes() for p in real.iterdir()})
            self.assertEqual([], list(real.glob("*.json")))

    def test_symlinked_parent_directory_rejected(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-symlink-parent")
        with TemporaryDirectory(prefix="kdp-dec-parent-") as base_raw:
            base = Path(base_raw)
            real_parent = base / "real-parent"
            real_parent.mkdir()
            decisions = real_parent / "decisions"
            decisions.mkdir()
            linked_parent = base / "linked-parent"
            linked_parent.symlink_to(real_parent)
            with self.assertRaisesRegex((ContractError, DecisionPersistenceError), "symlink"):
                self.record(request, packet, manifest, out, decision_dir=linked_parent / "decisions")

    def test_traversal_and_invalid_directory_paths_rejected(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-path-invalid")
        missing = self.decision_dir() / "missing-subdir"
        with self.assertRaisesRegex((ContractError, DecisionPersistenceError), "exist|directory"):
            self.record(request, packet, manifest, out, decision_dir=missing)
        traversal = self.decision_dir() / ".." / self.decision_dir().name
        with self.assertRaisesRegex((ContractError, DecisionPersistenceError), "traversal|symlink|directory"):
            self.record(request, packet, manifest, out, decision_dir=traversal)

    def test_evidence_output_decision_overlap_remains_rejected(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-overlap")
        with self.assertRaisesRegex(ContractError, "distinct|nest"):
            self.record(request, packet, manifest, out, decision_dir=out)

    def test_show_and_review_reject_symlinked_decision_file_targets(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-file-symlink")
        first = self.record(request, packet, manifest, out)
        path = Path(first["decision_path"])
        backup = path.read_bytes()
        path.unlink()
        foreign = self.decision_dir() / "foreign-target.json"
        foreign.write_bytes(backup)
        path.symlink_to(foreign)
        with self.assertRaisesRegex(DecisionPersistenceError, "symlink|regular"):
            show_work_decision(decision_dir=self.decision_dir(), decision_id="decision-file-symlink")
        with self.assertRaisesRegex(DecisionPersistenceError, "symlink|regular"):
            self.review("decision-file-symlink", packet, manifest, out)

    def test_ordinary_directories_and_files_continue_to_work(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-ordinary-ok")
        result = self.record(request, packet, manifest, out)
        self.assertEqual("recorded", result["status"])
        shown = show_work_decision(decision_dir=self.decision_dir(), decision_id="decision-ordinary-ok")
        self.assertEqual("historical", shown["status"])
        reviewed = self.review("decision-ordinary-ok", packet, manifest, out)
        self.assertEqual("applicable", reviewed["status"])


class DecisionCliRepairTests(DecisionFixture):
    """Increment 6.1 CLI labeling, cleanup exit codes, and side-effect boundaries."""

    def fail_decision_cleanup(self):
        unlink = Path.unlink

        def fail_pending(path, *args, **kwargs):
            if path.name.startswith(".decision-") and path.suffix == ".tmp":
                raise OSError("simulated temporary cleanup failure")
            return unlink(path, *args, **kwargs)

        return patch.object(Path, "unlink", new=fail_pending)

    def test_cli_distinguishes_historical_retry_cleanup_and_fresh_review(self):
        packet, out, ref, manifest = self.prepared_packet_and_result()
        request = self.decision_request(packet, manifest, decision_id="decision-cli-repair-1")
        decision_dir = self.decision_dir()
        req_path = self.root / "decision-request-repair.json"
        packet_path = self.root / "packet-repair.json"
        result_path = self.root / "result-repair.json"
        req_path.write_text(json.dumps(request), encoding="utf-8")
        packet_path.write_text(json.dumps(packet), encoding="utf-8")
        result_path.write_text(json.dumps(manifest), encoding="utf-8")
        frozen = datetime.fromisoformat(NOW)
        db_before = self.db.read_bytes()
        evidence_before = {
            p.relative_to(self.root): p.read_bytes()
            for p in self.root.rglob("*") if p.is_file() and p != self.db
        }
        output_before = {p.name: p.read_bytes() for p in out.iterdir()}

        with self.fail_decision_cleanup(), \
                patch("runtime.work_decisions.utc_now", return_value=frozen), \
                patch("runtime.work_bridge.utc_now", return_value=frozen):
            code, payload, stdout, err = self.work_cli(
                "record-work-decision",
                "--decision-request", req_path,
                "--packet", packet_path,
                "--result", result_path,
                "--evidence-root", self.root,
                "--output-root", out,
                "--decision-dir", decision_dir,
            )
        self.assertEqual(5, code)
        self.assertEqual("", err)
        self.assertEqual("pending", payload["cleanup_status"])
        self.assertEqual("created", payload["persistence"])
        self.assertIn("cleanup_status", stdout)

        with patch("runtime.work_decisions.utc_now", return_value=frozen), \
                patch("runtime.work_bridge.utc_now", return_value=frozen):
            code, retry, _stdout, err = self.work_cli(
                "record-work-decision",
                "--decision-request", req_path,
                "--packet", packet_path,
                "--result", result_path,
                "--evidence-root", self.root,
                "--output-root", out,
                "--decision-dir", decision_dir,
            )
        self.assertEqual(0, code)
        self.assertEqual("", err)
        self.assertEqual("historical-existing", retry["decision_origin"])
        self.assertFalse(retry["newly_granted_acceptance"])
        self.assertEqual("reconciled", retry["cleanup_status"])

        (out / ref["path"]).write_bytes(b"# Stale after historical save\n")
        with patch("runtime.work_decisions.utc_now", return_value=frozen), \
                patch("runtime.work_bridge.utc_now", return_value=frozen):
            code, recovered, _stdout, err = self.work_cli(
                "record-work-decision",
                "--decision-request", req_path,
                "--packet", packet_path,
                "--result", result_path,
                "--evidence-root", self.root,
                "--output-root", out,
                "--decision-dir", decision_dir,
            )
        self.assertEqual(0, code)
        self.assertEqual("historical-existing", recovered["decision_origin"])
        self.assertFalse(recovered["current_applicability_claimed"])

        with patch("runtime.work_decisions.utc_now", return_value=frozen), \
                patch("runtime.work_bridge.utc_now", return_value=frozen):
            code, reviewed, _stdout, err = self.work_cli(
                "review-work-decision",
                "--decision-dir", decision_dir,
                "--decision-id", "decision-cli-repair-1",
                "--packet", packet_path,
                "--result", result_path,
                "--evidence-root", self.root,
                "--output-root", out,
            )
        self.assertEqual(3, code)
        self.assertEqual("stale", reviewed["status"])
        self.assertEqual(db_before, self.db.read_bytes())
        evidence_after = {
            p.relative_to(self.root): p.read_bytes()
            for p in self.root.rglob("*") if p.is_file() and p != self.db
        }
        self.assertEqual(evidence_before, evidence_after)
        # Output file was intentionally mutated for the stale-review demonstration only.
        self.assertNotEqual(output_before, {p.name: p.read_bytes() for p in out.iterdir()})


if __name__ == "__main__":
    import unittest
    unittest.main()
