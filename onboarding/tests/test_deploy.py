"""Deployment ordering and isolation guarantees, with all live calls mocked."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import common
import deploy
from promotion import seal_bundle
from smoke import SmokeError


def source_environments():
    return {name: common.read_yaml(ROOT / "tests" / "fixtures" / "environments" / f"{name}.yaml")
            for name in common.ENVIRONMENTS}


class EnvironmentIsolationTests(unittest.TestCase):
    def test_ai_route_prefix_overlap_is_rejected_in_both_orders(self):
        for first, second in (("/shared", "/shared/tools"), ("/shared/tools", "/shared")):
            with self.subTest(first=first):
                catalog = common.read_yaml(ROOT / "catalog.yaml")
                catalog["llm"]["path"] = first
                catalog["mcp"]["path"] = second
                with self.assertRaisesRegex(common.ConfigError, "overlap"):
                    common.validate_catalog(catalog)

    def test_sandbox_cannot_share_a_proxy_origin_with_production(self):
        environments = source_environments()
        environments["sandbox"]["ai_proxy_url"] = environments["prod"]["ai_proxy_url"]
        with self.assertRaises(common.ConfigError):
            common.validate_environments(environments)

    def test_sandbox_rejects_non_sandbox_backend(self):
        environments = source_environments()
        env = environments["sandbox"]
        old_host = "tools.sandbox.invalid"
        env["mcp_upstream_url"] = "https://tools.prod.invalid/mcp"
        env["allowed_upstream_hosts"] = ["tools.prod.invalid" if host == old_host else host
                                         for host in env["allowed_upstream_hosts"]]
        with self.assertRaisesRegex(common.ConfigError, "dedicated DNS"):
            common.validate_environments(environments)

    def test_duplicate_ai_gateway_ids_are_rejected(self):
        environments = source_environments()
        environments["sandbox"]["ai_gateway_id"] = environments["prod"]["ai_gateway_id"]
        with self.assertRaisesRegex(common.ConfigError, "isolated"):
            common.validate_environments(environments)


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.bundle = Path(self.directory.name) / "bundle"
        self.bundle.mkdir()
        self.environments = source_environments()
        # Enable only dev, using distinct test identifiers. No actual service is contacted.
        env = json.loads(json.dumps(self.environments["dev"]).replace(".invalid", ".example.test"))
        env["deployment_enabled"] = True
        env["ai_gateway_id"] = "22222222-2222-4222-8222-222222222222"
        self.environments["dev"] = env
        self.env = env
        self.catalog = common.read_yaml(ROOT / "catalog.yaml")
        self.save_bundle()
        self.environment = patch.dict(os.environ, {
            "KONNECT_TOKEN": "test-management-token",
            "SMOKE_BEARER_TOKEN": "test-smoke-token",
            "EXPECTED_AI_GATEWAY_ID": env["ai_gateway_id"],
            "EXPECTED_NAMESPACE": env["namespace"],
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def save_bundle(self):
        common.write_yaml(self.bundle / "catalog.yaml", self.catalog)
        for name, values in self.environments.items():
            common.write_yaml(self.bundle / "environments" / f"{name}.yaml", values)
            common.write_yaml(self.bundle / "rendered" / name / "ai.yaml", {})
        seal_bundle(self.bundle, "a" * 40)

    def konnect_responses(self):
        return [
            {"id": self.env["ai_gateway_id"], "name": self.env["ai_gateway_name"]},
        ]

    @staticmethod
    def is_mutation(arguments):
        return arguments[:2] == ("kongctl", "apply")

    @patch.object(deploy, "smoke")
    @patch.object(deploy, "run")
    @patch.object(deploy, "konnect_get")
    def test_disabled_environment_stops_before_network(self, network, command, smoke_check):
        self.environments["dev"]["deployment_enabled"] = False
        self.save_bundle()
        with self.assertRaisesRegex(common.ConfigError, "disabled"):
            deploy.deploy(self.bundle, "dev", "deploy")
        network.assert_not_called()
        command.assert_not_called()
        smoke_check.assert_not_called()

    @patch.object(deploy, "run")
    @patch.object(deploy, "konnect_get")
    def test_wrong_environment_binding_stops_before_network(self, network, command):
        with patch.dict(os.environ, {"EXPECTED_AI_GATEWAY_ID": "unexpected-target"}):
            with self.assertRaisesRegex(common.ConfigError, "EXPECTED_AI_GATEWAY_ID"):
                deploy.deploy(self.bundle, "dev", "deploy")
        network.assert_not_called()
        command.assert_not_called()

    @patch.object(deploy, "run")
    @patch.object(deploy, "konnect_get")
    def test_live_name_id_mismatch_stops_before_plan(self, network, command):
        network.return_value = {"id": self.env["ai_gateway_id"], "name": "wrong-ai-gateway"}
        with self.assertRaisesRegex(common.ConfigError, "binding"):
            deploy.deploy(self.bundle, "dev", "deploy")
        self.assertEqual(network.call_count, 1)
        command.assert_not_called()

    @patch.object(deploy, "smoke")
    @patch.object(deploy, "run")
    @patch.object(deploy, "konnect_get")
    def test_preview_runs_all_plans_without_mutation_or_smoke(self, network, command, smoke_check):
        network.side_effect = self.konnect_responses()
        deploy.deploy(self.bundle, "dev", "plan")
        commands = [call.args for call in command.call_args_list]
        self.assertFalse(any(self.is_mutation(arguments) for arguments in commands))
        self.assertEqual(sum(args[:2] == ("kongctl", "plan") for args in commands), 1)
        self.assertEqual(sum(args[:2] == ("kongctl", "diff") for args in commands), 1)
        self.assertTrue(all(args[0] == "kongctl" for args in commands))
        smoke_check.assert_not_called()

    @patch.object(deploy, "smoke")
    @patch.object(deploy, "run")
    @patch.object(deploy, "konnect_get")
    def test_ai_planning_precedes_apply_and_smoke(self, network, command, smoke_check):
        network.side_effect = self.konnect_responses()
        events = []
        command.side_effect = lambda *args, **kwargs: events.append(args)
        smoke_check.side_effect = lambda *args: events.append(("smoke",))
        deploy.deploy(self.bundle, "dev", "deploy")
        first_write = next(index for index, args in enumerate(events) if self.is_mutation(args))
        planning = events[:first_write]
        self.assertTrue(any(args[:2] == ("kongctl", "plan") for args in planning))
        self.assertTrue(any(args[:2] == ("kongctl", "diff") for args in planning))
        self.assertEqual(events[-1], ("smoke",))
        self.assertEqual(sum(self.is_mutation(args) for args in events), 1)
        self.assertEqual([args[:2] for args in events],
                         [("kongctl", "plan"), ("kongctl", "diff"), ("kongctl", "apply"), ("smoke",)])
        plan_command = events[0]
        self.assertEqual(plan_command[plan_command.index("--require-namespace") + 1], self.env["namespace"])

    @patch.object(deploy, "smoke")
    @patch.object(deploy, "run")
    @patch.object(deploy, "konnect_get")
    def test_ai_plan_failure_prevents_every_write(self, network, command, smoke_check):
        network.side_effect = self.konnect_responses()
        def fail_plan(*args, **kwargs):
            if args[:2] == ("kongctl", "plan"):
                raise subprocess.CalledProcessError(1, ["kongctl", "plan"])
        command.side_effect = fail_plan
        with self.assertRaises(subprocess.CalledProcessError):
            deploy.deploy(self.bundle, "dev", "deploy")
        self.assertFalse(any(self.is_mutation(call.args) for call in command.call_args_list))
        smoke_check.assert_not_called()

    @patch.object(deploy, "smoke")
    @patch.object(deploy, "run")
    @patch.object(deploy, "konnect_get")
    def test_smoke_failure_cannot_return_deployment_success(self, network, command, smoke_check):
        network.side_effect = self.konnect_responses()
        smoke_check.side_effect = SmokeError("Contract check failed")
        with self.assertRaisesRegex(SmokeError, "Contract check failed"):
            deploy.deploy(self.bundle, "dev", "deploy")

    @patch.object(deploy, "deploy", side_effect=SmokeError("Contract check failed"))
    def test_smoke_failure_returns_clean_nonzero_cli_status(self, mocked):
        arguments = ["deploy.py", "--bundle", str(self.bundle), "--environment", "dev", "--operation", "deploy"]
        with patch.object(sys, "argv", arguments):
            self.assertEqual(deploy.main(), 1)

    @patch.object(deploy, "run")
    @patch.object(deploy, "konnect_get")
    def test_missing_smoke_token_blocks_all_mutations(self, network, command):
        network.side_effect = self.konnect_responses()
        with patch.dict(os.environ, {"SMOKE_BEARER_TOKEN": ""}):
            with self.assertRaisesRegex(common.ConfigError, "SMOKE_BEARER_TOKEN"):
                deploy.deploy(self.bundle, "dev", "deploy")
        command.assert_not_called()


if __name__ == "__main__":
    unittest.main()
