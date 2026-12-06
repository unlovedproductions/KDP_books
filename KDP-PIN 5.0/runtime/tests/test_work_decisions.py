"""Regression coverage for operator work-result decisions (increment 6).

Fixture reviewer labels are test assertions, not real owner decisions.
"""

from copy import deepcopy
from datetime import datetime, timedelta
import json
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


if __name__ == "__main__":
    import unittest
    unittest.main()
