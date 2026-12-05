from contextlib import ExitStack, redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from runtime.contracts import ContractError, load_json
from runtime.plan import PlanningBlocked, Step, create_plan, dependency_waves
from runtime.planning_cli import RECIPES, main
from runtime.records import Checkpoint, ELIGIBLE, Handoff, review_checkpoint, validate_handoff

RUNTIME = Path(__file__).resolve().parents[1]
PACK_PATH = RUNTIME / "packs/kdp_pin/manifest.json"
SAMPLE_PATH = RUNTIME / "tests/fixtures/research_sample.json"
NOW = "2026-09-10T12:00:00Z"
CAPTURE = "2026-09-10T11:00:00Z"
EARLIER = "2026-09-10T10:00:00Z"
FUTURE = "2026-09-10T13:00:00Z"
STALE = "2026-09-09T10:00:00Z"


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kdp = load_json(PACK_PATH, "KDP pack")
        cls.sample = load_json(SAMPLE_PATH, "synthetic pack")

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.artifact = {**self.put("listing", b"Listing v2\n"), "revision": "v2"}
        self.note = self.put("input-note", b"Scoped evidence from the caller\n")
        self.request = {
            "task_id": "listing-task", "plan_id": "plan-2", "objective": "Review the scoped book.",
            "capability": "market-discovery", "domain_id": "kdp_pin",
            "artifacts": [self.artifact], "evidence": [self.note],
        }

    def put(self, name, data):
        content = data if isinstance(data, bytes) else json.dumps(data).encode()
        path = self.root / f"{name}.data"
        path.write_bytes(content)
        return {"id": name, "path": path.name, "sha256": hashlib.sha256(content).hexdigest()}

    def plan(self, **overrides):
        return create_plan(self.request | overrides, (self.kdp, self.sample), RECIPES)

    def listing_request(self):
        return {
            "artifact_id": "listing",
            "previous_fields": {"title": "Original", "subtitle": "Old subtitle", "author": "A", "format": "paperback"},
            "proposed_fields": {"title": "Revised", "author": "A", "format": "paperback", "series": "New"},
            "prior_reviews": [
                {"field": field, "value": value, "artifact_id": "listing", "revision": revision,
                 "artifact_sha256": sha, "evidence_id": "input-note"}
                for field, value, revision, sha in (
                    ("title", "Original", "v1", "1" * 64), ("subtitle", "Old subtitle", "v1", "1" * 64),
                    ("author", "A", "v2", self.artifact["sha256"]), ("format", "paperback", "v1", "1" * 64),
                )
            ],
        }

    def listing_plan(self):
        return self.plan(capability="listing-change-review", parameters=self.listing_request())

    def handoff(self, plan):
        return {
            "handoff_id": "handoff-2", "scope": asdict(plan.scope), "sender": "KDP.00", "recipient": "KDP.02",
            "transfer_scope": "One market brief", "requested_action": "Assess proposed comparables",
            "artifacts": [deepcopy(self.artifact)], "evidence": [self.note], "blockers": ["Comparable sales data is missing"],
        }

    def checkpoint(self, plan):
        return {
            "checkpoint_id": "checkpoint-2", "schema_version": 1, "scope": asdict(plan.scope), "captured_at": CAPTURE,
            "artifacts": [deepcopy(self.artifact)], "evidence": [self.note], "confirmed_actions": [],
            "pending_actions": [step.id for step in plan.steps], "uncertain_actions": [],
            "authorizations": [], "blockers": [],
        }

    def doc(self, record, kind, when, **fields):
        return {"kind": kind, "scope": deepcopy(record["scope"]), "artifacts": deepcopy(record["artifacts"]),
                "observed_at": when, **fields}

    def attach(self, record, name, data):
        ref = self.put(name, data)
        record["evidence"][:] = [item for item in record["evidence"] if item["id"] != name]
        record["evidence"].append(ref)
        return name

    def prior(self, cp, step_id, *, uncertain=False, when=None, result_when=None, receipt_overrides=None,
              disposition=None):
        when = when or (NOW if uncertain else EARLIER)
        result_when = result_when or EARLIER
        support = self.doc(cp, "local-step-result", result_when, step_id=step_id, summary="Recorded scoped result")
        disposition = disposition or {"independent-review": "passed", "human-release-approval": "approved"}.get(step_id)
        if disposition:
            support["disposition"] = disposition
        support_id = self.attach(cp, f"result-{step_id}", support)
        receipt = self.doc(cp, "local-reconciliation" if uncertain else "local-action-outcome", when,
                           step_id=step_id, outcome="local-result-recorded", supporting_evidence_id=support_id)
        receipt.update(receipt_overrides or {})
        receipt_id = self.attach(cp, f"receipt-{step_id}", receipt)
        cp["pending_actions"].remove(step_id)
        if uncertain:
            cp["uncertain_actions"].append({"step_id": step_id, "reconciliation_evidence_id": receipt_id})
        else:
            cp["confirmed_actions"].append({"step_id": step_id, "outcome_evidence_id": receipt_id})

    def last_known_good(self, cp):
        supporting = self.doc(cp, "local-artifact-verification", EARLIER, artifact_id="listing",
                              summary="Local listing revision checked; not a release decision.")
        support_id = self.attach(cp, "known-good-result", supporting)
        receipt = self.doc(cp, "last-known-good", EARLIER, artifact_id="listing", supporting_evidence_id=support_id)
        cp["last_known_good"] = self.attach(cp, "known-good", receipt)

    def authorization(self, cp, status="asserted-current", **overrides):
        step_id, requirement_id = "protected-release", "publisher-release-approval"
        auth = {"step_id": step_id, "requirement_id": requirement_id, "status": status}
        if status != "absent":
            receipt = self.doc(cp, "authorization-assertion", CAPTURE, **auth, asserted_by="Fixture publisher",
                               issued_at=EARLIER, expires_at=FUTURE)
            receipt.update(overrides)
            auth["evidence_id"] = self.attach(cp, "release-assertion", receipt)
        cp["authorizations"] = [auth]

    def review(self, cp, plan):
        return review_checkpoint(Checkpoint.parse(cp), plan, self.root, clock=lambda: datetime.fromisoformat(NOW))


class PlanningTests(Fixture):
    def test_market_discovery_justifies_bounded_local_identities(self):
        plan = self.plan()
        self.assertEqual("KDP.00", plan.coordinator.agent_id)
        self.assertEqual(["KDP.02", "KDP.04"], [step.agent_id for step in plan.steps])
        registered = {profile["id"] for profile in self.kdp["agent_profiles"]}
        self.assertTrue(all(step.reason and step.agent_id in registered for step in (plan.coordinator, *plan.steps)))
        self.assertIn("competition", plan.steps[0].reason)
        self.assertIn("demand", plan.steps[1].reason)
        self.assertEqual("planned", plan.to_dict()["status"])
        self.assertFalse(plan.to_dict()["publication_authorized"])
        self.assertEqual(self.plan().scope, plan.scope)

    def test_explicit_domain_can_disambiguate_known_active_domains(self):
        plan = self.plan(active_domains=["research_sample", "kdp_pin"])
        self.assertEqual("kdp_pin", plan.scope.domain_id)

    def test_single_active_domain_resolves_without_an_explicit_domain(self):
        self.request.pop("domain_id")
        self.assertEqual("kdp_pin", self.plan(active_domains=["kdp_pin"]).scope.domain_id)

    def test_missing_ambiguous_unknown_and_conflicting_domains_do_not_default(self):
        self.request.pop("domain_id")
        for context, reason in (
            ({}, "clarification"), ({"active_domains": ["kdp_pin", "research_sample"]}, "clarification"),
            ({"domain_id": "kdp_pin", "active_domains": ["research_sample"]}, "conflicts"),
            ({"domain_id": "missing"}, "unknown"), ({"domain_id": "kdp_pin", "active_domains": ["missing"]}, "unknown"),
        ):
            with self.subTest(context=context), self.assertRaisesRegex(PlanningBlocked, reason):
                self.plan(**context)

    def test_unsupported_capability_is_not_inferred_from_objective(self):
        with self.assertRaisesRegex(PlanningBlocked, "unsupported capability"):
            self.plan(capability="marketing", objective="Market discovery and competition")

    def test_sample_domain_uses_shared_planner_and_local_binding(self):
        plan = self.plan(domain_id="research_sample", capability="brief-review", documentation="handoff")
        self.assertEqual("research_sample.coordinator", plan.coordinator.agent_id)
        self.assertEqual(["research_sample.coordinator", "research_sample.docs"], [step.agent_id for step in plan.steps])
        self.assertEqual((("review-brief",), ("documentation-impact",)), plan.conditional_waves)
        self.assertTrue(all(not step.agent_id.startswith("KDP.") for step in plan.steps))

    def test_documentation_and_recovery_are_registered_but_triggered_only_on_demand(self):
        bindings = self.kdp["service_bindings"]
        service_ids = {binding["agent_id"] for binding in bindings.values()}
        self.assertEqual(2, len(service_ids))
        self.assertTrue(service_ids.isdisjoint(step.agent_id for step in self.plan().steps))
        doc, = self.plan(capability="documentation-impact").steps
        self.assertEqual(bindings["documentation"]["agent_id"], doc.agent_id)
        self.assertIn("affected documents", doc.reason)
        recovery, = self.plan(capability="resumption-review").steps
        self.assertEqual(bindings["recovery"]["agent_id"], recovery.agent_id)
        self.assertIn("Reconcile a prior action", recovery.reason)
        for trigger in ("interruption", "checkpoint", "uncertain-action"):
            with self.subTest(trigger=trigger):
                work = self.plan(recovery=trigger, documentation="handoff")
                self.assertEqual(("recovery-review",), work.conditional_waves[0])
                self.assertIn("acknowledgment", work.steps[-1].reason)

    def test_listing_a04_rechecks_changed_and_removed_reviews_then_human_gate(self):
        plan = self.listing_plan()
        steps = {step.id: step for step in plan.steps}
        self.assertEqual(("KDP.13", "KDP.12"), (steps["prepare-listing"].agent_id, steps["independent-review"].agent_id))
        self.assertEqual(("prepare-listing",), steps["independent-review"].depends_on)
        self.assertEqual(("independent-review",), steps["human-release-approval"].depends_on)
        self.assertIsNone(steps["human-release-approval"].agent_id)
        self.assertEqual(("human-release-approval",), steps["protected-release"].depends_on)
        self.assertEqual(["prepare-listing"], plan.to_dict()["initial_candidates"])
        self.assertIn("human release approval missing", plan.details["release_blockers"])
        self.assertEqual(
            {"title": "recheck-changed", "subtitle": "recheck-removed", "series": "first-review",
             "author": "carry-forward-candidate", "format": "review-current-revision"},
            {name: item["disposition"] for name, item in plan.details["field_review"].items()},
        )

    def test_carry_forward_reopens_when_artifact_digest_or_field_value_changes(self):
        parameters = self.listing_request()
        for field, new in (("artifact_sha256", "9" * 64), ("value", "B"), ("artifact_id", "another-listing")):
            with self.subTest(field=field):
                trial = deepcopy(parameters)
                next(review for review in trial["prior_reviews"] if review["field"] == "author")[field] = new
                plan = self.plan(capability="listing-change-review", parameters=trial)
                self.assertEqual("review-current-revision", plan.details["field_review"]["author"]["disposition"])

    def test_dependencies_and_waves_distinguish_prerequisites_from_capacity(self):
        self.assertEqual((("market-competition",), ("reader-demand",)), self.plan().conditional_waves)
        self.assertEqual((("market-competition", "reader-demand"),), self.plan(specialist_capacity=2).conditional_waves)
        plan = self.plan(specialist_capacity=3, dependencies={"market-competition": ["reader-demand"]})
        self.assertEqual((("reader-demand",), ("market-competition",)), plan.conditional_waves)
        self.assertEqual("prerequisites-unresolved", plan.to_dict()["steps"][0]["status"])
        self.assertEqual(["reader-demand"], plan.to_dict()["initial_candidates"])
        independent = (Step("doc", "specialist", "Doc", "doc"), Step("recovery", "specialist", "Recovery", "recovery"),
                       Step("coord", "coordination", "Coordinate", "commander"))
        self.assertEqual((("doc", "coord"), ("recovery",)), dependency_waves(independent, 1))

    def test_missing_steps_cycles_duplicates_and_invalid_capacity_are_rejected(self):
        for dependencies, reason in (
            ({"market-competition": ["other-domain-step"]}, "unknown step"),
            ({"other-domain-step": []}, "unknown step"),
            ({"market-competition": ["reader-demand"], "reader-demand": ["market-competition"]}, "cycle"),
            ({"market-competition": ["reader-demand", "reader-demand"]}, "duplicate"),
        ):
            with self.subTest(dependencies=dependencies), self.assertRaisesRegex(ContractError, reason):
                self.plan(dependencies=dependencies)
        for capacity in (0, 4, True, 1.5, "2"):
            with self.subTest(capacity=capacity), self.assertRaisesRegex(ContractError, "specialist_capacity"):
                self.plan(specialist_capacity=capacity)
        step = Step("repeat", "specialist", "Reason", "KDP.02")
        with self.assertRaisesRegex(ContractError, "duplicate ID"):
            dependency_waves((step, step), 3)


class HandoffTests(Fixture):
    def test_proposed_handoff_has_no_acknowledgment_and_checks_artifact(self):
        plan = self.plan()
        result = validate_handoff(Handoff.parse(self.handoff(plan)), plan, self.kdp, self.root)
        self.assertEqual("proposed", result["status"])
        self.assertIsNone(result["record"]["acknowledgment"])
        self.assertEqual(self.artifact, result["record"]["artifacts"][0])
        self.assertFalse(result["execution_authorized"])
        self.assertIn("Comparable sales data is missing", result["record"]["blockers"])

    def test_acknowledgment_is_supplied_not_authenticated_or_completed(self):
        plan = self.plan()
        record = self.handoff(plan)
        record["acknowledgment"] = {"recipient": "KDP.02", "acknowledged_at": NOW, "provenance": "fixture"}
        result = validate_handoff(Handoff.parse(record), plan, self.kdp, self.root)
        self.assertEqual("acknowledged-assertion", result["status"])
        self.assertIn("not authenticated", result["provenance"]["acknowledgment"])
        self.assertIn("task completion", result["provenance"]["not_verified"])
        self.assertFalse(result["execution_authorized"])
        record["acknowledgment"]["recipient"] = "KDP.04"
        with self.assertRaisesRegex(ContractError, "exact recipient"):
            Handoff.parse(record)

    def test_missing_recipient_wrong_agent_domain_configuration_and_revision_fail(self):
        plan = self.plan()
        record = self.handoff(plan)
        del record["recipient"]
        with self.assertRaisesRegex(ContractError, "recipient"):
            Handoff.parse(record)
        for overrides, reason in (
            ({"sender": "KDP.99"}, "identities"),
            ({"recipient": "research_sample.coordinator"}, "cross-domain"),
            ({"scope": record["scope"] | {"domain_id": "research_sample"}}, "scope.domain_id"),
            ({"artifacts": []}, "artifact references"), ({"evidence": []}, "planned evidence"),
        ):
            with self.subTest(overrides=overrides), self.assertRaisesRegex(ContractError, reason):
                trial = self.handoff(plan) | overrides
                validate_handoff(Handoff.parse(trial), plan, self.kdp, self.root)
        changed_pack = self.kdp | {"description": "Same version, different configuration"}
        with self.assertRaisesRegex(ContractError, "pack does not match"):
            validate_handoff(Handoff.parse(self.handoff(plan)), plan, changed_pack, self.root)
        (self.root / self.artifact["path"]).write_text("different bytes")
        with self.assertRaisesRegex(ContractError, "SHA-256 mismatch"):
            validate_handoff(Handoff.parse(self.handoff(plan)), plan, self.kdp, self.root)


class CheckpointTests(Fixture):
    def test_scoped_local_evidence_can_make_only_next_step_eligible(self):
        plan = self.listing_plan()
        cp = self.checkpoint(plan)
        self.prior(cp, "prepare-listing")
        result = self.review(cp, plan)
        self.assertEqual(ELIGIBLE, result["status"])
        self.assertEqual(("independent-review",), result["eligible_candidates"])
        self.assertEqual(("prepare-listing",), result["candidate_prerequisites"]["independent-review"])
        self.assertEqual(["independent-review"], result["waiting_on_prerequisites"]["human-release-approval"]["unresolved_prerequisites"])
        self.assertIn("deferred", result["authorization_requirements"]["protected-release"]["assessment"])
        self.assertEqual([], result["blockers"])
        self.assertIn("outcome is asserted", result["provenance"]["supplied_assertions"][0]["provenance"])
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["publication_authorized"])

    def test_scope_and_artifact_mismatches_block_without_checking_record_paths(self):
        plan = self.plan()
        for field, value in (("domain_id", "research_sample"), ("plan_id", "other-plan"), ("task_id", "other-task"),
                             ("pack_version", "9.0.0"), ("configuration_sha256", "7" * 64), ("plan_sha256", "6" * 64)):
            with self.subTest(field=field):
                cp = self.checkpoint(plan)
                cp["scope"][field] = value
                result = self.review(cp, plan)
                self.assertEqual("blocked", result["status"])
                self.assertIn(f"scope.{field}", " ".join(result["blockers"]))
                self.assertEqual([], result["provenance"]["locally_checked"])
        cp = self.checkpoint(plan)
        cp["artifacts"][0]["revision"] = "v1"
        self.assertIn("artifact references", " ".join(self.review(cp, plan)["blockers"]))

    def test_missing_stale_and_contradictory_evidence_block(self):
        plan = self.listing_plan()
        for case in ("missing-file", "stale-capture", "future-capture", "stale-receipt", "contradictory"):
            with self.subTest(case=case):
                cp = self.checkpoint(plan)
                self.prior(cp, "prepare-listing", when=STALE if case == "stale-receipt" else EARLIER)
                if case == "missing-file":
                    (self.root / "receipt-prepare-listing.data").unlink()
                elif case == "stale-capture":
                    cp["captured_at"] = STALE
                elif case == "future-capture":
                    cp["captured_at"] = FUTURE
                elif case == "contradictory":
                    cp["pending_actions"].append("prepare-listing")
                result = self.review(cp, plan)
                self.assertEqual("blocked", result["status"])
                expected = "missing" if case == "missing-file" else "contradictory" if case == "contradictory" else "stale or in the future"
                self.assertIn(expected, " ".join(result["blockers"]))

    def test_confirmed_receipt_must_be_scoped_and_have_a_documented_local_result(self):
        plan = self.listing_plan()
        for overrides, reason in (
            ({"step_id": "independent-review"}, "does not establish"),
            ({"outcome": "unknown"}, "does not establish"),
            ({"supporting_evidence_id": "input-note"}, "not valid UTF-8 JSON"),
            ({"supporting_evidence_id": "listing"}, "supporting result"),
        ):
            with self.subTest(overrides=overrides):
                cp = self.checkpoint(plan)
                self.prior(cp, "prepare-listing", receipt_overrides=overrides)
                self.assertIn(reason, " ".join(self.review(cp, plan)["blockers"]))
        cp = self.checkpoint(plan)
        self.prior(cp, "prepare-listing", receipt_overrides={"scope": cp["scope"] | {"task_id": "other-task"}})
        self.assertIn("scope.task_id", " ".join(self.review(cp, plan)["blockers"]))
        cp = self.checkpoint(plan)
        self.prior(cp, "independent-review")
        self.assertIn("unresolved or later prerequisite prepare-listing", " ".join(self.review(cp, plan)["blockers"]))

    def test_uncertain_action_blocks_then_local_reconciliation_can_clear_it_without_retry(self):
        plan = self.plan(recovery="uncertain-action")
        cp = self.checkpoint(plan)
        self.last_known_good(cp)
        cp["pending_actions"].remove("recovery-review")
        cp["uncertain_actions"] = [{"step_id": "recovery-review"}]
        denied = self.review(cp, plan)
        self.assertEqual("blocked", denied["status"])
        self.assertIn("uncertain prior action; reconciliation required", " ".join(denied["blockers"]))
        self.assertEqual((), denied["eligible_candidates"])
        cp["uncertain_actions"].clear()
        cp["pending_actions"].insert(0, "recovery-review")
        self.prior(cp, "recovery-review", uncertain=True)
        result = self.review(cp, plan)
        self.assertEqual(ELIGIBLE, result["status"])
        self.assertEqual(("market-competition",), result["eligible_candidates"])
        self.assertNotIn("recovery-review", result["eligible_candidates"])
        self.assertFalse(result["execution_authorized"])

    def test_recovery_requires_accessible_applicable_last_known_good(self):
        plan = self.plan(capability="resumption-review")
        cp = self.checkpoint(plan)
        self.assertIn("last-known-good", " ".join(self.review(cp, plan)["blockers"]))
        self.last_known_good(cp)
        self.assertEqual(ELIGIBLE, self.review(cp, plan)["status"])
        (self.root / "known-good-result.data").unlink()
        self.assertIn("known-good-result", " ".join(self.review(cp, plan)["blockers"]))

    def test_human_decision_is_not_an_executor_candidate(self):
        plan = self.listing_plan()
        cp = self.checkpoint(plan)
        self.prior(cp, "prepare-listing")
        self.prior(cp, "independent-review")
        result = self.review(cp, plan)
        self.assertEqual("blocked", result["status"])
        self.assertTrue(result["waiting_on_prerequisites"]["human-release-approval"]["human_decision_required"])

    def test_failed_review_and_denied_human_decision_cannot_satisfy_release_gates(self):
        plan = self.listing_plan()
        for failing_step, disposition, expected in (("independent-review", "failed", "passed"),
                                                    ("human-release-approval", "denied", "approved")):
            with self.subTest(failing_step=failing_step):
                cp = self.checkpoint(plan)
                for step in ("prepare-listing", "independent-review", "human-release-approval"):
                    self.prior(cp, step, disposition=disposition if step == failing_step else None)
                self.authorization(cp)
                result = self.review(cp, plan)
                self.assertEqual("blocked", result["status"])
                self.assertIn(f"required {expected} disposition", " ".join(result["blockers"]))
                self.assertEqual((), result["eligible_candidates"])

    def test_protected_action_blocks_absent_expired_and_revoked_authorization(self):
        plan = self.listing_plan()
        cp = self.checkpoint(plan)
        for step in ("prepare-listing", "independent-review", "human-release-approval"):
            self.prior(cp, step)
        for status, expiry, reason in (("absent", FUTURE, "absent"), ("revoked", FUTURE, "revoked"),
                                       ("asserted-current", NOW, "expired"), ("expired", FUTURE, "expired")):
            with self.subTest(status=status, expiry=expiry):
                trial = deepcopy(cp)
                self.authorization(trial, status, expires_at=expiry)
                result = self.review(trial, plan)
                self.assertEqual("blocked", result["status"])
                self.assertIn(reason, " ".join(result["blockers"]))
        cp["authorizations"] = [{"step_id": "protected-release", "requirement_id": "publisher-release-approval",
                                 "status": True}]
        with self.assertRaisesRegex(ContractError, "authorization status"):
            Checkpoint.parse(cp)

    def test_current_authorization_assertion_never_becomes_permission_or_proves_external_action(self):
        plan = self.listing_plan()
        cp = self.checkpoint(plan)
        for step in ("prepare-listing", "independent-review", "human-release-approval"):
            self.prior(cp, step)
        self.authorization(cp, issued_at="2026-09-10T09:00:00Z")
        self.assertIn("predates the required human decision", " ".join(self.review(cp, plan)["blockers"]))
        self.authorization(cp)
        result = self.review(cp, plan)
        self.assertEqual(ELIGIBLE, result["status"])
        self.assertEqual(("protected-release",), result["eligible_candidates"])
        self.assertIn("live authorization unverified", result["authorization_requirements"]["protected-release"]["assessment"])
        self.assertFalse(result["publication_authorized"])
        self.authorization(cp, step_id="prepare-listing")
        self.assertIn("contradicts", " ".join(self.review(cp, plan)["blockers"]))
        self.authorization(cp)
        self.prior(cp, "protected-release", uncertain=True)
        result = self.review(cp, plan)
        self.assertIn("protected prior action outcome cannot be established", " ".join(result["blockers"]))

    def test_later_receipt_cannot_hide_review_result_before_preparation(self):
        plan = self.listing_plan()
        cp = self.checkpoint(plan)
        self.prior(cp, "prepare-listing", when=EARLIER, result_when=EARLIER)
        self.prior(cp, "independent-review", when="2026-09-10T10:30:00Z", result_when="2026-09-10T09:00:00Z")
        self.prior(cp, "human-release-approval", when="2026-09-10T10:45:00Z",
                   result_when="2026-09-10T10:45:00Z")
        self.authorization(cp, issued_at="2026-09-10T10:50:00Z")
        result = self.review(cp, plan)
        blockers = " ".join(result["blockers"])
        self.assertEqual("blocked", result["status"])
        self.assertEqual((), result["eligible_candidates"])
        self.assertIn("supporting-result chronology contradicts prerequisite prepare-listing", blockers)
        self.assertIn("independent-review result observed_at 2026-09-10T09:00:00Z", blockers)
        self.assertIn("prepare-listing result observed_at 2026-09-10T10:00:00Z", blockers)
        self.assertIn("later receipt cannot hide", blockers)
        self.assertIn("deferred", result["authorization_requirements"]["protected-release"]["assessment"])
        self.assertIn("human-release-approval",
                      result["waiting_on_prerequisites"]["protected-release"]["unresolved_prerequisites"])
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["publication_authorized"])

    def test_later_receipt_cannot_hide_decision_result_before_review(self):
        plan = self.listing_plan()
        cp = self.checkpoint(plan)
        self.prior(cp, "prepare-listing", when=EARLIER, result_when=EARLIER)
        self.prior(cp, "independent-review", when="2026-09-10T10:20:00Z", result_when="2026-09-10T10:20:00Z")
        self.prior(cp, "human-release-approval", when="2026-09-10T10:45:00Z",
                   result_when="2026-09-10T10:10:00Z")
        self.authorization(cp, issued_at="2026-09-10T10:50:00Z")
        result = self.review(cp, plan)
        blockers = " ".join(result["blockers"])
        self.assertEqual("blocked", result["status"])
        self.assertEqual((), result["eligible_candidates"])
        self.assertIn("supporting-result chronology contradicts prerequisite independent-review", blockers)
        self.assertIn("human-release-approval result observed_at 2026-09-10T10:10:00Z", blockers)
        self.assertNotIn("protected-release", result["eligible_candidates"])

    def test_correctly_ordered_supporting_results_keep_local_eligibility_only(self):
        plan = self.listing_plan()
        cp = self.checkpoint(plan)
        self.prior(cp, "prepare-listing", when=EARLIER, result_when=EARLIER)
        self.prior(cp, "independent-review", when="2026-09-10T10:15:00Z", result_when="2026-09-10T10:15:00Z")
        self.prior(cp, "human-release-approval", when="2026-09-10T10:30:00Z",
                   result_when="2026-09-10T10:30:00Z")
        self.authorization(cp, issued_at="2026-09-10T10:40:00Z")
        result = self.review(cp, plan)
        self.assertEqual(ELIGIBLE, result["status"])
        self.assertEqual(("protected-release",), result["eligible_candidates"])
        self.assertEqual([], result["blockers"])
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["publication_authorized"])
        assertion = next(item for item in result["provenance"]["supplied_assertions"] if item["step_id"] == "independent-review")
        self.assertEqual("2026-09-10T10:15:00Z", assertion["result_observed_at"])
        self.assertEqual("2026-09-10T10:15:00Z", assertion["receipt_observed_at"])

    def test_delayed_receipt_assesses_result_order_separately(self):
        plan = self.listing_plan()
        cp = self.checkpoint(plan)
        self.prior(cp, "prepare-listing", when=EARLIER, result_when=EARLIER)
        self.prior(cp, "independent-review", when="2026-09-10T10:45:00Z", result_when="2026-09-10T10:15:00Z")
        result = self.review(cp, plan)
        self.assertEqual("blocked", result["status"])
        self.assertTrue(result["waiting_on_prerequisites"]["human-release-approval"]["human_decision_required"])
        self.assertEqual((), result["eligible_candidates"])
        assertion = next(item for item in result["provenance"]["supplied_assertions"] if item["step_id"] == "independent-review")
        self.assertEqual("2026-09-10T10:15:00Z", assertion["result_observed_at"])
        self.assertEqual("2026-09-10T10:45:00Z", assertion["receipt_observed_at"])

    def test_delayed_reconciliation_cannot_hide_inconsistent_supporting_result(self):
        plan = self.plan(recovery="uncertain-action", dependencies={"reader-demand": ["market-competition"]})
        cp = self.checkpoint(plan)
        self.last_known_good(cp)
        self.prior(cp, "market-competition", when=EARLIER, result_when=EARLIER)
        self.prior(cp, "reader-demand", uncertain=True, when=NOW, result_when="2026-09-10T09:30:00Z")
        result = self.review(cp, plan)
        blockers = " ".join(result["blockers"])
        self.assertEqual("blocked", result["status"])
        self.assertEqual((), result["eligible_candidates"])
        self.assertIn("supporting-result chronology contradicts prerequisite market-competition", blockers)
        self.assertNotIn("reader-demand", result["eligible_candidates"])
        self.assertFalse(result["execution_authorized"])

    def test_equal_supporting_result_timestamps_satisfy_prerequisite_order(self):
        plan = self.listing_plan()
        cp = self.checkpoint(plan)
        self.prior(cp, "prepare-listing", when=EARLIER, result_when=EARLIER)
        self.prior(cp, "independent-review", when=EARLIER, result_when=EARLIER)
        result = self.review(cp, plan)
        self.assertEqual("blocked", result["status"])
        self.assertEqual([], [b for b in result["blockers"] if "chronology" in b])
        self.assertTrue(result["waiting_on_prerequisites"]["human-release-approval"]["human_decision_required"])
        self.assertEqual((), result["eligible_candidates"])

    def test_authorization_cannot_rescue_rejected_supporting_result_chronology(self):
        plan = self.listing_plan()
        cp = self.checkpoint(plan)
        self.prior(cp, "prepare-listing", when=EARLIER, result_when=EARLIER)
        self.prior(cp, "independent-review", when="2026-09-10T10:30:00Z", result_when="2026-09-10T09:00:00Z")
        self.prior(cp, "human-release-approval", when="2026-09-10T10:45:00Z",
                   result_when="2026-09-10T10:45:00Z")
        self.authorization(cp, issued_at="2026-09-10T10:50:00Z", expires_at=FUTURE)
        result = self.review(cp, plan)
        self.assertEqual("blocked", result["status"])
        self.assertEqual((), result["eligible_candidates"])
        self.assertIn("supporting-result chronology", " ".join(result["blockers"]))
        self.assertIn("deferred", result["authorization_requirements"]["protected-release"]["assessment"])
        self.assertNotIn("live authorization unverified",
                         result["authorization_requirements"]["protected-release"]["assessment"])
        self.assertFalse(result["publication_authorized"])

    def test_digest_mismatch_and_symlink_hardlink_and_traversal_are_confined(self):
        plan = self.plan()
        cp = self.checkpoint(plan)
        path = self.root / self.artifact["path"]
        path.write_bytes(b"wrong revision")
        self.assertIn("SHA-256 mismatch", " ".join(self.review(cp, plan)["blockers"]))
        with TemporaryDirectory() as outside:
            path.unlink()
            foreign = Path(outside) / "outside.data"
            foreign.write_bytes(b"Listing v2\n")
            path.symlink_to(foreign)
            result = self.review(cp, plan)
            self.assertEqual("blocked", result["status"])
            self.assertFalse(any(item["id"] == "listing" for item in result["provenance"]["locally_checked"]))
            path.unlink()
            os.link(foreign, path)
            self.assertIn("single-link", " ".join(self.review(cp, plan)["blockers"]))
            (self.root / "linked-directory").symlink_to(outside, target_is_directory=True)
            cp["evidence"].append({"id": "escape", "path": "linked-directory/outside.data", "sha256": self.artifact["sha256"]})
            checked = self.review(cp, plan)
            self.assertEqual("blocked", checked["status"])
            self.assertFalse(any(item["id"] == "escape" for item in checked["provenance"]["locally_checked"]))
            for value in ("../outside.data", str(foreign), ".env", "folder//data"):
                with self.subTest(value=value), self.assertRaisesRegex(ContractError, "relative evidence path"):
                    Checkpoint.parse(cp | {"evidence": [self.note | {"path": value}]})


class BoundaryAndCliTests(Fixture):
    def test_planning_and_validation_are_read_only_and_make_no_external_calls(self):
        plan = self.plan(documentation="impact", recovery="checkpoint")
        cp, handoff = self.checkpoint(plan), self.handoff(plan)
        self.last_known_good(cp)
        before = deepcopy((self.request, cp, handoff))
        files_before = {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in self.root.iterdir()}
        with ExitStack() as stack:
            for call in ("socket.socket", "subprocess.Popen", "threading.Thread.start", "threading.Timer",
                         "os.system", "os.link", "runtime.register.register_pack"):
                stack.enter_context(patch(call, side_effect=AssertionError(f"disallowed call: {call}")))
            self.plan(documentation="impact", recovery="checkpoint")
            validate_handoff(Handoff.parse(handoff), plan, self.kdp, self.root)
            self.assertEqual(ELIGIBLE, self.review(cp, plan)["status"])
        self.assertEqual(before, (self.request, cp, handoff))
        self.assertEqual(files_before, {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in self.root.iterdir()})

    def cli(self, action, request, record=None):
        request_file = self.root / self.put("request", request)["path"]
        args = [action, "--pack", str(PACK_PATH), "--request", str(request_file)]
        if record is not None:
            record_file = self.root / self.put("record", record)["path"]
            args.extend(("--record", str(record_file), "--evidence-root", str(self.root)))
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(args)
        return code, json.loads(out.getvalue() or err.getvalue())

    def test_cli_valid_and_blocked_results_have_different_exit_codes(self):
        code, result = self.cli("plan", self.request)
        self.assertEqual((0, "planned"), (code, result["status"]))
        plan = self.plan()
        code, result = self.cli("validate-handoff", self.request, self.handoff(plan))
        self.assertEqual((0, "proposed"), (code, result["status"]))
        cp = self.checkpoint(plan)
        with patch("runtime.planning_cli.review_checkpoint",
                   side_effect=lambda cp, plan, root: review_checkpoint(cp, plan, root, clock=lambda: datetime.fromisoformat(NOW))):
            code, result = self.cli("review-checkpoint", self.request, cp)
            self.assertEqual((0, ELIGIBLE), (code, result["status"]))
            cp["uncertain_actions"] = [{"step_id": cp["pending_actions"].pop(0)}]
            code, result = self.cli("review-checkpoint", self.request, cp)
            self.assertEqual((3, "blocked"), (code, result["status"]))
        code, result = self.cli("plan", self.request | {"capability": "unspecified"})
        self.assertEqual((3, "blocked"), (code, result["status"]))

    def test_cli_chronology_contradiction_is_blocked_with_exit_code_3(self):
        plan = self.listing_plan()
        request = self.request | {"capability": "listing-change-review", "parameters": self.listing_request()}
        cp = self.checkpoint(plan)
        self.prior(cp, "prepare-listing", when=EARLIER, result_when=EARLIER)
        self.prior(cp, "independent-review", when="2026-09-10T10:30:00Z", result_when="2026-09-10T09:00:00Z")
        with patch("runtime.planning_cli.review_checkpoint",
                   side_effect=lambda checkpoint, planned, root: review_checkpoint(
                       checkpoint, planned, root, clock=lambda: datetime.fromisoformat(NOW))):
            code, result = self.cli("review-checkpoint", request, cp)
        self.assertEqual((3, "blocked"), (code, result["status"]))
        self.assertEqual([], result["eligible_candidates"])
        self.assertIn("supporting-result chronology", " ".join(result["blockers"]))
        self.assertFalse(result["publication_authorized"])

    def test_cli_invalid_and_unexpected_failures_are_distinct(self):
        code, result = self.cli("plan", self.request | {"specialist_capacity": 9})
        self.assertEqual((2, "invalid-input"), (code, result["error"]))
        with patch("runtime.planning_cli.create_plan", side_effect=RuntimeError("internal detail")):
            code, result = self.cli("plan", self.request)
        self.assertEqual((4, "unexpected-failure"), (code, result["error"]))
        self.assertNotIn("internal detail", result["message"])
