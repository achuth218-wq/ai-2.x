"""Exercise the actual CI prepare/execute paths with a simulated Konnect target."""
from pathlib import Path
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import deploy
from common import ENVIRONMENTS, ConfigError, read_yaml, write_yaml
from promotion import seal_bundle


class ReviewedPlanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bundle = self.root / "bundle"
        self.review = self.root / "review"
        for name in ENVIRONMENTS:
            env = read_yaml(ROOT / "tests/fixtures/environments" / f"{name}.yaml")
            if name == "dev":
                env = json.loads(json.dumps(env).replace(".invalid", ".example.test"))
                env.update(deployment_enabled=True, ai_gateway_id="22222222-2222-4222-8222-222222222222")
                self.target = env
            write_yaml(self.bundle / "environments" / f"{name}.yaml", env)
        write_yaml(self.bundle / "catalog.yaml", read_yaml(ROOT / "catalog.yaml"))
        seal_bundle(self.bundle, "a" * 40)
        self.output = self.root / "output"
        self.calls = []
        values = dict(EXPECTED_NAMESPACE=self.target["namespace"], EXPECTED_AI_GATEWAY_ID=self.target["ai_gateway_id"],
                      KONNECT_TOKEN="test", SMOKE_BEARER_TOKEN="test", GITHUB_RUN_ID="81", GITHUB_RUN_ATTEMPT="1",
                      RELEASE_RUN_ID="45", GITHUB_SHA="b" * 40, GITHUB_OUTPUT=str(self.output))
        for ctx in (patch.dict(os.environ, values), patch.object(deploy, "run", side_effect=self.cli),
                    patch.object(deploy, "smoke"),
                    patch.object(deploy, "konnect_get", return_value={"name": self.target["ai_gateway_name"],
                                 "id": self.target["ai_gateway_id"], "config_version": 4})):
            ctx.start()
            self.addCleanup(ctx.stop)
        deploy.deploy(self.bundle, "dev", "prepare", self.review)
        os.environ["APPROVAL_HASH"] = self.output.read_text().strip().split("=")[1]

    def cli(self, *args, **kwargs):
        self.calls.append(args[1])
        if args[1] == "plan":
            args[args.index("--output-file") + 1].write_text('{"plan":"original"}')

    def execute(self):
        deploy.deploy(self.bundle, "dev", "execute", self.review)

    def test_applies_reviewed_file_without_replanning(self):
        self.execute()
        self.assertEqual(self.calls, ["plan", "diff", "apply"])

    def test_modified_executable_rejected(self):
        (self.review / "ai-plan.json").write_text('{"plan":"changed"}')
        with self.assertRaisesRegex(ConfigError, "digest"):
            self.execute()
        self.assertNotIn("apply", self.calls)

    def test_wrong_run_rejected(self):
        with patch.dict(os.environ, {"GITHUB_RUN_ID":"82"}), self.assertRaisesRegex(ConfigError, "target, run"):
            self.execute()
        self.assertNotIn("apply", self.calls)

    def test_changed_control_plane_revision_rejected(self):
        deploy.konnect_get.return_value["config_version"] = 5
        with self.assertRaisesRegex(ConfigError, "configuration changed"):
            self.execute()
        self.assertNotIn("apply", self.calls)
