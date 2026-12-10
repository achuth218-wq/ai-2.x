"""Promotion checks that prevent altered, forked, or out-of-order releases."""

import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "promotion.py"
SPEC = importlib.util.spec_from_file_location("promotion", MODULE_PATH)
promotion = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(promotion)

SOURCE_SHA = "a" * 40


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.bundle = Path(self.directory.name) / "bundle"
        (self.bundle / "contracts").mkdir(parents=True)
        (self.bundle / "contracts" / "orders.yaml").write_text("openapi: 3.0.3\n")
        (self.bundle / "gateway.yaml").write_text("services: []\n")
        promotion.seal_bundle(self.bundle, SOURCE_SHA)

    def test_sealing_is_deterministic_and_checks_source(self):
        before = (self.bundle / "manifest.json").read_bytes()
        promotion.seal_bundle(self.bundle, SOURCE_SHA)
        self.assertEqual(before, (self.bundle / "manifest.json").read_bytes())
        promotion.verify_bundle(self.bundle, SOURCE_SHA)
        with self.assertRaisesRegex(promotion.PromotionError, "source SHA"):
            promotion.verify_bundle(self.bundle, "b" * 40)

    def test_modified_file_is_rejected(self):
        (self.bundle / "gateway.yaml").write_text("services: [unauthorized]\n")
        with self.assertRaisesRegex(promotion.PromotionError, "modified"):
            promotion.verify_bundle(self.bundle)

    def test_extra_and_missing_files_are_rejected(self):
        extra = self.bundle / "extra.yaml"
        extra.write_text("unexpected")
        with self.assertRaisesRegex(promotion.PromotionError, "membership"):
            promotion.verify_bundle(self.bundle)
        extra.unlink()
        (self.bundle / "gateway.yaml").unlink()
        with self.assertRaisesRegex(promotion.PromotionError, "membership"):
            promotion.verify_bundle(self.bundle)

    def test_manifest_path_traversal_is_rejected(self):
        for path in ("../outside", "/absolute", "contracts/../../escape", "a\\b", "./gateway.yaml"):
            with self.subTest(path=path):
                manifest = promotion.read_json(self.bundle / "manifest.json")
                manifest["files"] = {path: "a" * 64}
                promotion.write_json(self.bundle / "manifest.json", manifest)
                with self.assertRaises(promotion.PromotionError):
                    promotion.verify_bundle(self.bundle)

    def test_symlinks_are_rejected_including_directory_links(self):
        link = self.bundle / "shortcut"
        link.symlink_to(self.bundle / "contracts", target_is_directory=True)
        with self.assertRaisesRegex(promotion.PromotionError, "Symbolic links"):
            promotion.verify_bundle(self.bundle)

    def test_duplicate_json_keys_are_rejected(self):
        (self.bundle / "manifest.json").write_text('{"source_sha":"a","source_sha":"b"}')
        with self.assertRaisesRegex(promotion.PromotionError, "Duplicate JSON"):
            promotion.verify_bundle(self.bundle)

    def receipt(self):
        return promotion.make_receipt(self.bundle, "dev", "101", run_id="202",
                                      run_attempt="1", repository="example/platform")

    def test_successful_matching_deployment_is_accepted(self):
        receipt = self.receipt()
        metadata = {"status": "success", "run_id": "202", "run_attempt": "1",
                    "repository": "example/platform"}
        promotion.verify_receipt(self.bundle, receipt, "dev", "101", metadata)

    def test_receipt_cannot_promote_a_plan_or_different_release(self):
        cases = {"operation": "plan", "status": "failure", "environment": "sandbox",
                 "release_run_id": "999", "source_sha": "b" * 40,
                 "manifest_sha256": "b" * 64}
        for key, value in cases.items():
            with self.subTest(field=key):
                receipt = self.receipt()
                receipt[key] = value
                with self.assertRaises(promotion.PromotionError):
                    promotion.verify_receipt(self.bundle, receipt, "dev", "101")

    def test_stale_attempt_receipt_is_rejected(self):
        metadata = {"status": "success", "run_id": "202", "run_attempt": "2",
                    "repository": "example/platform"}
        with self.assertRaisesRegex(promotion.PromotionError, "run_attempt"):
            promotion.verify_receipt(self.bundle, self.receipt(), "dev", "101", metadata)


class WorkflowProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.repository = {"id": 7, "full_name": "example/platform"}
        self.run = {
            "id": 101, "run_attempt": 1, "status": "completed", "conclusion": "success",
            "event": "push", "head_branch": "main", "head_sha": SOURCE_SHA,
            "path": ".github/workflows/onboarding-release.yml",
            "repository": copy.deepcopy(self.repository),
            "head_repository": copy.deepcopy(self.repository),
        }

    def check(self, run=None):
        return promotion.check_run(run or self.run, self.repository, run_id="101",
                                   workflow="onboarding-release.yml")

    def test_same_repository_successful_main_run_is_accepted(self):
        self.assertEqual(self.check()["source_sha"], SOURCE_SHA)

    def test_wrong_workflow_branch_event_or_status_is_rejected(self):
        for key, value in {"id": 102, "status": "in_progress", "conclusion": "failure",
                           "event": "pull_request", "head_branch": "feature/untrusted",
                           "path": ".github/workflows/untrusted.yml"}.items():
            with self.subTest(field=key):
                run = copy.deepcopy(self.run)
                run[key] = value
                with self.assertRaises(promotion.PromotionError):
                    self.check(run)

    def test_fork_run_is_rejected_even_with_matching_repo_name(self):
        for field in ("repository", "head_repository"):
            with self.subTest(field=field):
                run = copy.deepcopy(self.run)
                run[field]["id"] = 8
                with self.assertRaisesRegex(promotion.PromotionError, "repository"):
                    self.check(run)

    def test_partial_sha_or_missing_attempt_is_rejected(self):
        for key, value in (("head_sha", "abc123"), ("run_attempt", None)):
            with self.subTest(field=key):
                run = copy.deepcopy(self.run)
                run[key] = value
                with self.assertRaises(promotion.PromotionError):
                    self.check(run)


if __name__ == "__main__":
    unittest.main()
