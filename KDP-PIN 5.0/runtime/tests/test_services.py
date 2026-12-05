from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from runtime.contracts import ContractError
from runtime.plan import create_plan
from runtime.planning_cli import RECIPES
from runtime.service_cli import main as service_main
from runtime.services.documentation import assess_documentation, parse_documentation_request
from runtime.services.recovery import assess_recovery as assess_recovery_service
from runtime.store import (
    StoreError, initialize_store, open_store, save_checkpoint, save_plan, show_record,
)

from test_planning import CAPTURE, EARLIER, FUTURE, NOW, Fixture
from test_store import StoreFixture

RUNTIME = Path(__file__).resolve().parents[1]


class ServiceFixture(StoreFixture):
    def save_doc_plan(self, **overrides):
        request = {
            "task_id": "doc-task",
            "plan_id": "doc-plan",
            "objective": "Inventory scoped documentation.",
            "capability": "documentation-impact",
            "domain_id": "kdp_pin",
            "artifacts": [self.artifact],
            "evidence": [self.note],
        } | overrides
        with open_store(self.db) as connection:
            return save_plan(
                connection, request, (self.kdp, self.sample), RECIPES,
                clock=lambda: datetime.fromisoformat(NOW),
            )

    def save_recovery_plan(self, **overrides):
        request = {
            "task_id": "recovery-task",
            "plan_id": "recovery-plan",
            "objective": "Explain a local checkpoint.",
            "capability": "resumption-review",
            "domain_id": "kdp_pin",
            "artifacts": [self.artifact],
            "evidence": [self.note],
        } | overrides
        with open_store(self.db) as connection:
            return save_plan(
                connection, request, (self.kdp, self.sample), RECIPES,
                clock=lambda: datetime.fromisoformat(NOW),
            )

    def document_bytes(self, name, data=b"Scoped document body\n"):
        path = self.root / f"{name}.md"
        path.write_bytes(data)
        return {
            "id": name,
            "path": path.name,
            "declared_revision": "v1",
            "expected_sha256": hashlib.sha256(data).hexdigest(),
            "owner": "KDP.00",
            "authoritative_source": "local-fixture",
            "review_status": "draft",
            "relationships": [],
            "changed_document_ids": [],
            "impact_statements": [{
                "document_id": name,
                "statement": "Caller asserts no further impacted documents in this inventory.",
                "rationale_kind": "no-impact-rationale",
            }],
            "evidence": [],
        }

    def documentation_request(self, documents, **overrides):
        return {
            "schema_version": 1,
            "domain_id": "kdp_pin",
            "plan_id": "doc-plan",
            "plan_revision": 1,
            "documents": documents,
        } | overrides

    def service_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = service_main(["--db", str(self.db), *map(str, argv)])
        stdout, stderr = out.getvalue().strip(), err.getvalue().strip()
        payload = {}
        for text in (stdout, stderr):
            if not text:
                continue
            try:
                payload = json.loads(text)
                break
            except json.JSONDecodeError:
                start, end = text.find("{"), text.rfind("}")
                if start >= 0 and end > start:
                    payload = json.loads(text[start:end + 1])
                    break
        return code, payload, stdout, stderr

    def save_recovery_checkpoint(self, mutate=None, *, expected_previous_revision=None):
        self.save_recovery_plan()
        plan = create_plan({
            "task_id": "recovery-task", "plan_id": "recovery-plan",
            "objective": "Explain a local checkpoint.", "capability": "resumption-review",
            "domain_id": "kdp_pin", "artifacts": [self.artifact], "evidence": [self.note],
        }, (self.kdp, self.sample), RECIPES)
        cp = self.checkpoint(plan)
        self.last_known_good(cp)
        if mutate:
            mutate(cp, plan)
        with open_store(self.db) as connection:
            saved = save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), expected_previous_revision=expected_previous_revision,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        return plan, cp, saved

    def assess_recovery(self, connection, **overrides):
        params = {
            "domain_id": "kdp_pin",
            "plan_id": "recovery-plan",
            "plan_revision": 1,
            "checkpoint_id": "checkpoint-2",
            "checkpoint_revision": 1,
            "recipes": RECIPES,
            "evidence_root": self.root,
            "clock": lambda: datetime.fromisoformat(NOW),
        }
        params.update(overrides)
        return assess_recovery_service(connection, **params)


class SharedBindingTests(ServiceFixture):
    def test_correct_service_selected_from_saved_manifest_and_plan(self):
        self.save_doc_plan()
        doc = self.document_bytes("guide")
        request = self.documentation_request([doc])
        with open_store(self.db, readonly=True) as connection:
            result = assess_documentation(
                connection, request, RECIPES, self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertEqual("documentation-assessment", result["kind"])
        self.assertEqual("kdp.documentation-agent", result["service"]["agent_id"])
        self.assertEqual("local.documentation", result["service"]["implementation"])
        self.assertEqual("documentation-impact", result["service"]["step_id"])
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["publication_authorized"])

        self.save_recovery_plan()
        plan = create_plan({
            "task_id": "recovery-task", "plan_id": "recovery-plan",
            "objective": "Explain a local checkpoint.", "capability": "resumption-review",
            "domain_id": "kdp_pin", "artifacts": [self.artifact], "evidence": [self.note],
        }, (self.kdp, self.sample), RECIPES)
        cp = self.checkpoint(plan)
        self.last_known_good(cp)
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
            recovery = assess_recovery_service(
                connection, domain_id="kdp_pin", plan_id="recovery-plan", plan_revision=1,
                checkpoint_id="checkpoint-2", checkpoint_revision=1, recipes=RECIPES,
                evidence_root=self.root, clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertEqual("kdp.recovery-agent", recovery["service"]["agent_id"])
        self.assertEqual("local.recovery", recovery["service"]["implementation"])
        self.assertEqual("recovery-review", recovery["service"]["step_id"])
        self.assertNotEqual(result["service"]["agent_id"], recovery["service"]["agent_id"])

    def test_missing_service_step_rejected(self):
        self.save_plan()
        doc = self.document_bytes("guide")
        request = self.documentation_request([doc], plan_id="plan-2")
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(ContractError, "does not select the documentation service"):
                assess_documentation(
                    connection, request, RECIPES, self.root,
                    clock=lambda: datetime.fromisoformat(NOW),
                )

    def test_wrong_plan_revision_and_task_binding_rejected(self):
        self.save_doc_plan()
        doc = self.document_bytes("guide")
        request = self.documentation_request([doc], plan_revision=9)
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaises(StoreError):
                assess_documentation(
                    connection, request, RECIPES, self.root,
                    clock=lambda: datetime.fromisoformat(NOW),
                )

    def test_kdp_and_synthetic_domain_isolation(self):
        self.save_doc_plan()
        sample_request = {
            "task_id": "doc-task", "plan_id": "doc-plan", "objective": "Inventory synthetic docs.",
            "capability": "documentation-impact", "domain_id": "research_sample",
            "artifacts": [self.artifact], "evidence": [self.note],
        }
        with open_store(self.db) as connection:
            save_plan(
                connection, sample_request, (self.kdp, self.sample), RECIPES,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        doc = self.document_bytes("guide")
        kdp_request = self.documentation_request([doc])
        sample_assessment = self.documentation_request([doc], domain_id="research_sample")
        with open_store(self.db, readonly=True) as connection:
            kdp = assess_documentation(
                connection, kdp_request, RECIPES, self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            sample = assess_documentation(
                connection, sample_assessment, RECIPES, self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertEqual("kdp_pin", kdp["domain_id"])
        self.assertEqual("kdp.documentation-agent", kdp["service"]["agent_id"])
        self.assertEqual("research_sample", sample["domain_id"])
        self.assertEqual("research_sample.docs", sample["service"]["agent_id"])
        self.assertEqual("doc-plan", kdp["plan_binding"]["plan_id"])
        self.assertEqual("doc-plan", sample["plan_binding"]["plan_id"])
        self.assertNotEqual(kdp["plan_binding"]["plan_sha256"], sample["plan_binding"]["plan_sha256"])

    def test_existing_saved_plans_remain_reconstructible(self):
        saved = self.save_plan()
        with open_store(self.db, readonly=True) as connection:
            shown = show_record(connection, "kdp_pin", "plan", "plan-2", revision=1, recipes=RECIPES)
        self.assertEqual("compatible", shown["reconstruction"]["status"])
        self.assertEqual(saved["record"]["payload_digest"], shown["record"]["payload_digest"])


class DocumentationAssessmentTests(ServiceFixture):
    def test_valid_explicit_inventory(self):
        self.save_doc_plan()
        doc = self.document_bytes("guide")
        request = self.documentation_request([doc])
        with open_store(self.db, readonly=True) as connection:
            result = assess_documentation(
                connection, request, RECIPES, self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertEqual("complete-within-declared-scope", result["status"])
        self.assertEqual(1, len(result["document_inventory"]))
        self.assertEqual("local-sha256-match", result["document_inventory"][0]["local_verification"]["check"])
        self.assertEqual([], result["missing_or_unknown"])
        self.assertIn("no-impact-rationale", result["affected_documents"][0]["basis"])
        self.assertNotIn("Scoped document body", json.dumps(result))

    def test_missing_owner_and_source_remain_unknown(self):
        self.save_doc_plan()
        doc = self.document_bytes("guide")
        doc["owner"] = "unknown"
        doc["authoritative_source"] = "unknown"
        request = self.documentation_request([doc])
        with open_store(self.db, readonly=True) as connection:
            result = assess_documentation(
                connection, request, RECIPES, self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        gaps = {item["gap"] for item in result["missing_or_unknown"]}
        self.assertIn("unknown-owner", gaps)
        self.assertIn("unknown-authoritative-source", gaps)
        self.assertEqual("blocked", result["status"])

    def test_missing_document_and_digest_mismatch_produce_gaps(self):
        self.save_doc_plan()
        missing = self.document_bytes("absent")
        (self.root / "absent.md").unlink()
        mismatch = self.document_bytes("changed", b"original\n")
        (self.root / "changed.md").write_bytes(b"tampered\n")
        request = self.documentation_request([missing, mismatch])
        with open_store(self.db, readonly=True) as connection:
            result = assess_documentation(
                connection, request, RECIPES, self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        gaps = {item["gap"] for item in result["missing_or_unknown"]}
        self.assertTrue({"missing-file", "digest-mismatch"} <= gaps)
        self.assertEqual("blocked", result["status"])
        before = (self.root / "changed.md").read_bytes()
        self.assertEqual(b"tampered\n", before)

    def test_unsafe_paths_and_malformed_relationships_rejected(self):
        with self.assertRaisesRegex(ContractError, "reference path"):
            parse_documentation_request(self.documentation_request([{
                **self.document_bytes("guide"),
                "path": "../escape.md",
            }]))
        doc = self.document_bytes("guide")
        doc["relationships"] = [{"target_id": "missing-doc", "kind": "depends-on"}]
        with self.assertRaisesRegex(ContractError, "unknown document"):
            parse_documentation_request(self.documentation_request([doc]))
        with self.assertRaisesRegex(ContractError, "at least one document"):
            parse_documentation_request(self.documentation_request([]))
        duplicate = self.document_bytes("guide")
        with self.assertRaisesRegex(ContractError, "duplicate"):
            parse_documentation_request(self.documentation_request([duplicate, deepcopy(duplicate)]))

    def test_declared_dependency_impact_is_traceable(self):
        self.save_doc_plan()
        primary = self.document_bytes("primary")
        dependent = self.document_bytes("dependent")
        primary["relationships"] = [{
            "target_id": "dependent", "kind": "impacts", "reason": "Shared glossary terms",
        }]
        primary["changed_document_ids"] = ["dependent"]
        primary["impact_statements"] = [{
            "document_id": "dependent",
            "statement": "Glossary change requires dependent revision",
            "rationale_kind": "declared-impact",
        }]
        dependent["impact_statements"] = [{
            "document_id": "dependent",
            "statement": "Receives glossary impact",
            "rationale_kind": "declared-impact",
        }]
        request = self.documentation_request([primary, dependent])
        with open_store(self.db, readonly=True) as connection:
            result = assess_documentation(
                connection, request, RECIPES, self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        bases = {item["basis"] for item in result["affected_documents"]}
        self.assertIn("declared-relationship", bases)
        self.assertIn("declared-changed-document", bases)
        self.assertIn("declared-impact", bases)
        self.assertEqual([], result["change_impact_coverage"])

    def test_missing_dependency_coverage_is_unknown_not_no_impact(self):
        self.save_doc_plan()
        doc = self.document_bytes("guide")
        doc["impact_statements"] = []
        doc["relationships"] = []
        doc["changed_document_ids"] = []
        request = self.documentation_request([doc])
        with open_store(self.db, readonly=True) as connection:
            result = assess_documentation(
                connection, request, RECIPES, self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertEqual("unknown", result["change_impact_coverage"][0]["change_impact_coverage"])
        self.assertNotIn("no impact", json.dumps(result).lower().replace("no-impact", ""))
        self.assertEqual("blocked", result["status"])

    def test_provisional_when_documentation_depends_on_unfinished_work(self):
        with open_store(self.db) as connection:
            save_plan(
                connection,
                self.request | {"documentation": "impact"},
                (self.kdp, self.sample),
                RECIPES,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        doc = self.document_bytes("guide")
        request = self.documentation_request([doc], plan_id="plan-2")
        with open_store(self.db, readonly=True) as connection:
            result = assess_documentation(
                connection, request, RECIPES, self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertTrue(result["provisional"])
        self.assertTrue(result["unresolved_prerequisites"])
        self.assertIn(result["status"], ("provisional", "blocked"))

    def test_report_remains_bounded_and_does_not_copy_bodies(self):
        self.save_doc_plan()
        secret = b"CREDENTIAL=do-not-copy\n" + (b"x" * 1000)
        doc = self.document_bytes("bounded-doc", secret)
        request = self.documentation_request([doc])
        with open_store(self.db, readonly=True) as connection:
            result = assess_documentation(
                connection, request, RECIPES, self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        encoded = json.dumps(result)
        self.assertNotIn("CREDENTIAL=do-not-copy", encoded)
        self.assertLessEqual(len(encoded.encode()), 256 * 1024)


class RecoveryAssessmentTests(ServiceFixture):
    def test_valid_assessment_from_saved_state(self):
        self.save_recovery_checkpoint()
        with open_store(self.db, readonly=True) as connection:
            result = self.assess_recovery(connection)
        self.assertEqual("recovery-assessment", result["kind"])
        self.assertEqual("explained-eligible-for-later-executor-review", result["status"])
        self.assertIn("fresh_review", result)
        self.assertEqual([], result["blockers"])
        self.assertEqual(1, result["checkpoint_binding"]["checkpoint_revision"])
        self.assertFalse(result["execution_authorized"])
        self.assertTrue(result["candidate_steps"])
        self.assertFalse(result["candidate_steps"][0]["permission"])

    def test_uncertain_actions_remain_unresolved_without_suitable_evidence(self):
        def mutate(cp, plan):
            cp["pending_actions"].remove("recovery-review")
            cp["uncertain_actions"] = [{"step_id": "recovery-review"}]

        self.save_recovery_checkpoint(mutate)
        with open_store(self.db, readonly=True) as connection:
            result = self.assess_recovery(connection)
        self.assertEqual("blocked", result["status"])
        self.assertTrue(result["unresolved_uncertainty"])
        self.assertEqual([], result["locally_reconciled_actions"])
        self.assertIn("uncertain", " ".join(result["blockers"]).lower())

    def test_missing_or_stale_evidence_blocks(self):
        self.save_recovery_checkpoint()
        (self.root / "known-good.data").unlink()
        with open_store(self.db, readonly=True) as connection:
            missing = self.assess_recovery(connection)
            stale = self.assess_recovery(
                connection, clock=lambda: datetime.fromisoformat(NOW) + timedelta(hours=30),
            )
        self.assertEqual("blocked", missing["status"])
        self.assertEqual("blocked", stale["status"])
        self.assertTrue(missing["resolution_needs"])

    def test_last_known_good_gaps_remain_explicit(self):
        def mutate(cp, _plan):
            cp.pop("last_known_good", None)

        self.save_recovery_checkpoint(mutate)
        with open_store(self.db, readonly=True) as connection:
            result = self.assess_recovery(connection)
        self.assertEqual("blocked", result["status"])
        self.assertIn("last-known-good", " ".join(result["blockers"]))

    def test_increment_2_1_chronology_contradiction_remains_blocked(self):
        self.save_plan(recovery="checkpoint", capability="listing-change-review",
                       parameters=self.listing_request())
        plan = create_plan(
            self.request | {
                "recovery": "checkpoint",
                "capability": "listing-change-review",
                "parameters": self.listing_request(),
            },
            (self.kdp, self.sample),
            RECIPES,
        )
        cp = self.checkpoint(plan)
        self.last_known_good(cp)
        self.prior(cp, "prepare-listing", when=EARLIER, result_when=EARLIER)
        self.prior(cp, "independent-review", when="2026-09-10T10:30:00Z", result_when="2026-09-10T09:00:00Z")
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
            result = self.assess_recovery(connection, plan_id="plan-2")
        self.assertEqual("blocked", result["status"])
        self.assertIn("supporting-result chronology", " ".join(result["blockers"]))

    def test_stored_revision_1_9_rejected(self):
        self.save_recovery_checkpoint()
        raw = sqlite3.connect(str(self.db))
        try:
            raw.execute(
                "UPDATE records SET plan_revision = 1.9 "
                "WHERE domain_id = ? AND record_type = ? AND record_id = ?",
                ("kdp_pin", "checkpoint", "checkpoint-2"),
            )
            raw.commit()
        finally:
            raw.close()
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaises(StoreError):
                self.assess_recovery(connection)

    def test_changed_evidence_or_advanced_time_changes_assessment(self):
        self.save_recovery_checkpoint()
        with open_store(self.db, readonly=True) as connection:
            first = self.assess_recovery(connection)
            (self.root / "known-good-result.data").write_bytes(b'{"tampered":true}\n')
            second = self.assess_recovery(connection)
            third = self.assess_recovery(connection, clock=lambda: datetime.fromisoformat(FUTURE))
        self.assertEqual("explained-eligible-for-later-executor-review", first["status"])
        self.assertEqual("blocked", second["status"])
        self.assertNotEqual(first["assessment_id"], second["assessment_id"])
        self.assertNotEqual(first["assessment_id"], third["assessment_id"])

    def test_no_checkpoint_mutation_or_resumption_permission(self):
        self.save_recovery_checkpoint()
        with open_store(self.db, readonly=True) as connection:
            before = show_record(connection, "kdp_pin", "checkpoint", "checkpoint-2", recipes=RECIPES)
            result = self.assess_recovery(connection)
            after = show_record(connection, "kdp_pin", "checkpoint", "checkpoint-2", recipes=RECIPES)
        self.assertEqual(before["record"]["payload_digest"], after["record"]["payload_digest"])
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["fresh_review"]["storage"]["review_mutated_store"])
        self.assertIn("task resumption", result["provenance"]["not_performed"])


class ExactCheckpointRevisionTests(ServiceFixture):
    def test_python_api_omission_and_invalid_revisions_rejected(self):
        self.save_recovery_checkpoint()
        invalid = (
            ("omitted", {}),
            ("none", {"checkpoint_revision": None}),
            ("true", {"checkpoint_revision": True}),
            ("false", {"checkpoint_revision": False}),
            ("float", {"checkpoint_revision": 1.0}),
            ("string", {"checkpoint_revision": "1"}),
            ("zero", {"checkpoint_revision": 0}),
            ("negative", {"checkpoint_revision": -1}),
        )
        with open_store(self.db, readonly=True) as connection:
            for label, overrides in invalid:
                with self.subTest(label):
                    with self.assertRaisesRegex(ContractError, "checkpoint_revision"):
                        if label == "omitted":
                            assess_recovery_service(
                                connection,
                                domain_id="kdp_pin",
                                plan_id="recovery-plan",
                                plan_revision=1,
                                checkpoint_id="checkpoint-2",
                                recipes=RECIPES,
                                evidence_root=self.root,
                                clock=lambda: datetime.fromisoformat(NOW),
                            )
                        else:
                            self.assess_recovery(connection, **overrides)

    def test_explicit_revision_remains_pinned_after_newer_revision(self):
        _plan, cp, first = self.save_recovery_checkpoint()
        self.assertEqual(1, first["record"]["revision"])
        rev1_digest = first["record"]["payload_digest"]
        cp2 = deepcopy(cp)
        cp2["blockers"] = ["fixture blocker for revision 2"]
        with open_store(self.db) as connection:
            second = save_checkpoint(
                connection, cp2, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            pinned = self.assess_recovery(connection, checkpoint_revision=1)
            latest = self.assess_recovery(connection, checkpoint_revision=2)
            with self.assertRaisesRegex(StoreError, "missing checkpoint record"):
                self.assess_recovery(connection, checkpoint_revision=9)
        self.assertEqual(2, second["record"]["revision"])
        self.assertEqual(1, pinned["checkpoint_binding"]["checkpoint_revision"])
        self.assertEqual(
            rev1_digest,
            pinned["checkpoint_binding"]["storage_record"]["payload_digest"],
        )
        self.assertEqual(
            1,
            pinned["fresh_review"]["storage"]["checkpoint_record"]["revision"],
        )
        self.assertNotIn("fixture blocker for revision 2", pinned["blockers"])
        self.assertEqual(2, latest["checkpoint_binding"]["checkpoint_revision"])
        self.assertEqual(
            2,
            latest["fresh_review"]["storage"]["checkpoint_record"]["revision"],
        )
        self.assertIn("fixture blocker for revision 2", latest["blockers"])
        self.assertFalse(pinned["execution_authorized"])
        self.assertFalse(latest["publication_authorized"])

    def test_store_latest_retrieval_still_works_without_revision(self):
        _plan, cp, first = self.save_recovery_checkpoint()
        self.assertEqual(1, first["record"]["revision"])
        cp2 = deepcopy(cp)
        cp2["blockers"] = ["latest marker"]
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp2, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            latest = show_record(
                connection, "kdp_pin", "checkpoint", "checkpoint-2", recipes=RECIPES,
            )
            pinned = show_record(
                connection, "kdp_pin", "checkpoint", "checkpoint-2", revision=1, recipes=RECIPES,
            )
        self.assertEqual(2, latest["record"]["revision"])
        self.assertEqual(1, pinned["record"]["revision"])
        self.assertNotEqual(latest["record"]["payload_digest"], pinned["record"]["payload_digest"])
        self.assertIn("latest marker", latest["payload"]["record"]["blockers"])

    def test_cli_omission_and_invalid_revision_return_structured_invalid_input(self):
        self.save_recovery_checkpoint()
        code, payload, _, err = self.service_cli(
            "recovery-assessment",
            "--domain-id", "kdp_pin",
            "--plan-id", "recovery-plan",
            "--plan-revision", "1",
            "--checkpoint-id", "checkpoint-2",
            "--evidence-root", self.root,
        )
        self.assertEqual(2, code)
        self.assertEqual("invalid-input", payload["error"])
        self.assertIn("checkpoint_revision", payload["message"])
        self.assertFalse(payload["execution_authorized"])
        self.assertFalse(payload["publication_authorized"])
        self.assertTrue(err)

        for bad in ("0", "-1", "1.0", "true", "latest"):
            with self.subTest(bad):
                code, payload, _, _ = self.service_cli(
                    "recovery-assessment",
                    "--domain-id", "kdp_pin",
                    "--plan-id", "recovery-plan",
                    "--plan-revision", "1",
                    "--checkpoint-id", "checkpoint-2",
                    "--checkpoint-revision", bad,
                    "--evidence-root", self.root,
                )
                self.assertEqual(2, code)
                self.assertEqual("invalid-input", payload["error"])
                self.assertFalse(payload["execution_authorized"])

    def test_assessment_does_not_mutate_db_or_evidence(self):
        self.save_recovery_checkpoint()
        db_before = self.db.read_bytes()
        evidence_before = {
            path.name: path.read_bytes()
            for path in self.root.iterdir()
            if path.is_file() and path.suffix != ".sqlite"
        }
        with open_store(self.db, readonly=True) as connection:
            self.assess_recovery(connection, checkpoint_revision=1)
        self.assertEqual(db_before, self.db.read_bytes())
        evidence_after = {
            path.name: path.read_bytes()
            for path in self.root.iterdir()
            if path.is_file() and path.suffix != ".sqlite"
        }
        self.assertEqual(evidence_before, evidence_after)


class ReconciliationExplanationTests(ServiceFixture):
    def test_valid_local_reconciliation_is_distinguished_from_unresolved(self):
        self.save_plan(recovery="uncertain-action")
        plan = create_plan(
            self.request | {"recovery": "uncertain-action"},
            (self.kdp, self.sample),
            RECIPES,
        )
        cp = self.checkpoint(plan)
        self.last_known_good(cp)
        self.prior(cp, "recovery-review", uncertain=True)
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
            result = self.assess_recovery(connection, plan_id="plan-2")
        self.assertEqual("explained-eligible-for-later-executor-review", result["status"])
        self.assertEqual([], result["unresolved_uncertainty"])
        self.assertEqual(1, len(result["locally_reconciled_actions"]))
        reconciled = result["locally_reconciled_actions"][0]
        self.assertEqual("recovery-review", reconciled["step_id"])
        self.assertEqual("uncertain", reconciled["original_checkpoint_classification"])
        self.assertEqual(
            "usable-prerequisite-outcome-after-fresh-review",
            reconciled["local_acceptance"],
        )
        self.assertIn("not authenticated external", reconciled["limitation"])
        self.assertTrue(reconciled.get("receipt_id"))
        self.assertTrue(reconciled.get("supporting_evidence_id"))
        supplied = result["checkpoint_supplied_state"]["uncertain_actions"]
        self.assertEqual(1, len(supplied))
        self.assertEqual("recovery-review", supplied[0]["step_id"])
        recon_needs = [
            item for item in result["resolution_needs"] if item.get("kind") == "uncertain-action"
        ]
        self.assertEqual([], recon_needs)
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["publication_authorized"])

    def test_missing_invalid_or_stale_reconciliation_remains_unresolved(self):
        def missing(cp, _plan):
            cp["pending_actions"].remove("recovery-review")
            cp["uncertain_actions"] = [{"step_id": "recovery-review"}]

        self.save_recovery_checkpoint(missing)
        with open_store(self.db, readonly=True) as connection:
            without = self.assess_recovery(connection)
        self.assertEqual("blocked", without["status"])
        self.assertTrue(without["unresolved_uncertainty"])
        self.assertEqual([], without["locally_reconciled_actions"])
        self.assertTrue(
            any(item.get("kind") == "uncertain-action" for item in without["resolution_needs"])
        )

        def with_receipt(cp, _plan):
            self.prior(cp, "recovery-review", uncertain=True)

        # Fresh fixture database for the second scenario.
        self.tearDown()
        self.setUp()
        self.save_recovery_checkpoint(with_receipt)
        (self.root / "receipt-recovery-review.data").unlink()
        with open_store(self.db, readonly=True) as connection:
            invalid = self.assess_recovery(connection)
            stale = self.assess_recovery(
                connection, clock=lambda: datetime.fromisoformat(NOW) + timedelta(hours=30),
            )
        self.assertEqual([], invalid["locally_reconciled_actions"])
        self.assertTrue(invalid["unresolved_uncertainty"])
        self.assertEqual([], stale["locally_reconciled_actions"])
        self.assertTrue(stale["unresolved_uncertainty"])

    def test_chronology_contradiction_is_not_treated_as_reconciled(self):
        self.save_plan(
            recovery="uncertain-action",
            dependencies={"reader-demand": ["market-competition"]},
        )
        plan = create_plan(
            self.request | {
                "recovery": "uncertain-action",
                "dependencies": {"reader-demand": ["market-competition"]},
            },
            (self.kdp, self.sample),
            RECIPES,
        )
        cp = self.checkpoint(plan)
        self.last_known_good(cp)
        self.prior(cp, "market-competition", when=EARLIER, result_when=EARLIER)
        self.prior(
            cp, "reader-demand", uncertain=True, when=NOW, result_when="2026-09-10T09:30:00Z",
        )
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
            result = self.assess_recovery(connection, plan_id="plan-2")
        self.assertEqual("blocked", result["status"])
        self.assertEqual([], result["locally_reconciled_actions"])
        unresolved_ids = [
            (item.get("step_id") if isinstance(item, dict) else item)
            for item in result["unresolved_uncertainty"]
        ]
        self.assertIn("reader-demand", unresolved_ids)
        self.assertIn("supporting-result chronology", " ".join(result["blockers"]))
        assertions = result["fresh_review"]["review"]["provenance"]["supplied_assertions"]
        self.assertTrue(any(
            item.get("kind") == "local-reconciliation" and item.get("step_id") == "reader-demand"
            for item in assertions
        ))
        usable = result["fresh_review"]["review"]["provenance"]["prerequisite_outcome_records"]
        self.assertNotIn("reader-demand", usable)

    def test_locally_reconciled_with_unrelated_blocker_and_mixed_checkpoint(self):
        def mutate(cp, _plan):
            self.prior(cp, "recovery-review", uncertain=True)
            cp["blockers"] = ["unrelated operator hold"]

        self.save_recovery_checkpoint(mutate)
        with open_store(self.db, readonly=True) as connection:
            result = self.assess_recovery(connection)
        self.assertEqual("blocked", result["status"])
        self.assertEqual(1, len(result["locally_reconciled_actions"]))
        self.assertEqual("recovery-review", result["locally_reconciled_actions"][0]["step_id"])
        self.assertEqual([], result["unresolved_uncertainty"])
        self.assertIn("unrelated operator hold", result["blockers"])
        recon_needs = [
            item for item in result["resolution_needs"] if item.get("kind") == "uncertain-action"
        ]
        self.assertEqual([], recon_needs)

    def test_changed_evidence_revokes_prior_local_reconciliation_classification(self):
        def mutate(cp, _plan):
            self.prior(cp, "recovery-review", uncertain=True)

        self.save_recovery_checkpoint(mutate)
        with open_store(self.db, readonly=True) as connection:
            first = self.assess_recovery(connection)
            (self.root / "receipt-recovery-review.data").write_bytes(b'{"tampered":true}\n')
            second = self.assess_recovery(connection)
        self.assertEqual(1, len(first["locally_reconciled_actions"]))
        self.assertEqual([], first["unresolved_uncertainty"])
        self.assertEqual([], second["locally_reconciled_actions"])
        self.assertTrue(second["unresolved_uncertainty"])
        self.assertEqual(
            first["checkpoint_supplied_state"]["uncertain_actions"],
            second["checkpoint_supplied_state"]["uncertain_actions"],
        )
        self.assertFalse(second["execution_authorized"])


class ServiceCliAndSideEffectTests(ServiceFixture):
    def test_structured_success_blocked_invalid_and_storage_errors(self):
        self.save_doc_plan()
        doc = self.document_bytes("guide")
        request_path = self.root / "doc-request.json"
        request_path.write_text(json.dumps(self.documentation_request([doc])), encoding="utf-8")
        code, payload, _, _ = self.service_cli(
            "documentation-assessment", "--request", request_path, "--evidence-root", self.root,
        )
        self.assertEqual(0, code)
        self.assertEqual("complete-within-declared-scope", payload["status"])
        self.assertFalse(payload["execution_authorized"])

        bad = self.documentation_request([doc])
        bad["documents"][0]["owner"] = "unknown"
        bad_path = self.root / "doc-blocked.json"
        bad_path.write_text(json.dumps(bad), encoding="utf-8")
        code, payload, _, _ = self.service_cli(
            "documentation-assessment", "--request", bad_path, "--evidence-root", self.root,
        )
        self.assertEqual(3, code)
        self.assertEqual("blocked", payload["status"])

        invalid = self.root / "invalid.json"
        invalid.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
        code, payload, _, err = self.service_cli(
            "documentation-assessment", "--request", invalid, "--evidence-root", self.root,
        )
        self.assertEqual(2, code)
        self.assertEqual("invalid-input", payload["error"])
        self.assertFalse(payload["execution_authorized"])
        self.assertTrue(err)

        missing_db = self.root / "missing" / "absent.sqlite"
        out, err_buf = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err_buf):
            code = service_main([
                "--db", str(missing_db), "documentation-assessment",
                "--request", str(request_path), "--evidence-root", str(self.root),
            ])
        self.assertEqual(4, code)
        failure = json.loads(err_buf.getvalue())
        self.assertIn(failure["error"], ("missing-store", "storage-failure"))
        self.assertFalse(failure["publication_authorized"])

    def test_read_only_database_and_no_evidence_modification(self):
        self.save_doc_plan()
        doc = self.document_bytes("guide")
        request_path = self.root / "doc-request.json"
        request_path.write_text(json.dumps(self.documentation_request([doc])), encoding="utf-8")
        evidence_before = {
            path.name: path.read_bytes()
            for path in self.root.iterdir()
            if path.is_file() and path.suffix != ".sqlite"
        }
        db_before = self.db.read_bytes()
        self.service_cli(
            "documentation-assessment", "--request", request_path, "--evidence-root", self.root,
        )
        self.assertEqual(db_before, self.db.read_bytes())
        evidence_after = {
            path.name: path.read_bytes()
            for path in self.root.iterdir()
            if path.is_file() and path.suffix != ".sqlite"
        }
        self.assertEqual(evidence_before, evidence_after)

    def test_separate_process_invocation_loads_saved_state(self):
        self.save_doc_plan()
        doc = self.document_bytes("guide")
        request_path = self.root / "doc-request.json"
        request_path.write_text(json.dumps(self.documentation_request([doc])), encoding="utf-8")
        env = {**os.environ, "PYTHONPATH": str(RUNTIME.parent)}
        completed = subprocess.run(
            [
                sys.executable, "-B", "-m", "runtime.service_cli",
                "--db", str(self.db),
                "documentation-assessment",
                "--request", str(request_path),
                "--evidence-root", str(self.root),
            ],
            cwd=str(RUNTIME.parent),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertEqual("documentation-assessment", payload["kind"])
        self.assertEqual("kdp.documentation-agent", payload["service"]["agent_id"])

    def test_recovery_cli_blocked_exit_and_authority_flags(self):
        self.save_recovery_plan()
        plan = create_plan({
            "task_id": "recovery-task", "plan_id": "recovery-plan",
            "objective": "Explain a local checkpoint.", "capability": "resumption-review",
            "domain_id": "kdp_pin", "artifacts": [self.artifact], "evidence": [self.note],
        }, (self.kdp, self.sample), RECIPES)
        cp = self.checkpoint(plan)
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
        code, payload, _, _ = self.service_cli(
            "recovery-assessment",
            "--domain-id", "kdp_pin",
            "--plan-id", "recovery-plan",
            "--plan-revision", "1",
            "--checkpoint-id", "checkpoint-2",
            "--checkpoint-revision", "1",
            "--evidence-root", self.root,
        )
        self.assertEqual(3, code)
        self.assertEqual("blocked", payload["status"])
        self.assertEqual(1, payload["checkpoint_binding"]["checkpoint_revision"])
        self.assertFalse(payload["execution_authorized"])
        self.assertFalse(payload["publication_authorized"])


if __name__ == "__main__":
    unittest.main()
