from contextlib import ExitStack, redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timedelta
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from runtime.contracts import ContractError
from runtime.plan import create_plan
from runtime.planning_cli import RECIPES
from runtime.records import ELIGIBLE
from runtime.state_cli import main as state_main
from runtime.store import (
    SCHEMA_VERSION, ReconstructionMismatch, SchemaUnsupported, StoreBusy, StoreConflict,
    StoreError, initialize_store, list_records, open_store, review_stored_checkpoint,
    save_checkpoint, save_handoff, save_plan, show_record,
)

from test_planning import CAPTURE, EARLIER, FUTURE, NOW, PACK_PATH, SAMPLE_PATH, Fixture

RUNTIME = Path(__file__).resolve().parents[1]


class StoreFixture(Fixture):
    def setUp(self):
        super().setUp()
        self.db = self.root / "operational.sqlite"
        initialize_store(self.db, clock=lambda: datetime.fromisoformat(NOW))

    def save_plan(self, **overrides):
        request = self.request | overrides
        with open_store(self.db) as connection:
            return save_plan(connection, request, (self.kdp, self.sample), RECIPES,
                             clock=lambda: datetime.fromisoformat(NOW))

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = state_main(["--db", str(self.db), *map(str, argv)])
        for payload in (out.getvalue(), err.getvalue()):
            text = payload.strip()
            if not text:
                continue
            try:
                return code, json.loads(text)
            except json.JSONDecodeError:
                start = text.find("{")
                end = text.rfind("}")
                if start >= 0 and end > start:
                    return code, json.loads(text[start:end + 1])
        return code, {}


class InitializationTests(StoreFixture):
    def test_explicit_init_and_compatible_reopen(self):
        other = Path(self.enterContext(TemporaryDirectory())) / "store.sqlite"
        first = initialize_store(other, clock=lambda: datetime.fromisoformat(NOW))
        self.assertEqual("created", first["status"])
        self.assertEqual(SCHEMA_VERSION, first["schema_version"])
        second = initialize_store(other, clock=lambda: datetime.fromisoformat(FUTURE))
        self.assertEqual("already-initialized", second["status"])
        self.assertEqual(NOW, second["created_at"])
        self.assertFalse(second["execution_authorized"])

    def test_refuse_unrelated_and_unsupported_schema(self):
        foreign = self.root / "notes.txt"
        foreign.write_text("not a store", encoding="utf-8")
        with self.assertRaisesRegex(StoreError, "unrelated"):
            initialize_store(foreign)
        raw = sqlite3.connect(str(self.db))
        try:
            raw.execute("UPDATE meta SET value = ? WHERE key = ?", ("99", "schema_version"))
            raw.commit()
        finally:
            raw.close()
        with self.assertRaises(SchemaUnsupported):
            with open_store(self.db, readonly=True):
                pass

    def test_missing_store_read_does_not_create_database(self):
        missing = self.root / "absent" / "missing.sqlite"
        missing.parent.mkdir()
        before = list(missing.parent.iterdir())
        with self.assertRaisesRegex(StoreError, "does not exist"):
            with open_store(missing, readonly=True):
                pass
        self.assertEqual(before, list(missing.parent.iterdir()))
        self.assertFalse(missing.exists())

    def test_read_only_commands_do_not_modify_store_or_evidence(self):
        saved = self.save_plan()
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        cp = self.checkpoint(plan)
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
        db_before = self.db.read_bytes()
        evidence_before = {path.name: path.read_bytes() for path in self.root.iterdir() if path != self.db}
        code, listed = self.cli("list", "--domain-id", "kdp_pin")
        self.assertEqual(0, code)
        self.assertEqual("listed", listed["status"])
        code, shown = self.cli("show", "--domain-id", "kdp_pin", "--record-type", "plan",
                               "--record-id", saved["record"]["record_id"])
        self.assertEqual(0, code)
        code, reviewed = self.cli(
            "review-checkpoint", "--domain-id", "kdp_pin", "--checkpoint-id", "checkpoint-2",
            "--plan-revision", "1", "--evidence-root", self.root,
        )
        self.assertIn(code, (0, 3))
        self.assertEqual(db_before, self.db.read_bytes())
        self.assertEqual(evidence_before, {path.name: path.read_bytes() for path in self.root.iterdir() if path != self.db})
        self.assertFalse(reviewed["execution_authorized"])
        self.assertFalse(reviewed["publication_authorized"])


class PersistenceIsolationTests(StoreFixture):
    def test_save_and_retrieve_kdp_plan_with_reconstruction(self):
        saved = self.save_plan()
        self.assertEqual("created", saved["status"])
        self.assertIn("not executed work", saved["payload"]["statement"])
        with open_store(self.db, readonly=True) as connection:
            shown = show_record(connection, "kdp_pin", "plan", "plan-2", recipes=RECIPES)
        self.assertEqual(saved["payload"]["request"], shown["payload"]["request"])
        self.assertEqual(saved["payload"]["manifest"], shown["payload"]["manifest"])
        self.assertEqual("compatible", shown["reconstruction"]["status"])
        self.assertEqual(saved["record"]["plan_sha256"], shown["reconstruction"]["scope"]["plan_sha256"])

    def test_second_domain_and_same_local_ids_are_isolated(self):
        self.save_plan()
        sample_request = {
            "task_id": "listing-task", "plan_id": "plan-2", "objective": "Review a synthetic brief.",
            "capability": "brief-review", "domain_id": "research_sample",
            "artifacts": [self.artifact], "evidence": [self.note],
        }
        with open_store(self.db) as connection:
            sample = save_plan(connection, sample_request, (self.kdp, self.sample), RECIPES,
                               clock=lambda: datetime.fromisoformat(NOW))
        self.assertEqual("research_sample", sample["record"]["domain_id"])
        with open_store(self.db, readonly=True) as connection:
            kdp = show_record(connection, "kdp_pin", "plan", "plan-2", recipes=RECIPES)
            research = show_record(connection, "research_sample", "plan", "plan-2", recipes=RECIPES)
            kdp_list = list_records(connection, "kdp_pin")
            research_list = list_records(connection, "research_sample")
        self.assertEqual("kdp_pin", kdp["record"]["domain_id"])
        self.assertEqual("research_sample", research["record"]["domain_id"])
        self.assertNotEqual(kdp["record"]["plan_sha256"], research["record"]["plan_sha256"])
        self.assertEqual({"kdp_pin"}, {item["domain_id"] for item in kdp_list["records"]})
        self.assertEqual({"research_sample"}, {item["domain_id"] for item in research_list["records"]})

    def test_cross_domain_and_wrong_parent_bindings_are_rejected(self):
        self.save_plan()
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        handoff = self.handoff(plan)
        with open_store(self.db) as connection:
            with self.assertRaisesRegex(ContractError, "storage domain"):
                save_handoff(
                    connection, handoff, domain_id="research_sample", plan_revision=1, recipes=RECIPES,
                    manifests=(self.kdp, self.sample),
                )
            foreign = deepcopy(handoff)
            foreign["scope"]["domain_id"] = "research_sample"
            with self.assertRaisesRegex(ContractError, "storage domain"):
                save_handoff(
                    connection, foreign, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                    manifests=(self.kdp, self.sample),
                )
            wrong = deepcopy(handoff)
            wrong["scope"]["plan_sha256"] = "a" * 64
            with self.assertRaisesRegex(ContractError, "parent plan"):
                save_handoff(
                    connection, wrong, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                    manifests=(self.kdp,),
                )

    def test_reconstruction_mismatch_and_corrupt_digest_are_detected(self):
        saved = self.save_plan()
        with open_store(self.db) as connection:
            row = connection.execute(
                "SELECT payload_json FROM records WHERE record_type = 'plan'"
            ).fetchone()
            payload = json.loads(row["payload_json"])
            payload["request"]["objective"] = "Mutated objective after storage"
            from runtime.store import _canonical_digest
            digest, encoded = _canonical_digest(payload)
            connection.execute(
                "UPDATE records SET payload_json = ?, payload_digest = ? WHERE record_type = 'plan'",
                (encoded, digest),
            )
            connection.commit()
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaises(ReconstructionMismatch):
                show_record(connection, "kdp_pin", "plan", saved["record"]["record_id"], recipes=RECIPES)
        with open_store(self.db) as connection:
            connection.execute(
                "UPDATE records SET payload_digest = ? WHERE record_type = 'plan'",
                ("0" * 64,),
            )
            connection.commit()
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(StoreError, "digest mismatch"):
                show_record(connection, "kdp_pin", "plan", saved["record"]["record_id"], recipes=RECIPES)


class RevisionFailureTests(StoreFixture):
    def test_identical_retry_conflict_revision_advancement_and_stale(self):
        first = self.save_plan()
        second = self.save_plan()
        self.assertEqual("already-present", second["status"])
        self.assertEqual(first["record"]["revision"], second["record"]["revision"])
        self.assertEqual(first["record"]["payload_digest"], second["record"]["payload_digest"])
        with open_store(self.db) as connection:
            count = connection.execute("SELECT COUNT(*) AS n FROM records WHERE record_type = 'plan'").fetchone()["n"]
        self.assertEqual(1, count)
        altered = self.request | {"objective": "A different but still valid market objective"}
        with open_store(self.db) as connection:
            with self.assertRaises(StoreConflict):
                save_plan(connection, altered, (self.kdp, self.sample), RECIPES)
            advanced = save_plan(
                connection, altered, (self.kdp, self.sample), RECIPES, expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            self.assertEqual("new-revision", advanced["status"])
            self.assertEqual(2, advanced["record"]["revision"])
            with self.assertRaisesRegex(StoreConflict, "conflicting payload"):
                save_plan(
                    connection, altered | {"objective": "Third objective"}, (self.kdp, self.sample), RECIPES,
                    expected_previous_revision=1,
                )
            with self.assertRaisesRegex(StoreConflict, "stale"):
                save_plan(
                    connection, altered | {"objective": "Third objective"}, (self.kdp, self.sample), RECIPES,
                    expected_previous_revision=9,
                )
            older = show_record(connection, "kdp_pin", "plan", "plan-2", revision=1, recipes=RECIPES)
            newer = show_record(connection, "kdp_pin", "plan", "plan-2", revision=2, recipes=RECIPES)
        self.assertEqual(first["payload"]["request"]["objective"], older["payload"]["request"]["objective"])
        self.assertEqual("A different but still valid market objective", newer["payload"]["request"]["objective"])

    def test_transaction_failure_leaves_no_partial_records(self):
        with open_store(self.db) as connection:
            real_insert = save_plan.__globals__["_insert_record"]

            def flaky(*args, **kwargs):
                real_insert(*args, **kwargs)
                raise sqlite3.IntegrityError("simulated failure")

            with patch("runtime.store._insert_record", side_effect=flaky):
                with self.assertRaises((StoreConflict, StoreError, sqlite3.IntegrityError)):
                    save_plan(connection, self.request, (self.kdp, self.sample), RECIPES)
            count = connection.execute("SELECT COUNT(*) AS n FROM records").fetchone()["n"]
            latest = connection.execute("SELECT COUNT(*) AS n FROM latest").fetchone()["n"]
        self.assertEqual(0, count)
        self.assertEqual(0, latest)

    def test_lost_response_identical_retry_recovers(self):
        with open_store(self.db) as connection:
            committed = save_plan(connection, self.request, (self.kdp, self.sample), RECIPES,
                                  clock=lambda: datetime.fromisoformat(NOW))
        # Simulate client losing the response after commit, then retrying identically.
        with open_store(self.db) as connection:
            retry = save_plan(connection, self.request, (self.kdp, self.sample), RECIPES,
                              clock=lambda: datetime.fromisoformat(NOW))
        self.assertEqual("already-present", retry["status"])
        self.assertEqual(committed["record"]["payload_digest"], retry["record"]["payload_digest"])
        self.assertEqual(committed["record"]["revision"], retry["record"]["revision"])

    def test_locked_busy_storage_has_bounded_handling(self):
        blocker = sqlite3.connect(str(self.db), timeout=0)
        try:
            blocker.execute("BEGIN EXCLUSIVE")
            with self.assertRaises(StoreBusy):
                with open_store(self.db) as connection:
                    save_plan(connection, self.request, (self.kdp, self.sample), RECIPES)
        finally:
            blocker.rollback()
            blocker.close()


class HandoffCheckpointTests(StoreFixture):
    def test_saving_handoff_does_not_manufacture_acknowledgment(self):
        self.save_plan()
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        handoff = self.handoff(plan)
        with open_store(self.db) as connection:
            saved = save_handoff(
                connection, handoff, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), evidence_root=self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertEqual("proposed", saved["acknowledgment_status"])
        self.assertIsNone(saved["payload"]["record"]["acknowledgment"])
        self.assertFalse(saved["execution_authorized"])

    def test_blocked_checkpoint_can_be_stored_without_approval(self):
        self.save_plan()
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        cp = self.checkpoint(plan)
        cp["blockers"] = ["Evidence incomplete for recovery"]
        cp["uncertain_actions"] = [{"step_id": cp["pending_actions"].pop(0)}]
        with open_store(self.db) as connection:
            saved = save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
            review = review_stored_checkpoint(
                connection, domain_id="kdp_pin", checkpoint_id="checkpoint-2", plan_revision=1,
                recipes=RECIPES, evidence_root=self.root, clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertEqual("created", saved["status"])
        self.assertEqual("blocked", review["status"])
        self.assertIn("uncertain", " ".join(review["review"]["blockers"]).lower()
                      + " ".join(cp["blockers"]).lower())
        self.assertFalse(review["execution_authorized"])
        self.assertFalse(review["publication_authorized"])

    def test_fresh_review_uses_current_evidence_and_blocks_after_change(self):
        self.save_plan(recovery="checkpoint")
        plan = create_plan(self.request | {"recovery": "checkpoint"}, (self.kdp, self.sample), RECIPES)
        cp = self.checkpoint(plan)
        self.last_known_good(cp)
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
            eligible = review_stored_checkpoint(
                connection, domain_id="kdp_pin", checkpoint_id="checkpoint-2", plan_revision=1,
                recipes=RECIPES, evidence_root=self.root, clock=lambda: datetime.fromisoformat(NOW),
            )
            self.assertEqual(ELIGIBLE, eligible["status"])
            artifact = self.root / self.artifact["path"]
            artifact.write_bytes(b"tampered listing")
            blocked = review_stored_checkpoint(
                connection, domain_id="kdp_pin", checkpoint_id="checkpoint-2", plan_revision=1,
                recipes=RECIPES, evidence_root=self.root, clock=lambda: datetime.fromisoformat(NOW),
            )
            stale = review_stored_checkpoint(
                connection, domain_id="kdp_pin", checkpoint_id="checkpoint-2", plan_revision=1,
                recipes=RECIPES, evidence_root=self.root,
                clock=lambda: datetime.fromisoformat(NOW) + timedelta(hours=48),
            )
            shown = show_record(connection, "kdp_pin", "checkpoint", "checkpoint-2")
        self.assertEqual("blocked", blocked["status"])
        self.assertIn("SHA-256 mismatch", " ".join(blocked["review"]["blockers"]))
        self.assertEqual("blocked", stale["status"])
        self.assertIn("stale", " ".join(stale["review"]["blockers"]))
        self.assertEqual(CAPTURE, shown["payload"]["record"]["captured_at"])
        self.assertFalse(blocked["execution_authorized"])

    def test_wrong_bindings_chronology_uncertain_and_no_authority(self):
        self.save_plan(capability="listing-change-review", parameters=self.listing_request())
        plan = self.listing_plan()
        cp = self.checkpoint(plan)
        self.prior(cp, "prepare-listing", when=EARLIER, result_when=EARLIER)
        self.prior(cp, "independent-review", when="2026-09-10T10:30:00Z", result_when="2026-09-10T09:00:00Z")
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
            review = review_stored_checkpoint(
                connection, domain_id="kdp_pin", checkpoint_id="checkpoint-2", plan_revision=1,
                recipes=RECIPES, evidence_root=self.root, clock=lambda: datetime.fromisoformat(NOW),
            )
            with self.assertRaises(ContractError):
                review_stored_checkpoint(
                    connection, domain_id="kdp_pin", checkpoint_id="checkpoint-2", plan_revision=9,
                    recipes=RECIPES, evidence_root=self.root, clock=lambda: datetime.fromisoformat(NOW),
                )
        self.assertEqual("blocked", review["status"])
        self.assertIn("supporting-result chronology", " ".join(review["review"]["blockers"]))
        self.assertEqual((), review["review"]["eligible_candidates"])
        self.assertFalse(review["execution_authorized"])
        self.assertFalse(review["publication_authorized"])
        self.assertFalse(review["review"]["execution_authorized"])
        self.assertFalse(review["review"]["publication_authorized"])

        self.save_plan(plan_id="plan-market", task_id="market-task")
        other_plan = create_plan(
            self.request | {"plan_id": "plan-market", "task_id": "market-task"},
            (self.kdp, self.sample), RECIPES,
        )
        mismatched = self.checkpoint(other_plan)
        mismatched["checkpoint_id"] = "checkpoint-other"
        mismatched["scope"]["plan_sha256"] = "b" * 64
        with open_store(self.db) as connection:
            with self.assertRaisesRegex(ContractError, "parent plan"):
                save_checkpoint(
                    connection, mismatched, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                    manifests=(self.kdp,),
                )
            uncertain = self.checkpoint(other_plan)
            uncertain["checkpoint_id"] = "checkpoint-uncertain"
            uncertain["uncertain_actions"] = [{"step_id": uncertain["pending_actions"].pop(0)}]
            save_checkpoint(
                connection, uncertain, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
            uncertain_review = review_stored_checkpoint(
                connection, domain_id="kdp_pin", checkpoint_id="checkpoint-uncertain", plan_revision=1,
                recipes=RECIPES, evidence_root=self.root, clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertEqual("blocked", uncertain_review["status"])
        self.assertEqual((), uncertain_review["review"]["eligible_candidates"])
        self.assertFalse(uncertain_review["publication_authorized"])


class RestartBoundaryTests(StoreFixture):
    def test_separate_process_reopens_store_for_retrieval_and_review(self):
        self.save_plan(recovery="checkpoint")
        plan = create_plan(self.request | {"recovery": "checkpoint"}, (self.kdp, self.sample), RECIPES)
        cp = self.checkpoint(plan)
        self.last_known_good(cp)
        (self.root / "checkpoint.json").write_text(json.dumps(cp), encoding="utf-8")
        with open_store(self.db) as connection:
            save_checkpoint(
                connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
        script = f"""
import json, sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0, {str(RUNTIME.parent)!r})
from runtime.planning_cli import RECIPES
from runtime.records import ELIGIBLE
from runtime.store import open_store, review_stored_checkpoint, show_record
db = Path({str(self.db)!r})
root = Path({str(self.root)!r})
with open_store(db, readonly=True) as connection:
    shown = show_record(connection, "kdp_pin", "plan", "plan-2", recipes=RECIPES)
    review = review_stored_checkpoint(
        connection, domain_id="kdp_pin", checkpoint_id="checkpoint-2", plan_revision=1,
        recipes=RECIPES, evidence_root=root, clock=lambda: datetime.fromisoformat({NOW!r}),
    )
print(json.dumps({{
    "plan_status": shown["reconstruction"]["status"],
    "review_status": review["status"],
    "execution_authorized": review["execution_authorized"],
    "publication_authorized": review["publication_authorized"],
    "eligible": review["status"] == ELIGIBLE,
}}))
"""
        completed = subprocess.run(
            [sys.executable, "-B", "-c", script],
            check=True, capture_output=True, text=True, cwd=str(RUNTIME.parent),
        )
        payload = json.loads(completed.stdout)
        self.assertEqual("compatible", payload["plan_status"])
        self.assertTrue(payload["eligible"])
        self.assertFalse(payload["execution_authorized"])
        self.assertFalse(payload["publication_authorized"])

    def test_storage_commands_do_not_call_networks_models_or_schedulers(self):
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        handoff = self.handoff(plan)
        cp = self.checkpoint(plan)
        with ExitStack() as stack:
            for call in ("socket.socket", "subprocess.Popen", "threading.Thread.start", "threading.Timer",
                         "os.system", "runtime.register.register_pack"):
                stack.enter_context(patch(call, side_effect=AssertionError(f"disallowed call: {call}")))
            self.save_plan()
            with open_store(self.db) as connection:
                save_handoff(
                    connection, handoff, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                    manifests=(self.kdp,), evidence_root=self.root,
                )
                save_checkpoint(
                    connection, cp, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                    manifests=(self.kdp,),
                )
                list_records(connection, "kdp_pin")
                review_stored_checkpoint(
                    connection, domain_id="kdp_pin", checkpoint_id="checkpoint-2", plan_revision=1,
                    recipes=RECIPES, evidence_root=self.root, clock=lambda: datetime.fromisoformat(NOW),
                )

    def test_cli_distinguishes_persistence_blocked_review_and_invalid_input(self):
        code, created = self.cli("init")
        self.assertEqual((0, "already-initialized"), (code, created["status"]))
        request = self.root / "request.json"
        request.write_text(json.dumps(self.request), encoding="utf-8")
        code, saved = self.cli("save-plan", "--pack", PACK_PATH, "--request", request)
        self.assertEqual((0, "created"), (code, saved["status"]))
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        cp = self.checkpoint(plan)
        cp["uncertain_actions"] = [{"step_id": cp["pending_actions"].pop(0)}]
        record = self.root / "checkpoint.json"
        record.write_text(json.dumps(cp), encoding="utf-8")
        code, stored = self.cli(
            "save-checkpoint", "--domain-id", "kdp_pin", "--plan-revision", "1",
            "--pack", PACK_PATH, "--record", record,
        )
        self.assertEqual((0, "created"), (code, stored["status"]))
        code, reviewed = self.cli(
            "review-checkpoint", "--domain-id", "kdp_pin", "--checkpoint-id", "checkpoint-2",
            "--plan-revision", "1", "--evidence-root", self.root,
        )
        self.assertEqual(3, code)
        self.assertEqual("blocked", reviewed["status"])
        self.assertFalse(reviewed["publication_authorized"])
        code, invalid = self.cli("save-plan", "--pack", PACK_PATH, "--request", request)
        # identical retry is success, not invalid
        self.assertEqual((0, "already-present"), (code, invalid["status"]))
        bad_request = self.root / "bad.json"
        bad_request.write_text(json.dumps(self.request | {"specialist_capacity": 9}), encoding="utf-8")
        code, err = self.cli("save-plan", "--pack", PACK_PATH, "--request", bad_request)
        self.assertEqual((2, "invalid-input"), (code, err["error"]))
        code, missing = self.cli(
            "show", "--domain-id", "kdp_pin", "--record-type", "plan", "--record-id", "missing-plan",
        )
        self.assertEqual((4, "missing-record"), (code, missing["error"]))


class RevisionIdempotencyRepairTests(StoreFixture):
    def _advance_plan(self):
        first = self.save_plan()
        altered = self.request | {"objective": "A different but still valid market objective"}
        with open_store(self.db) as connection:
            second = save_plan(
                connection, altered, (self.kdp, self.sample), RECIPES, expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(NOW),
            )
        return first, second, altered

    def test_lost_response_retry_after_revision_advancement(self):
        _first, second, altered = self._advance_plan()
        with open_store(self.db) as connection:
            retry = save_plan(
                connection, altered, (self.kdp, self.sample), RECIPES, expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(FUTURE),
            )
            count = connection.execute(
                "SELECT COUNT(*) AS n FROM records WHERE record_type = 'plan'"
            ).fetchone()["n"]
            latest = connection.execute(
                "SELECT revision FROM latest WHERE record_type = 'plan' AND record_id = 'plan-2'"
            ).fetchone()["revision"]
        self.assertEqual("already-present", retry["status"])
        self.assertEqual(2, retry["record"]["revision"])
        self.assertEqual(second["record"]["payload_digest"], retry["record"]["payload_digest"])
        self.assertEqual(second["record"]["stored_at"], retry["record"]["stored_at"])
        self.assertEqual(2, count)
        self.assertEqual(2, latest)

    def test_initial_save_identical_retry_with_expected_zero(self):
        with open_store(self.db) as connection:
            first = save_plan(
                connection, self.request, (self.kdp, self.sample), RECIPES,
                expected_previous_revision=0, clock=lambda: datetime.fromisoformat(NOW),
            )
            retry = save_plan(
                connection, self.request, (self.kdp, self.sample), RECIPES,
                expected_previous_revision=0, clock=lambda: datetime.fromisoformat(FUTURE),
            )
            count = connection.execute("SELECT COUNT(*) AS n FROM records").fetchone()["n"]
        self.assertEqual("created", first["status"])
        self.assertEqual("already-present", retry["status"])
        self.assertEqual(1, retry["record"]["revision"])
        self.assertEqual(1, count)

    def test_historical_retry_does_not_move_latest(self):
        first, second, altered = self._advance_plan()
        third_request = altered | {"objective": "Third distinct valid market objective"}
        with open_store(self.db) as connection:
            third = save_plan(
                connection, third_request, (self.kdp, self.sample), RECIPES,
                expected_previous_revision=2, clock=lambda: datetime.fromisoformat(NOW),
            )
            historical = save_plan(
                connection, altered, (self.kdp, self.sample), RECIPES, expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(FUTURE),
            )
            latest = connection.execute(
                "SELECT revision FROM latest WHERE record_type = 'plan' AND record_id = 'plan-2'"
            ).fetchone()["revision"]
            count = connection.execute(
                "SELECT COUNT(*) AS n FROM records WHERE record_type = 'plan'"
            ).fetchone()["n"]
        self.assertEqual("new-revision", third["status"])
        self.assertEqual("already-present", historical["status"])
        self.assertEqual(2, historical["record"]["revision"])
        self.assertEqual(second["record"]["stored_at"], historical["record"]["stored_at"])
        self.assertEqual(3, latest)
        self.assertEqual(3, count)
        self.assertEqual(1, first["record"]["revision"])

    def test_invalid_expected_revision_arguments_rejected(self):
        with open_store(self.db) as connection:
            with self.assertRaisesRegex(ContractError, "expected_previous_revision"):
                save_plan(
                    connection, self.request, (self.kdp, self.sample), RECIPES,
                    expected_previous_revision=True,
                )
            with self.assertRaisesRegex(ContractError, "expected_previous_revision"):
                save_plan(
                    connection, self.request, (self.kdp, self.sample), RECIPES,
                    expected_previous_revision=-1,
                )
            with self.assertRaisesRegex(ContractError, "expected_previous_revision"):
                save_plan(
                    connection, self.request, (self.kdp, self.sample), RECIPES,
                    expected_previous_revision=1.5,
                )
            with self.assertRaisesRegex(ContractError, "revision must be a positive integer"):
                show_record(connection, "kdp_pin", "plan", "plan-2", revision=False, recipes=RECIPES)

    def test_retry_semantics_cover_handoff_and_checkpoint(self):
        self.save_plan()
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        handoff = self.handoff(plan)
        checkpoint = self.checkpoint(plan)
        with open_store(self.db) as connection:
            h1 = save_handoff(
                connection, handoff, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), evidence_root=self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            changed_handoff = deepcopy(handoff)
            changed_handoff["transfer_scope"] = "Updated transfer scope"
            h2 = save_handoff(
                connection, changed_handoff, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), evidence_root=self.root, expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            h_retry = save_handoff(
                connection, changed_handoff, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), evidence_root=self.root, expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(FUTURE),
            )
            c1 = save_checkpoint(
                connection, checkpoint, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
            changed_checkpoint = deepcopy(checkpoint)
            changed_checkpoint["blockers"] = ["Updated blocker"]
            c2 = save_checkpoint(
                connection, changed_checkpoint, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            c_retry = save_checkpoint(
                connection, changed_checkpoint, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(FUTURE),
            )
            with self.assertRaises(StoreConflict):
                save_handoff(
                    connection, handoff, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                    manifests=(self.kdp,), evidence_root=self.root, expected_previous_revision=1,
                )
            handoff_latest = connection.execute(
                "SELECT revision FROM latest WHERE record_type = 'handoff'"
            ).fetchone()["revision"]
            checkpoint_latest = connection.execute(
                "SELECT revision FROM latest WHERE record_type = 'checkpoint'"
            ).fetchone()["revision"]
        self.assertEqual(("created", "new-revision", "already-present"),
                         (h1["status"], h2["status"], h_retry["status"]))
        self.assertEqual(("created", "new-revision", "already-present"),
                         (c1["status"], c2["status"], c_retry["status"]))
        self.assertEqual(h2["record"]["stored_at"], h_retry["record"]["stored_at"])
        self.assertEqual(c2["record"]["stored_at"], c_retry["record"]["stored_at"])
        self.assertEqual(2, handoff_latest)
        self.assertEqual(2, checkpoint_latest)


class HandoffStructureRepairTests(StoreFixture):
    def _write_handoff(self, handoff):
        path = self.root / "handoff.json"
        path.write_text(json.dumps(handoff), encoding="utf-8")
        return path

    def test_valid_handoff_without_evidence_root_records_provenance(self):
        self.save_plan()
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        record = self._write_handoff(self.handoff(plan))
        code, saved = self.cli(
            "save-handoff", "--domain-id", "kdp_pin", "--plan-revision", "1",
            "--pack", PACK_PATH, "--record", record,
        )
        self.assertEqual(0, code)
        self.assertEqual("created", saved["status"])
        self.assertEqual("proposed", saved["acknowledgment_status"])
        self.assertIn("not verified", saved["payload"]["provenance"]["evidence_files"])
        self.assertNotIn("checked file digests", saved["payload"]["provenance"]["checked"].lower())
        self.assertIsNone(saved["payload"]["record"]["acknowledgment"])

    def test_invalid_handoffs_rejected_without_evidence_root(self):
        self.save_plan()
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        cases = []
        foreign = self.handoff(plan)
        foreign["sender"] = foreign["recipient"] = "foreign-agent"
        foreign["artifacts"][0] = dict(foreign["artifacts"][0], sha256="c" * 64)
        cases.append(("foreign", foreign, "sender and recipient"))
        unknown_sender = self.handoff(plan)
        unknown_sender["sender"] = "unknown-sender"
        cases.append(("unknown-sender", unknown_sender, "sender and recipient"))
        unknown_recipient = self.handoff(plan)
        unknown_recipient["recipient"] = "unknown-recipient"
        cases.append(("unknown-recipient", unknown_recipient, "sender and recipient"))
        same = self.handoff(plan)
        same["sender"] = same["recipient"] = "KDP.00"
        cases.append(("same", same, "distinct"))
        bad_digest = self.handoff(plan)
        bad_digest["artifacts"][0] = dict(bad_digest["artifacts"][0], sha256="d" * 64)
        cases.append(("digest", bad_digest, "artifact references"))
        bad_revision = self.handoff(plan)
        bad_revision["artifacts"][0] = dict(bad_revision["artifacts"][0], revision="v9")
        cases.append(("revision", bad_revision, "artifact references"))
        missing_evidence = self.handoff(plan)
        missing_evidence["evidence"] = []
        cases.append(("evidence", missing_evidence, "evidence"))
        wrong_task = self.handoff(plan)
        wrong_task["scope"] = dict(wrong_task["scope"], task_id="other-task")
        cases.append(("task", wrong_task, "scope.task_id|parent plan"))
        for label, payload, pattern in cases:
            with self.subTest(label):
                record = self._write_handoff(payload)
                before = self.db.read_bytes()
                code, err = self.cli(
                    "save-handoff", "--domain-id", "kdp_pin", "--plan-revision", "1",
                    "--pack", PACK_PATH, "--record", record,
                )
                self.assertEqual(2, code, label)
                self.assertEqual("invalid-input", err["error"], label)
                self.assertRegex(err["message"], pattern)
                self.assertEqual(before, self.db.read_bytes(), label)
                with open_store(self.db, readonly=True) as connection:
                    count = connection.execute(
                        "SELECT COUNT(*) AS n FROM records WHERE record_type = 'handoff'"
                    ).fetchone()["n"]
                    latest = connection.execute(
                        "SELECT COUNT(*) AS n FROM latest WHERE record_type = 'handoff'"
                    ).fetchone()["n"]
                self.assertEqual(0, count, label)
                self.assertEqual(0, latest, label)

    def test_python_api_omitted_manifest_still_validates_and_evidence_root_checks_files(self):
        self.save_plan()
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        handoff = self.handoff(plan)
        with open_store(self.db) as connection:
            saved = save_handoff(
                connection, handoff, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            self.assertEqual("created", saved["status"])
            self.assertIn("not verified", saved["payload"]["provenance"]["evidence_files"])
            bad = deepcopy(handoff)
            bad["sender"] = "foreign-agent"
            with self.assertRaisesRegex(ContractError, "sender and recipient"):
                save_handoff(
                    connection, bad, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                )
            missing = self.root / "listing.data"
            missing.unlink()
            with self.assertRaisesRegex(ContractError, "No such file|SHA-256|missing|not a regular"):
                save_handoff(
                    connection, handoff, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                    manifests=(self.kdp,), evidence_root=self.root,
                )


class RetrievalConsistencyRepairTests(StoreFixture):
    def _mutate_plan_metadata(self, **fields):
        raw = sqlite3.connect(str(self.db))
        try:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            raw.execute(
                f"UPDATE records SET {assignments} WHERE record_type = 'plan' AND revision = 1",
                tuple(fields.values()),
            )
            raw.commit()
        finally:
            raw.close()

    def test_metadata_only_task_mismatch_is_rejected(self):
        saved = self.save_plan()
        self._mutate_plan_metadata(task_id="unrelated-task")
        before = self.db.read_bytes()
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(StoreError, "task_id"):
                show_record(connection, "kdp_pin", "plan", saved["record"]["record_id"], recipes=RECIPES)
            listed = list_records(connection, "kdp_pin")
        self.assertEqual(before, self.db.read_bytes())
        self.assertIn("metadata inventory only", listed["provenance"]["validation"])
        self.assertEqual("unrelated-task", listed["records"][0]["task_id"])

    def test_domain_record_identity_and_fingerprint_mismatches(self):
        self.save_plan()
        with open_store(self.db, readonly=True) as connection:
            shown = show_record(connection, "kdp_pin", "plan", "plan-2", recipes=RECIPES)
        self.assertEqual("retrieved", shown["status"])
        self.assertEqual("compatible", shown["reconstruction"]["status"])
        self._mutate_plan_metadata(configuration_sha256="a" * 64)
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(StoreError, "configuration_sha256"):
                show_record(connection, "kdp_pin", "plan", "plan-2", recipes=RECIPES)
        self._mutate_plan_metadata(
            configuration_sha256=shown["record"]["configuration_sha256"],
            plan_sha256="b" * 64,
        )
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(StoreError, "plan_sha256"):
                show_record(connection, "kdp_pin", "plan", "plan-2", recipes=RECIPES)
        self._mutate_plan_metadata(
            plan_sha256=shown["record"]["plan_sha256"],
            record_id="other-plan",
        )
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(StoreError, "missing plan record"):
                show_record(connection, "kdp_pin", "plan", "plan-2", recipes=RECIPES)

    def test_parent_binding_and_malformed_child_payloads(self):
        self.save_plan()
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        handoff = self.handoff(plan)
        checkpoint = self.checkpoint(plan)
        with open_store(self.db) as connection:
            save_handoff(
                connection, handoff, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), evidence_root=self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            save_checkpoint(
                connection, checkpoint, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            )
            valid_handoff = show_record(connection, "kdp_pin", "handoff", "handoff-2")
            valid_checkpoint = show_record(connection, "kdp_pin", "checkpoint", "checkpoint-2")
        self.assertEqual("retrieved", valid_handoff["status"])
        self.assertEqual("retrieved", valid_checkpoint["status"])
        raw = sqlite3.connect(str(self.db))
        try:
            payload = json.loads(raw.execute(
                "SELECT payload_json FROM records WHERE record_type = 'handoff'"
            ).fetchone()[0])
            payload["parent_plan"]["plan_revision"] = 9
            from runtime.store import _canonical_digest
            digest, encoded = _canonical_digest(payload)
            raw.execute(
                "UPDATE records SET payload_json = ?, payload_digest = ? WHERE record_type = 'handoff'",
                (encoded, digest),
            )
            broken = json.loads(raw.execute(
                "SELECT payload_json FROM records WHERE record_type = 'checkpoint'"
            ).fetchone()[0])
            broken["schema_version"] = 99
            digest, encoded = _canonical_digest(broken)
            raw.execute(
                "UPDATE records SET payload_json = ?, payload_digest = ? WHERE record_type = 'checkpoint'",
                (encoded, digest),
            )
            raw.commit()
        finally:
            raw.close()
        before = self.db.read_bytes()
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(StoreError, "parent_plan.plan_revision"):
                show_record(connection, "kdp_pin", "handoff", "handoff-2")
            with self.assertRaisesRegex(StoreError, "unsupported saved checkpoint payload schema"):
                show_record(connection, "kdp_pin", "checkpoint", "checkpoint-2")
        self.assertEqual(before, self.db.read_bytes())

    def test_generated_plan_snapshot_mismatch_and_domain_isolation_round_trip(self):
        saved = self.save_plan()
        raw = sqlite3.connect(str(self.db))
        try:
            payload = json.loads(raw.execute(
                "SELECT payload_json FROM records WHERE record_type = 'plan'"
            ).fetchone()[0])
            payload["plan"] = deepcopy(payload["plan"])
            payload["plan"]["objective"] = "Mutated generated snapshot"
            from runtime.store import _canonical_digest
            digest, encoded = _canonical_digest(payload)
            raw.execute(
                "UPDATE records SET payload_json = ?, payload_digest = ? WHERE record_type = 'plan'",
                (encoded, digest),
            )
            raw.commit()
        finally:
            raw.close()
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaises(ReconstructionMismatch):
                show_record(connection, "kdp_pin", "plan", saved["record"]["record_id"], recipes=RECIPES)
        sample_request = {
            "task_id": "listing-task", "plan_id": "plan-2", "objective": "Review a synthetic brief.",
            "capability": "brief-review", "domain_id": "research_sample",
            "artifacts": [self.artifact], "evidence": [self.note],
        }
        with open_store(self.db) as connection:
            sample = save_plan(
                connection, sample_request, (self.kdp, self.sample), RECIPES,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            research = show_record(connection, "research_sample", "plan", "plan-2", recipes=RECIPES)
            with self.assertRaises(ReconstructionMismatch):
                show_record(connection, "kdp_pin", "plan", "plan-2", revision=1, recipes=RECIPES)
        self.assertEqual("created", sample["status"])
        self.assertEqual("research_sample", research["record"]["domain_id"])
        self.assertEqual("compatible", research["reconstruction"]["status"])
        self.assertEqual("kdp_pin", saved["record"]["domain_id"])


class StoredRevisionValidationRepairTests(StoreFixture):
    """Reject malformed stored revisions before conversion, comparison, or return."""

    def _save_checkpoint(self):
        self.save_plan()
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        checkpoint = self.checkpoint(plan)
        with open_store(self.db) as connection:
            return save_checkpoint(
                connection, checkpoint, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), clock=lambda: datetime.fromisoformat(NOW),
            ), checkpoint

    def _save_handoff(self):
        self.save_plan()
        plan = create_plan(self.request, (self.kdp, self.sample), RECIPES)
        handoff = self.handoff(plan)
        with open_store(self.db) as connection:
            return save_handoff(
                connection, handoff, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                manifests=(self.kdp,), evidence_root=self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            ), handoff

    def _raw(self, foreign_keys=True):
        connection = sqlite3.connect(str(self.db))
        connection.execute(f"PRAGMA foreign_keys = {'ON' if foreign_keys else 'OFF'}")
        return connection

    def _set_row(self, record_type, **fields):
        raw = self._raw()
        try:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            raw.execute(
                f"UPDATE records SET {assignments} WHERE record_type = ?",
                (*fields.values(), record_type),
            )
            raw.commit()
        finally:
            raw.close()

    def _rewrite_parent_plan_revision(self, record_type, value):
        # Recompute digest so the test reaches revision validation rather than
        # stopping at the digest check. This exercises internal consistency, not
        # resistance to a coherent hostile rewriter of payload and digest together.
        raw = self._raw()
        try:
            payload = json.loads(raw.execute(
                "SELECT payload_json FROM records WHERE record_type = ?",
                (record_type,),
            ).fetchone()[0])
            payload["parent_plan"]["plan_revision"] = value
            from runtime.store import _canonical_digest
            digest, encoded = _canonical_digest(payload)
            raw.execute(
                "UPDATE records SET payload_json = ?, payload_digest = ? WHERE record_type = ?",
                (encoded, digest, record_type),
            )
            raw.commit()
        finally:
            raw.close()

    def test_fractional_checkpoint_plan_revision_is_rejected(self):
        saved, checkpoint = self._save_checkpoint()
        self._set_row("checkpoint", plan_revision=1.9)
        raw = self._raw()
        try:
            value, kind = raw.execute(
                "SELECT plan_revision, typeof(plan_revision) FROM records WHERE record_type = 'checkpoint'"
            ).fetchone()
        finally:
            raw.close()
        self.assertEqual((1.9, "real"), (value, kind))
        before = self.db.read_bytes()
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(StoreError, "stored plan_revision is not a positive integer"):
                show_record(connection, "kdp_pin", "checkpoint", "checkpoint-2")
            with self.assertRaisesRegex(StoreError, "stored plan_revision is not a positive integer"):
                review_stored_checkpoint(
                    connection, domain_id="kdp_pin", checkpoint_id="checkpoint-2", plan_revision=1,
                    recipes=RECIPES, evidence_root=self.root,
                    clock=lambda: datetime.fromisoformat(NOW),
                )
            with self.assertRaisesRegex(StoreError, "stored plan_revision is not a positive integer"):
                list_records(connection, "kdp_pin")
        self.assertEqual(before, self.db.read_bytes())
        with open_store(self.db) as connection:
            with self.assertRaisesRegex(StoreError, "stored plan_revision is not a positive integer"):
                save_checkpoint(
                    connection, checkpoint, domain_id="kdp_pin", plan_revision=1, recipes=RECIPES,
                    manifests=(self.kdp,), expected_previous_revision=0,
                    clock=lambda: datetime.fromisoformat(NOW),
                )
        self.assertEqual(before, self.db.read_bytes())
        self.assertEqual(1, saved["record"]["plan_revision"])

    def test_related_stored_revision_locations_reject_corruption(self):
        self.save_plan()
        self._set_row("plan", plan_revision=1.9)
        before_plan = self.db.read_bytes()
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(StoreError, "stored plan_revision is not a positive integer"):
                show_record(connection, "kdp_pin", "plan", "plan-2", recipes=RECIPES)
        self.assertEqual(before_plan, self.db.read_bytes())
        self._set_row("plan", plan_revision=1)

        self._save_handoff()
        self._set_row("handoff", plan_revision=1.9)
        before_handoff = self.db.read_bytes()
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(StoreError, "stored plan_revision is not a positive integer"):
                show_record(connection, "kdp_pin", "handoff", "handoff-2")
        self.assertEqual(before_handoff, self.db.read_bytes())
        self._set_row("handoff", plan_revision=1)

        # FK-off fixture only: keep latest and record revision aligned so list/show
        # receive the malformed stored value instead of a missing-row miss.
        raw = self._raw(foreign_keys=False)
        try:
            raw.execute(
                "UPDATE records SET revision = 1.9 "
                "WHERE domain_id = 'kdp_pin' AND record_type = 'plan' AND record_id = 'plan-2'"
            )
            raw.execute(
                "UPDATE latest SET revision = 1.9 "
                "WHERE domain_id = 'kdp_pin' AND record_type = 'plan' AND record_id = 'plan-2'"
            )
            raw.commit()
        finally:
            raw.close()
        before_revision = self.db.read_bytes()
        with open_store(self.db, readonly=True) as connection:
            with self.assertRaisesRegex(StoreError, "stored latest.revision is not a positive integer"):
                show_record(connection, "kdp_pin", "plan", "plan-2", recipes=RECIPES)
            with self.assertRaisesRegex(StoreError, "stored revision is not a positive integer"):
                list_records(connection, "kdp_pin")
        with open_store(self.db) as connection:
            with self.assertRaisesRegex(StoreError, "stored latest.revision is not a positive integer"):
                save_plan(
                    connection, self.request | {"objective": "Advance after corrupt latest"},
                    (self.kdp, self.sample), RECIPES, expected_previous_revision=1,
                    clock=lambda: datetime.fromisoformat(NOW),
                )
        self.assertEqual(before_revision, self.db.read_bytes())

    def test_payload_parent_revision_types_are_rejected(self):
        self._save_checkpoint()
        cases = (1.9, 1.0, "1", True, None, 0, -1)
        for value in cases:
            with self.subTest(value=value):
                self._rewrite_parent_plan_revision("checkpoint", value)
                before = self.db.read_bytes()
                with open_store(self.db, readonly=True) as connection:
                    with self.assertRaisesRegex(StoreError, "parent_plan.plan_revision"):
                        show_record(connection, "kdp_pin", "checkpoint", "checkpoint-2")
                self.assertEqual(before, self.db.read_bytes())

    def test_cli_storage_failure_and_valid_controls(self):
        saved, _checkpoint = self._save_checkpoint()
        self.assertEqual("created", saved["status"])
        with open_store(self.db, readonly=True) as connection:
            shown = show_record(connection, "kdp_pin", "checkpoint", "checkpoint-2")
            reviewed = review_stored_checkpoint(
                connection, domain_id="kdp_pin", checkpoint_id="checkpoint-2", plan_revision=1,
                recipes=RECIPES, evidence_root=self.root,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            listed = list_records(connection, "kdp_pin")
        self.assertEqual("retrieved", shown["status"])
        self.assertEqual(1, shown["record"]["plan_revision"])
        self.assertEqual(ELIGIBLE, reviewed["status"])
        self.assertFalse(reviewed["execution_authorized"])
        self.assertFalse(reviewed["publication_authorized"])
        checkpoint_meta = next(item for item in listed["records"] if item["record_type"] == "checkpoint")
        self.assertEqual(1, checkpoint_meta["plan_revision"])

        first = self.save_plan()
        with open_store(self.db) as connection:
            retry_zero = save_plan(
                connection, self.request, (self.kdp, self.sample), RECIPES,
                expected_previous_revision=0, clock=lambda: datetime.fromisoformat(NOW),
            )
            advanced = save_plan(
                connection,
                self.request | {"objective": "Historical retry control objective"},
                (self.kdp, self.sample), RECIPES, expected_previous_revision=1,
                clock=lambda: datetime.fromisoformat(NOW),
            )
            historical = save_plan(
                connection, self.request, (self.kdp, self.sample), RECIPES,
                expected_previous_revision=0, clock=lambda: datetime.fromisoformat(NOW),
            )
        self.assertEqual("already-present", retry_zero["status"])
        self.assertEqual(1, retry_zero["record"]["revision"])
        self.assertEqual("new-revision", advanced["status"])
        self.assertEqual(2, advanced["record"]["revision"])
        self.assertEqual("already-present", historical["status"])
        self.assertEqual(1, historical["record"]["revision"])
        with open_store(self.db, readonly=True) as connection:
            latest = show_record(
                connection, "kdp_pin", "plan", first["record"]["record_id"], recipes=RECIPES,
            )
        self.assertEqual(2, latest["record"]["revision"])

        self._set_row("checkpoint", plan_revision=1.9)
        before = self.db.read_bytes()
        code, err = self.cli(
            "show", "--domain-id", "kdp_pin", "--record-type", "checkpoint",
            "--record-id", "checkpoint-2",
        )
        self.assertEqual(4, code)
        self.assertEqual("storage-failure", err["error"])
        self.assertNotEqual("unexpected-failure", err["error"])
        self.assertIn("positive integer", err["message"])
        self.assertFalse(err["execution_authorized"])
        self.assertFalse(err["publication_authorized"])
        self.assertEqual(before, self.db.read_bytes())

        code, listed_err = self.cli("list", "--domain-id", "kdp_pin")
        self.assertEqual((4, "storage-failure"), (code, listed_err["error"]))
        self.assertEqual(before, self.db.read_bytes())

        with open_store(self.db) as connection:
            with self.assertRaises(ContractError):
                save_plan(
                    connection, self.request, (self.kdp, self.sample), RECIPES,
                    expected_previous_revision=True,
                )
            with self.assertRaises(ContractError):
                save_checkpoint(
                    connection,
                    self.checkpoint(create_plan(self.request, (self.kdp, self.sample), RECIPES)),
                    domain_id="kdp_pin", plan_revision=1.0, recipes=RECIPES, manifests=(self.kdp,),
                )
        code, invalid = self.cli(
            "show", "--domain-id", "kdp_pin", "--record-type", "checkpoint",
            "--record-id", "checkpoint-2", "--revision", "0",
        )
        self.assertEqual((2, "invalid-input"), (code, invalid["error"]))
        self.assertEqual(before, self.db.read_bytes())


if __name__ == "__main__":
    unittest.main()
