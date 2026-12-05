"""Regression coverage for Cursor work-packet preparation and result intake.

Synthetic fixture results are labeled as fixtures. Tests never launch Cursor or
manufacture authenticated completion.
"""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from runtime.contracts import ContractError
from runtime.plan import create_plan
from runtime.planning_cli import RECIPES
from runtime.store import open_store, save_checkpoint, save_plan
from runtime.work_bridge import (
    WorkBlocked, prepare_work_packet, render_cursor_prompt, validate_work_result,
)
from runtime.work_cli import main as work_main
from runtime.work_contracts import parse_result_manifest, parse_work_packet
from runtime.services.documentation import assess_documentation
from runtime.services.recovery import assess_recovery as assess_recovery_service

from test_planning import NOW
from test_store import StoreFixture
from test_services import ServiceFixture

RUNTIME = Path(__file__).resolve().parents[1]


class WorkFixture(StoreFixture):
    def save_market_plan(self, **overrides):
        request = {
            "task_id": "listing-task",
            "plan_id": "plan-2",
            "objective": "Review the scoped book.",
            "capability": "market-discovery",
            "domain_id": "kdp_pin",
            "specialist_capacity": 2,
            "artifacts": [self.artifact],
            "evidence": [self.note],
        } | overrides
        with open_store(self.db) as connection:
            return save_plan(
                connection, request, (self.kdp, self.sample), RECIPES,
                clock=lambda: datetime.fromisoformat(NOW),
            ), request

    def save_market_checkpoint(self, request=None, mutate=None, *, expected_previous_revision=None):
        if request is None:
            _saved, request = self.save_market_plan()
        else:
            with open_store(self.db) as connection:
                save_plan(
                    connection, request, (self.kdp, self.sample), RECIPES,
                    clock=lambda: datetime.fromisoformat(NOW),
                )
        plan = create_plan(request, (self.kdp, self.sample), RECIPES)
        cp = self.checkpoint(plan)
        if mutate:
            mutate(cp, plan)
        with open_store(self.db) as connection:
            saved = save_checkpoint(
                connection, cp, domain_id=request["domain_id"], plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp, self.sample), expected_previous_revision=expected_previous_revision,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        return plan, cp, saved, request

    def save_sample_brief(self):
        request = {
            "task_id": "listing-task",
            "plan_id": "plan-2",
            "objective": "Review a synthetic brief.",
            "capability": "brief-review",
            "domain_id": "research_sample",
            "artifacts": [self.artifact],
            "evidence": [self.note],
        }
        with open_store(self.db) as connection:
            save_plan(
                connection, request, (self.kdp, self.sample), RECIPES,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        plan = create_plan(request, (self.kdp, self.sample), RECIPES)
        cp = self.checkpoint(plan)
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="research_sample", plan_revision=1, recipes=RECIPES,
                manifests=(self.sample,), clock=lambda: datetime.fromisoformat(NOW),
            )
        return plan, cp, request

    def prepare(self, step_id="market-competition", **overrides):
        params = {
            "domain_id": "kdp_pin",
            "plan_id": "plan-2",
            "plan_revision": 1,
            "checkpoint_id": "checkpoint-2",
            "checkpoint_revision": 1,
            "step_id": step_id,
            "recipes": RECIPES,
            "evidence_root": self.root,
            "clock": lambda: datetime.fromisoformat(NOW),
        }
        params.update(overrides)
        with open_store(self.db, readonly=True) as connection:
            return prepare_work_packet(connection, **params)

    def work_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = work_main(["--db", str(self.db), *map(str, argv)])
        stdout, stderr = out.getvalue(), err.getvalue()
        payload = {}
        for text in (stdout, stderr):
            stripped = text.strip()
            if not stripped:
                continue
            try:
                payload = json.loads(stripped)
                break
            except json.JSONDecodeError:
                start, end = stripped.find("{"), stripped.rfind("}")
                if start >= 0 and end > start:
                    try:
                        payload = json.loads(stripped[start:end + 1])
                        break
                    except json.JSONDecodeError:
                        pass
        return code, payload, stdout, stderr

    def output_dir(self):
        path = Path(self.root.parent) / f"out-{self.id()}"
        # Keep under temp parent but outside evidence root
        path = self.root.parent / "cursor-outputs" / self.id().replace(".", "-")
        path.mkdir(parents=True, exist_ok=True)
        return path

    def write_fixture_assessment(self, packet, body=b"# Fixture assessment\n\nFindings: none invented.\n"):
        out = self.output_dir()
        expected = packet["expected_outputs"][0]
        path = out / expected["path"]
        path.write_bytes(body)
        return out, {
            "id": expected["id"],
            "path": expected["path"],
            "sha256": hashlib.sha256(body).hexdigest(),
            "revision": expected["revision"],
        }

    def fixture_result(self, packet, output_ref, **overrides):
        manifest = {
            "kind": "cursor-work-result",
            "schema_version": 1,
            "packet_id": packet["packet_id"],
            "packet_content_fingerprint": packet["content_fingerprint"],
            "domain_id": packet["domain_id"],
            "task_id": packet["task_id"],
            "plan_id": packet["plan_id"],
            "plan_revision": packet["plan_revision"],
            "checkpoint_id": packet["checkpoint_id"],
            "checkpoint_revision": packet["checkpoint_revision"],
            "step_id": packet["step_id"],
            "agent_id": packet["agent_id"],
            "result_status": "produced",
            "producer": {
                "label": "supplied-assertion",
                "asserted_by": "fixture-operator",
                "asserted_at": NOW,
                "notes": "Synthetic fixture result for local validation tests; not authenticated execution",
            },
            "output_artifacts": [output_ref],
            "input_evidence_used": list(packet["input_evidence"]),
            "missing_evidence": ["Comparable sales figures were not present in supplied evidence"],
            "limitations": ["Fixture assessment; conclusions are not production-ready"],
            "unresolved_questions": ["What is the true competitive density?"],
            "execution_authorized": False,
            "publication_authorized": False,
        }
        manifest.update(overrides)
        return manifest


class PreparationBindingTests(WorkFixture):
    def test_valid_supported_kdp_step(self):
        self.save_market_checkpoint()
        result = self.prepare("market-competition")
        self.assertEqual("prepared", result["status"])
        packet = result["packet"]
        self.assertEqual("cursor-work-packet", packet["kind"])
        self.assertEqual("market-competition", packet["step_id"])
        self.assertEqual("KDP.02", packet["agent_id"])
        self.assertEqual("KDP.00", packet["coordinator_id"])
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["publication_authorized"])
        self.assertNotIn(b"Scoped evidence", json.dumps(packet).encode())

    def test_valid_synthetic_domain_step(self):
        self.save_sample_brief()
        result = self.prepare(
            "review-brief", domain_id="research_sample", plan_id="plan-2",
        )
        self.assertEqual("prepared", result["status"])
        self.assertEqual("research_sample", result["packet"]["domain_id"])
        self.assertEqual("research_sample.coordinator", result["packet"]["agent_id"])

    def test_missing_revisions_rejected(self):
        self.save_market_checkpoint()
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(ContractError, "plan_revision"):
                prepare_work_packet(
                    connection, domain_id="kdp_pin", plan_id="plan-2", plan_revision=None,
                    checkpoint_id="checkpoint-2", checkpoint_revision=1, step_id="market-competition",
                    recipes=RECIPES, evidence_root=self.root,
                )
            with self.assertRaisesRegex(ContractError, "checkpoint_revision"):
                prepare_work_packet(
                    connection, domain_id="kdp_pin", plan_id="plan-2", plan_revision=1,
                    checkpoint_id="checkpoint-2", checkpoint_revision=None, step_id="market-competition",
                    recipes=RECIPES, evidence_root=self.root,
                )

    def test_newer_checkpoint_does_not_replace_selected_revision(self):
        plan, cp, saved, request = self.save_market_checkpoint()
        # Save revision 2 with an explicit blocker
        cp2 = deepcopy(cp)
        cp2["blockers"] = ["Operator-supplied blocker in revision 2"]
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp2, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        result = self.prepare(checkpoint_revision=1)
        self.assertEqual("prepared", result["status"])
        self.assertEqual(1, result["packet"]["checkpoint_revision"])
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaises(WorkBlocked):
                prepare_work_packet(
                    connection, domain_id="kdp_pin", plan_id="plan-2", plan_revision=1,
                    checkpoint_id="checkpoint-2", checkpoint_revision=2,
                    step_id="market-competition", recipes=RECIPES, evidence_root=self.root,
                    clock=lambda: datetime.fromisoformat(NOW),
                )

    def test_unsupported_and_protected_steps_rejected(self):
        _saved, request = self.save_market_plan(
            capability="listing-change-review",
            parameters={
                "artifact_id": "listing",
                "previous_fields": {"title": "Original"},
                "proposed_fields": {"title": "Revised"},
                "prior_reviews": [],
            },
        )
        plan = create_plan(request, (self.kdp, self.sample), RECIPES)
        cp = self.checkpoint(plan)
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(ContractError, "unsupported work step|excluded|human-gate|protected"):
                prepare_work_packet(
                    connection, domain_id="kdp_pin", plan_id="plan-2", plan_revision=1,
                    checkpoint_id="checkpoint-2", checkpoint_revision=1,
                    step_id="human-release-approval", recipes=RECIPES, evidence_root=self.root,
                    clock=lambda: datetime.fromisoformat(NOW),
                )
            with self.assertRaisesRegex(ContractError, "unsupported work step|excluded|protected"):
                prepare_work_packet(
                    connection, domain_id="kdp_pin", plan_id="plan-2", plan_revision=1,
                    checkpoint_id="checkpoint-2", checkpoint_revision=1,
                    step_id="protected-release", recipes=RECIPES, evidence_root=self.root,
                    clock=lambda: datetime.fromisoformat(NOW),
                )
            with self.assertRaisesRegex(ContractError, "excluded|unsupported work step"):
                prepare_work_packet(
                    connection, domain_id="kdp_pin", plan_id="plan-2", plan_revision=1,
                    checkpoint_id="checkpoint-2", checkpoint_revision=1,
                    step_id="prepare-listing", recipes=RECIPES, evidence_root=self.root,
                    clock=lambda: datetime.fromisoformat(NOW),
                )

    def test_ineligible_step_does_not_produce_ready_packet(self):
        # capacity 1 → only first specialist is eligible
        _saved, request = self.save_market_plan(specialist_capacity=1)
        self.save_market_checkpoint(request=request)
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaises(WorkBlocked) as ctx:
                prepare_work_packet(
                    connection, domain_id="kdp_pin", plan_id="plan-2", plan_revision=1,
                    checkpoint_id="checkpoint-2", checkpoint_revision=1,
                    step_id="reader-demand", recipes=RECIPES, evidence_root=self.root,
                    clock=lambda: datetime.fromisoformat(NOW),
                )
        self.assertEqual("blocked", ctx.exception.report["status"])

    def test_domain_isolation_same_local_ids(self):
        self.save_market_checkpoint()
        self.save_sample_brief()
        kdp = self.prepare("market-competition")
        sample = self.prepare("review-brief", domain_id="research_sample")
        self.assertEqual("kdp_pin", kdp["packet"]["domain_id"])
        self.assertEqual("research_sample", sample["packet"]["domain_id"])
        self.assertEqual("plan-2", kdp["packet"]["plan_id"])
        self.assertEqual("plan-2", sample["packet"]["plan_id"])
        self.assertNotEqual(kdp["packet"]["plan_sha256"], sample["packet"]["plan_sha256"])
        self.assertNotEqual(kdp["packet"]["packet_id"], sample["packet"]["packet_id"])


class PacketIntegrityTests(WorkFixture):
    def test_content_alteration_invalidates_fingerprint(self):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        parse_work_packet(packet)
        altered = deepcopy(packet)
        altered["objective"] = "Mutated objective"
        with self.assertRaisesRegex(ContractError, "content_fingerprint|integrity"):
            parse_work_packet(altered)

    def test_rendered_prompt_includes_contract_and_stop(self):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        out = self.output_dir()
        rendered = render_cursor_prompt(packet, output_root=out)
        prompt = rendered["prompt"]
        self.assertIn(packet["input_evidence"][0]["sha256"], prompt)
        self.assertIn(packet["expected_outputs"][0]["path"], prompt)
        self.assertIn("Stop condition", prompt)
        self.assertIn("Do not invent market data", prompt)
        self.assertIn("UNTRUSTED_OBJECTIVE", prompt)
        self.assertIn(packet["objective"], prompt)
        self.assertFalse(rendered["files_created"])
        self.assertFalse(rendered["cursor_launched"])
        # Rendering creates no new files under evidence or output beyond the pre-made dir
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        render_cursor_prompt(packet, output_root=out)
        after = {p.name: p.read_bytes() for p in self.root.iterdir()}
        self.assertEqual(before, after)

    def test_no_document_bodies_in_packet(self):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        encoded = json.dumps(packet)
        self.assertNotIn("Scoped evidence from the caller", encoded)
        self.assertNotIn("Listing v2", encoded)


class ResultIntakeTests(WorkFixture):
    def test_valid_result_and_matching_bytes(self):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        out, ref = self.write_fixture_assessment(packet)
        manifest = self.fixture_result(packet, ref)
        db_before = self.db.read_bytes()
        evidence_before = {p.name: p.read_bytes() for p in self.root.iterdir() if p != self.db}
        with open_store(self.db, readonly=True) as connection:
            result = validate_work_result(
                connection, packet=packet, result_manifest=manifest, recipes=RECIPES,
                evidence_root=self.root, output_root=out,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertEqual("structurally-validated", result["status"])
        self.assertFalse(result["completion_receipt_created"])
        self.assertFalse(result["workflow_advanced"])
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(db_before, self.db.read_bytes())
        self.assertEqual(
            evidence_before,
            {p.name: p.read_bytes() for p in self.root.iterdir() if p != self.db},
        )

    def test_wrong_bindings_rejected(self):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        out, ref = self.write_fixture_assessment(packet)
        bad = self.fixture_result(packet, ref, agent_id="KDP.04")
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(ContractError, "agent_id"):
                validate_work_result(
                    connection, packet=packet, result_manifest=bad, recipes=RECIPES,
                    evidence_root=self.root, output_root=out,
                    clock=lambda: datetime.fromisoformat(NOW),
                )

    def test_digest_mismatch_and_missing_output(self):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        out, ref = self.write_fixture_assessment(packet)
        wrong = deepcopy(ref)
        wrong["sha256"] = "a" * 64
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaises(WorkBlocked):
                validate_work_result(
                    connection, packet=packet, result_manifest=self.fixture_result(packet, wrong),
                    recipes=RECIPES, evidence_root=self.root, output_root=out,
                    clock=lambda: datetime.fromisoformat(NOW),
                )
            with self.assertRaises(WorkBlocked):
                validate_work_result(
                    connection, packet=packet, result_manifest=self.fixture_result(packet, ref, output_artifacts=[]),
                    recipes=RECIPES, evidence_root=self.root, output_root=out,
                    clock=lambda: datetime.fromisoformat(NOW),
                )

    def test_input_reused_as_output_rejected(self):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        out = self.output_dir()
        expected = packet["expected_outputs"][0]
        # Copy input bytes into the expected output path
        src = self.root / packet["input_evidence"][0]["path"]
        body = src.read_bytes()
        (out / expected["path"]).write_bytes(body)
        ref = {
            "id": expected["id"],
            "path": expected["path"],
            "sha256": hashlib.sha256(body).hexdigest(),
            "revision": expected["revision"],
        }
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaises(WorkBlocked):
                validate_work_result(
                    connection, packet=packet, result_manifest=self.fixture_result(packet, ref),
                    recipes=RECIPES, evidence_root=self.root, output_root=out,
                    clock=lambda: datetime.fromisoformat(NOW),
                )

    def test_changed_input_evidence_blocks(self):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        out, ref = self.write_fixture_assessment(packet)
        (self.root / packet["input_evidence"][0]["path"]).write_bytes(b"Changed evidence\n")
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaises(WorkBlocked) as ctx:
                validate_work_result(
                    connection, packet=packet, result_manifest=self.fixture_result(packet, ref),
                    recipes=RECIPES, evidence_root=self.root, output_root=out,
                    clock=lambda: datetime.fromisoformat(NOW),
                )
        self.assertEqual("blocked", ctx.exception.report["validation_status"])

    def test_supplied_blocked_result_remains_blocked(self):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        out, ref = self.write_fixture_assessment(packet)
        manifest = self.fixture_result(
            packet, ref, result_status="blocked",
            blockers=["Insufficient local evidence for assessment"],
        )
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaises(WorkBlocked) as ctx:
                validate_work_result(
                    connection, packet=packet, result_manifest=manifest, recipes=RECIPES,
                    evidence_root=self.root, output_root=out,
                    clock=lambda: datetime.fromisoformat(NOW),
                )
        self.assertEqual("blocked", ctx.exception.report["validation_status"])

    def test_repeated_validation_checks_current_files(self):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        out, ref = self.write_fixture_assessment(packet)
        manifest = self.fixture_result(packet, ref)
        with open_store(self.db, readonly=True) as connection:
            first = validate_work_result(
                connection, packet=packet, result_manifest=manifest, recipes=RECIPES,
                evidence_root=self.root, output_root=out,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            self.assertEqual("structurally-validated", first["status"])
            (out / ref["path"]).write_bytes(b"# Tampered after first validation\n")
            with self.assertRaises(WorkBlocked):
                validate_work_result(
                    connection, packet=packet, result_manifest=manifest, recipes=RECIPES,
                    evidence_root=self.root, output_root=out,
                    clock=lambda: datetime.fromisoformat(NOW),
                )

    def test_unsafe_paths_rejected(self):
        self.save_market_checkpoint()
        packet = self.prepare()["packet"]
        out, ref = self.write_fixture_assessment(packet)
        bad = deepcopy(ref)
        bad["path"] = "../secrets/token"
        with self.assertRaises(ContractError):
            parse_result_manifest(self.fixture_result(packet, bad))


class SideEffectPreservationTests(WorkFixture):
    def test_readonly_store_unchanged_by_prepare_and_validate(self):
        self.save_market_checkpoint()
        db_before = self.db.read_bytes()
        result = self.prepare()
        self.assertEqual(db_before, self.db.read_bytes())
        out, ref = self.write_fixture_assessment(result["packet"])
        with open_store(self.db, readonly=True) as connection:
            validated = validate_work_result(
                connection, packet=result["packet"],
                result_manifest=self.fixture_result(result["packet"], ref),
                recipes=RECIPES, evidence_root=self.root, output_root=out,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertEqual(db_before, self.db.read_bytes())
        self.assertFalse(validated["checkpoint_updated"])
        self.assertFalse(validated["action_outcome_created"])

    def test_existing_documentation_and_recovery_still_work(self):
        services = ServiceFixture()
        services.setUpClass()
        services.setUp()
        try:
            services.save_doc_plan()
            doc = services.document_bytes("guide")
            request = services.documentation_request([doc])
            with open_store(services.db, readonly=True) as connection:
                assessment = assess_documentation(
                    connection, request, RECIPES, services.root,
                    clock=lambda: datetime.fromisoformat(NOW),
                )
            self.assertEqual("documentation-assessment", assessment["kind"])
            self.assertFalse(assessment["execution_authorized"])

            services.save_recovery_checkpoint()
            with open_store(services.db, readonly=True) as connection:
                recovery = assess_recovery_service(
                    connection, domain_id="kdp_pin", plan_id="recovery-plan", plan_revision=1,
                    checkpoint_id="checkpoint-2", checkpoint_revision=1, recipes=RECIPES,
                    evidence_root=services.root, clock=lambda: datetime.fromisoformat(NOW),
                )
            self.assertEqual("recovery-assessment", recovery["kind"])
            self.assertFalse(recovery["publication_authorized"])
        finally:
            services.tearDown()

    def test_cli_prepare_render_validate(self):
        self.save_market_checkpoint()
        frozen = datetime.fromisoformat(NOW)
        with patch("runtime.work_bridge.utc_now", return_value=frozen):
            code, payload, _out, _err = self.work_cli(
                "prepare-work-packet",
                "--domain-id", "kdp_pin",
                "--plan-id", "plan-2",
                "--plan-revision", "1",
                "--checkpoint-id", "checkpoint-2",
                "--checkpoint-revision", "1",
                "--step-id", "market-competition",
                "--evidence-root", self.root,
            )
        self.assertEqual(0, code)
        self.assertEqual("prepared", payload["status"])
        packet_path = self.root / "packet.json"
        packet_path.write_text(json.dumps(payload["packet"]), encoding="utf-8")
        out = self.output_dir()
        code, _payload, stdout, _err = self.work_cli(
            "render-cursor-prompt",
            "--packet", packet_path,
            "--output-root", out,
            "--format", "text",
        )
        self.assertEqual(0, code)
        self.assertIn("Stop condition", stdout)
        out_dir, ref = self.write_fixture_assessment(payload["packet"])
        result_path = self.root / "result.json"
        result_path.write_text(
            json.dumps(self.fixture_result(payload["packet"], ref)), encoding="utf-8",
        )
        with patch("runtime.work_bridge.utc_now", return_value=frozen):
            code, validated, _out, _err = self.work_cli(
                "validate-work-result",
                "--packet", packet_path,
                "--result", result_path,
                "--evidence-root", self.root,
                "--output-root", out_dir,
            )
        self.assertEqual(0, code)
        self.assertEqual("structurally-validated", validated["status"])

    def test_cli_missing_revision_exit_2(self):
        self.save_market_checkpoint()
        code, payload, _out, err = self.work_cli(
            "prepare-work-packet",
            "--domain-id", "kdp_pin",
            "--plan-id", "plan-2",
            "--checkpoint-id", "checkpoint-2",
            "--checkpoint-revision", "1",
            "--step-id", "market-competition",
            "--evidence-root", self.root,
        )
        self.assertEqual(2, code)
        self.assertEqual("invalid-input", payload["error"])
        self.assertIn("plan_revision", payload["message"])


if __name__ == "__main__":
    unittest.main()
