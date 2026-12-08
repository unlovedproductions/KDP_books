"""Regression coverage for accepted-result checkpoint proposals (increment 7).

Synthetic fixtures only. Tests never fabricate real owner decisions, write
production evidence, or perform a live production checkpoint transition.
"""

from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from runtime.contracts import ContractError, EvidenceRoot, fingerprint
from runtime.plan import create_plan
from runtime.planning_cli import RECIPES
from runtime.records import Checkpoint, ELIGIBLE, review_checkpoint
from runtime.store import StoreConflict, open_store, save_checkpoint, show_record
from runtime.work_bridge import WorkBlocked
from runtime.work_checkpoint_proposal import (
    compute_proposal_fingerprint, materialize_proposed_evidence_for_tests,
    parse_proposal_request, propose_work_checkpoint,
)
from runtime.work_contracts import compute_result_fingerprint, parse_result_manifest
from runtime.work_decisions import review_work_decision, show_work_decision

from test_planning import CAPTURE, EARLIER, FUTURE, NOW
from test_work_decisions import DecisionFixture


class ProposalFixture(DecisionFixture):
    def accepted(self, step_id="market-competition", *, domain="kdp_pin", decision_id=None):
        decision_id = decision_id or f"decision-accept-{step_id}"
        if domain == "research_sample":
            self.save_sample_brief()
            prepared = self.prepare(
                "review-brief", domain_id="research_sample", plan_id="plan-2",
            )
        else:
            self.save_market_checkpoint()
            prepared = self.prepare(step_id)
        packet = prepared["packet"]
        out, ref = self.write_fixture_assessment(packet)
        manifest = self.fixture_result(packet, ref)
        request = self.decision_request(
            packet, manifest, decision="accept", decision_id=decision_id,
        )
        recorded = self.record(request, packet, manifest, out)
        self.assertTrue(recorded["acceptance_granted"])
        return packet, out, ref, manifest, recorded

    def proposal_request(self, packet, manifest, decision_record, **overrides):
        parsed = parse_result_manifest(manifest)
        request = {
            "kind": "accepted-result-checkpoint-proposal-request",
            "schema_version": 1,
            "decision_id": decision_record["decision_id"],
            "domain_id": packet["domain_id"],
            "task_id": packet["task_id"],
            "packet_id": packet["packet_id"],
            "packet_content_fingerprint": packet["content_fingerprint"],
            "result_manifest_fingerprint": compute_result_fingerprint(parsed),
            "decision_content_fingerprint": decision_record["content_fingerprint"],
            "plan_id": packet["plan_id"],
            "plan_revision": packet["plan_revision"],
            "checkpoint_id": packet["checkpoint_id"],
            "checkpoint_revision": packet["checkpoint_revision"],
            "intended_next_checkpoint_revision": packet["checkpoint_revision"] + 1,
            "expected_previous_revision": packet["checkpoint_revision"],
            "step_id": packet["step_id"],
            "agent_id": packet["agent_id"],
            "checked_outputs": [
                {key: item[key] for key in ("id", "path", "sha256", "revision")}
                for item in decision_record["checked_outputs"]
            ],
            "result_observation": {
                "asserted_at": NOW,
                "assertion_kind": "supplied-operator-assertion",
                "summary": "Fixture operator-asserted local result; not authenticated execution.",
            },
            "proposed_receipt_observed_at": NOW,
            "candidate_captured_at": NOW,
            "proposed_evidence": {
                "result_id": f"result-{packet['step_id']}",
                "result_path": f"proposed/result-{packet['step_id']}.json",
                "receipt_id": f"receipt-{packet['step_id']}",
                "receipt_path": f"proposed/receipt-{packet['step_id']}.json",
            },
            "execution_authorized": False,
            "publication_authorized": False,
        }
        request.update(overrides)
        return request

    def propose(self, request, packet, manifest, output_root, **overrides):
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
            return propose_work_checkpoint(connection, **params)

    def store_fingerprint(self):
        with open_store(self.db, readonly=True) as connection:
            rows = connection.execute(
                "SELECT domain_id, record_type, record_id, revision, payload_digest FROM records "
                "ORDER BY domain_id, record_type, record_id, revision"
            ).fetchall()
            latest = connection.execute(
                "SELECT domain_id, record_type, record_id, revision FROM latest "
                "ORDER BY domain_id, record_type, record_id"
            ).fetchall()
        return (tuple(map(tuple, rows)), tuple(map(tuple, latest)), self.db.read_bytes())


class ProposalContractTests(ProposalFixture):
    def test_unknown_fields_and_non_integer_revisions_rejected(self):
        packet, out, ref, manifest, recorded = self.accepted()
        base = self.proposal_request(packet, manifest, recorded["decision"])
        bad = deepcopy(base)
        bad["extra"] = True
        with self.assertRaisesRegex(ContractError, "unexpected"):
            parse_proposal_request(bad, clock=lambda: datetime.fromisoformat(NOW))
        for field, value in (
            ("plan_revision", True),
            ("checkpoint_revision", 1.0),
            ("intended_next_checkpoint_revision", "2"),
            ("expected_previous_revision", 0),
        ):
            broken = deepcopy(base)
            broken[field] = value
            with self.subTest(field=field, value=value):
                with self.assertRaisesRegex(ContractError, field):
                    parse_proposal_request(broken, clock=lambda: datetime.fromisoformat(NOW))

    def test_timestamp_ordering_enforced(self):
        packet, out, ref, manifest, recorded = self.accepted()
        base = self.proposal_request(packet, manifest, recorded["decision"])
        late_result = deepcopy(base)
        late_result["result_observation"] = dict(base["result_observation"])
        late_result["result_observation"]["asserted_at"] = FUTURE
        with self.assertRaisesRegex(ContractError, "future|result_observation"):
            parse_proposal_request(late_result, clock=lambda: datetime.fromisoformat(NOW))
        receipt_before_result = deepcopy(base)
        receipt_before_result["result_observation"] = dict(base["result_observation"])
        receipt_before_result["result_observation"]["asserted_at"] = NOW
        receipt_before_result["proposed_receipt_observed_at"] = EARLIER
        with self.assertRaisesRegex(ContractError, "proposed_receipt_observed_at"):
            parse_proposal_request(receipt_before_result, clock=lambda: datetime.fromisoformat(NOW))


class HappyPathProposalTests(ProposalFixture):
    def test_kdp_market_competition_proposal(self):
        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        before = self.store_fingerprint()
        decision_before = (
            self.decision_dir() / f"{recorded['decision']['decision_id']}.json"
        ).read_bytes()
        evidence_before = {
            path: path.read_bytes()
            for path in self.root.rglob("*") if path.is_file()
        }
        request = self.proposal_request(packet, manifest, recorded["decision"])
        proposal = self.propose(request, packet, manifest, out)
        self.assertEqual("proposed", proposal["status"])
        self.assertTrue(proposal["ready_to_apply"])
        self.assertFalse(proposal["checkpoint_saved"])
        self.assertFalse(proposal["evidence_written"])
        self.assertFalse(proposal["store_mutated"])
        self.assertEqual(before, self.store_fingerprint())
        self.assertEqual(
            decision_before,
            (self.decision_dir() / f"{recorded['decision']['decision_id']}.json").read_bytes(),
        )
        self.assertEqual(
            evidence_before,
            {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()},
        )
        candidate = proposal["candidate_checkpoint"]
        self.assertNotIn("market-competition", candidate["pending_actions"])
        self.assertIn(
            {"step_id": "market-competition", "outcome_evidence_id": "receipt-market-competition"},
            candidate["confirmed_actions"],
        )
        self.assertIn("reader-demand", candidate["pending_actions"])
        self.assertEqual([self.artifact], candidate["artifacts"])
        assessment = proposal["candidate_checkpoint_assessment"]
        self.assertTrue(assessment["preview"])
        self.assertTrue(assessment["unmaterialized_evidence"])
        self.assertNotIn("market-competition", assessment.get("eligible_candidates", []))

    def test_kdp_reader_demand_and_research_sample(self):
        packet, out, ref, manifest, recorded = self.accepted("reader-demand")
        proposal = self.propose(
            self.proposal_request(packet, manifest, recorded["decision"]),
            packet, manifest, out,
        )
        self.assertTrue(proposal["ready_to_apply"])
        self.assertEqual("reader-demand", proposal["bindings"]["step_id"])

        packet, out, ref, manifest, recorded = self.accepted(
            "review-brief", domain="research_sample", decision_id="decision-accept-sample",
        )
        proposal = self.propose(
            self.proposal_request(packet, manifest, recorded["decision"]),
            packet, manifest, out,
        )
        self.assertTrue(proposal["ready_to_apply"])
        self.assertEqual("research_sample", proposal["bindings"]["domain_id"])
        self.assertEqual([], proposal["candidate_checkpoint"]["pending_actions"])

    def test_overlay_assessment_and_test_only_materialization(self):
        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        proposal = self.propose(
            self.proposal_request(packet, manifest, recorded["decision"]),
            packet, manifest, out,
        )
        with open_store(self.db, readonly=True) as connection:
            saved = show_record(
                connection, "kdp_pin", "checkpoint", "checkpoint-2", revision=1, recipes=RECIPES,
            )
        original = Checkpoint.parse(saved["payload"]["record"])
        self.assertIn("market-competition", original.pending_actions)
        plan = create_plan(
            {"task_id": "listing-task", "plan_id": "plan-2", "objective": "Review the scoped book.",
             "capability": "market-discovery", "domain_id": "kdp_pin", "specialist_capacity": 2,
             "artifacts": [self.artifact], "evidence": [self.note]},
            (self.kdp, self.sample), RECIPES,
        )
        # Ordinary review of the original checkpoint is unchanged and still finds the step pending.
        original_review = review_checkpoint(
            original, plan, self.root, clock=lambda: datetime.fromisoformat(NOW),
        )
        self.assertIn("market-competition", original_review["eligible_candidates"])

        # Test-only materialization of proposed bytes, then ordinary validation without overlay.
        material_root = Path(self.enterContext(TemporaryDirectory(prefix="kdp-proposal-materialize-")))
        for path in self.root.rglob("*"):
            if path.is_file():
                target = material_root / path.relative_to(self.root)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(path.read_bytes())
        materialize_proposed_evidence_for_tests(material_root, proposal)
        materialized_review = review_checkpoint(
            Checkpoint.parse(proposal["candidate_checkpoint"]),
            plan,
            material_root,
            clock=lambda: datetime.fromisoformat(NOW),
        )
        self.assertNotIn("market-competition", materialized_review.get("eligible_candidates", []))
        self.assertFalse(materialized_review["provenance"].get("evidence_overlay"))

    def test_repeated_preview_stable_fingerprint(self):
        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        request = self.proposal_request(packet, manifest, recorded["decision"])
        first = self.propose(request, packet, manifest, out)
        second = self.propose(request, packet, manifest, out)
        self.assertEqual(first["proposal_fingerprint"], second["proposal_fingerprint"])
        self.assertEqual(first["proposal_fingerprint"], compute_proposal_fingerprint(first))
        self.assertEqual(first["request_fingerprint"], second["request_fingerprint"])


class RefusalProposalTests(ProposalFixture):
    def test_reject_and_request_changes_cannot_propose(self):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        out, ref = self.write_fixture_assessment(packet)
        manifest = self.fixture_result(packet, ref)
        for decision, decision_id in (("reject", "decision-reject-p"), ("request-changes", "decision-changes-p")):
            request = self.decision_request(
                packet, manifest, decision=decision, decision_id=decision_id,
            )
            recorded = self.record(request, packet, manifest, out)
            proposal_request = self.proposal_request(packet, manifest, recorded["decision"])
            before = self.store_fingerprint()
            with self.assertRaises(WorkBlocked):
                self.propose(proposal_request, packet, manifest, out)
            self.assertEqual(before, self.store_fingerprint())

    def test_stale_decision_and_modified_output_block(self):
        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        (out / ref["path"]).write_bytes(b"# Tampered after acceptance\n")
        request = self.proposal_request(packet, manifest, recorded["decision"])
        before = self.store_fingerprint()
        with self.assertRaises(WorkBlocked):
            self.propose(request, packet, manifest, out)
        self.assertEqual(before, self.store_fingerprint())

    def test_blocked_result_and_cross_binding_substitution(self):
        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        blocked = deepcopy(manifest)
        blocked["result_status"] = "blocked"
        blocked["blockers"] = ["Fixture blocked result"]
        request = self.proposal_request(packet, blocked, recorded["decision"])
        with self.assertRaises((WorkBlocked, ContractError)):
            self.propose(request, packet, blocked, out)

        request = self.proposal_request(packet, manifest, recorded["decision"], step_id="reader-demand")
        with self.assertRaisesRegex(ContractError, "step_id"):
            self.propose(request, packet, manifest, out)
        request = self.proposal_request(packet, manifest, recorded["decision"], domain_id="research_sample")
        with self.assertRaisesRegex(ContractError, "domain_id"):
            self.propose(request, packet, manifest, out)
        request = self.proposal_request(packet, manifest, recorded["decision"], plan_revision=9)
        with self.assertRaisesRegex(ContractError, "plan_revision"):
            self.propose(request, packet, manifest, out)
        request = self.proposal_request(
            packet, manifest, recorded["decision"], checkpoint_revision=9,
            expected_previous_revision=9, intended_next_checkpoint_revision=10,
        )
        with self.assertRaises((ContractError, StoreConflict, WorkBlocked)):
            self.propose(request, packet, manifest, out)

    def test_superseded_base_checkpoint_conflicts(self):
        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        with open_store(self.db, readonly=True) as connection:
            shown = show_record(
                connection, "kdp_pin", "checkpoint", "checkpoint-2", revision=1, recipes=RECIPES,
            )
        cp = deepcopy(shown["payload"]["record"])
        cp["blockers"] = ["Operator-supplied blocker in revision 2"]
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        request = self.proposal_request(packet, manifest, recorded["decision"])
        before = self.store_fingerprint()
        with self.assertRaisesRegex(StoreConflict, "superseded"):
            self.propose(request, packet, manifest, out)
        self.assertEqual(before, self.store_fingerprint())

    def test_already_confirmed_or_uncertain_target(self):
        from runtime.work_checkpoint_proposal import _build_candidate
        from runtime.contracts import EvidenceRef

        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        request = parse_proposal_request(
            self.proposal_request(packet, manifest, recorded["decision"]),
            clock=lambda: datetime.fromisoformat(NOW),
        )
        result_ref = EvidenceRef("result-market-competition", "proposed/result-market-competition.json", "a" * 64)
        receipt_ref = EvidenceRef("receipt-market-competition", "proposed/receipt-market-competition.json", "b" * 64)
        plan = create_plan(
            {"task_id": "listing-task", "plan_id": "plan-2", "objective": "Review the scoped book.",
             "capability": "market-discovery", "domain_id": "kdp_pin", "specialist_capacity": 2,
             "artifacts": [self.artifact], "evidence": [self.note]},
            (self.kdp, self.sample), RECIPES,
        )
        confirmed = self.checkpoint(plan)
        self.prior(confirmed, "market-competition")
        with self.assertRaises(WorkBlocked):
            _build_candidate(confirmed, request, result_ref, receipt_ref)

        uncertain = self.checkpoint(plan)
        self.prior(uncertain, "market-competition", uncertain=True)
        with self.assertRaises(WorkBlocked):
            _build_candidate(uncertain, request, result_ref, receipt_ref)

    def test_unrelated_uncertainty_preserved_in_candidate(self):
        _saved, request = self.save_market_plan()
        plan = create_plan(request, (self.kdp, self.sample), RECIPES)
        cp = self.checkpoint(plan)
        self.prior(cp, "reader-demand", uncertain=True)
        self.last_known_good(cp)
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
        prepared = self.prepare("market-competition")
        packet = prepared["packet"]
        out, ref = self.write_fixture_assessment(packet)
        manifest = self.fixture_result(packet, ref)
        recorded = self.record(
            self.decision_request(packet, manifest, decision_id="decision-accept-uncertain-peer"),
            packet, manifest, out,
        )
        proposal = self.propose(
            self.proposal_request(packet, manifest, recorded["decision"]),
            packet, manifest, out,
        )
        self.assertTrue(proposal["ready_to_apply"])
        uncertain_ids = {
            item["step_id"] for item in proposal["candidate_checkpoint"]["uncertain_actions"]
        }
        self.assertIn("reader-demand", uncertain_ids)
        self.assertEqual([], proposal["candidate_checkpoint"]["blockers"])
        self.assertIn("market-competition", [
            item["step_id"] for item in proposal["candidate_checkpoint"]["confirmed_actions"]
        ])
        self.assertNotIn("reader-demand", proposal["candidate_checkpoint"]["pending_actions"])

    def test_protected_and_unsupported_remain_excluded(self):
        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        request = self.proposal_request(
            packet, manifest, recorded["decision"], step_id="protected-release",
        )
        with self.assertRaisesRegex(ContractError, "step_id|protected|unsupported"):
            self.propose(request, packet, manifest, out)

    def test_result_predating_prerequisite_cannot_be_hidden_by_later_receipt(self):
        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        proposal_request = self.proposal_request(packet, manifest, recorded["decision"])
        proposal_request["result_observation"] = dict(proposal_request["result_observation"])
        proposal_request["result_observation"]["asserted_at"] = NOW
        proposal_request["proposed_receipt_observed_at"] = EARLIER
        with self.assertRaisesRegex(ContractError, "proposed_receipt_observed_at"):
            self.propose(proposal_request, packet, manifest, out)
        # Equal second-precision timestamps remain valid.
        ok = self.proposal_request(packet, manifest, recorded["decision"])
        proposal = self.propose(ok, packet, manifest, out)
        self.assertTrue(proposal["ready_to_apply"])

    def test_overlay_collision_and_missing_real_evidence(self):
        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        request = self.proposal_request(packet, manifest, recorded["decision"])
        request["proposed_evidence"] = dict(request["proposed_evidence"])
        request["proposed_evidence"]["result_id"] = self.note["id"]
        with self.assertRaisesRegex(ContractError, "collid|existing"):
            self.propose(request, packet, manifest, out)

        request = self.proposal_request(packet, manifest, recorded["decision"])
        (self.root / self.note["path"]).unlink()
        with self.assertRaises(WorkBlocked):
            self.propose(request, packet, manifest, out)

    def test_symlink_roots_rejected(self):
        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        request = self.proposal_request(packet, manifest, recorded["decision"])
        linked = Path(self.enterContext(TemporaryDirectory())) / "linked-evidence"
        linked.symlink_to(self.root)
        with self.assertRaisesRegex(ContractError, "symlink|evidence|rejected|links"):
            self.propose(request, packet, manifest, out, evidence_root=linked)


class ProposalCliTests(ProposalFixture):
    def test_cli_success_refusal_and_read_only(self):
        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        request = self.proposal_request(packet, manifest, recorded["decision"])
        req_path = self.root.parent / "proposal-request.json"
        packet_path = self.root.parent / "packet.json"
        result_path = self.root.parent / "result.json"
        req_path.write_text(json.dumps(request), encoding="utf-8")
        packet_path.write_text(json.dumps(packet), encoding="utf-8")
        result_path.write_text(json.dumps(manifest), encoding="utf-8")
        before = self.store_fingerprint()
        decision_before = list(self.decision_dir().iterdir())
        clock = lambda: datetime.fromisoformat(NOW)
        with patch("runtime.work_checkpoint_proposal.utc_now", clock), patch(
            "runtime.work_decisions.utc_now", clock,
        ), patch("runtime.work_bridge.utc_now", clock), patch(
            "runtime.records.utc_now", clock,
        ):
            code, payload, stdout, stderr = self.work_cli(
                "propose-work-checkpoint",
                "--proposal-request", req_path,
                "--packet", packet_path,
                "--result", result_path,
                "--evidence-root", self.root,
                "--output-root", out,
                "--decision-dir", self.decision_dir(),
            )
        self.assertEqual(0, code, msg=stderr or stdout)
        self.assertTrue(payload["ready_to_apply"])
        self.assertEqual(before, self.store_fingerprint())
        self.assertEqual(decision_before, list(self.decision_dir().iterdir()))
        self.assertEqual("", stderr)

        # Refusal path: wrong fingerprint
        bad = deepcopy(request)
        bad["decision_content_fingerprint"] = "a" * 64
        req_path.write_text(json.dumps(bad), encoding="utf-8")
        with patch("runtime.work_checkpoint_proposal.utc_now", clock), patch(
            "runtime.work_decisions.utc_now", clock,
        ), patch("runtime.work_bridge.utc_now", clock), patch(
            "runtime.records.utc_now", clock,
        ):
            code, payload, stdout, stderr = self.work_cli(
                "propose-work-checkpoint",
                "--proposal-request", req_path,
                "--packet", packet_path,
                "--result", result_path,
                "--evidence-root", self.root,
                "--output-root", out,
                "--decision-dir", self.decision_dir(),
            )
        self.assertEqual(2, code)
        self.assertEqual(before, self.store_fingerprint())


class Increment61PreservedTests(ProposalFixture):
    def test_identical_decision_retry_still_recovers_without_freshness(self):
        packet, out, ref, manifest, recorded = self.accepted("market-competition")
        (out / ref["path"]).write_bytes(b"# Changed after historical acceptance\n")
        retry = self.record(
            self.decision_request(packet, manifest, decision_id=recorded["decision"]["decision_id"]),
            packet, manifest, out,
        )
        self.assertEqual("unchanged", retry["status"])
        self.assertEqual("historical-existing", retry["decision_origin"])
        self.assertFalse(retry["newly_granted_acceptance"])
        self.assertFalse(retry["current_applicability_claimed"])
