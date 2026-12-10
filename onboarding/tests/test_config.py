"""Exercise isolation and preflight failures without contacting Konnect."""

import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import ConfigError, ENVIRONMENTS, read_yaml, validate_catalog, validate_environments


class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.environments = {name: read_yaml(ROOT / "tests" / "fixtures" / "environments" / f"{name}.yaml") for name in ENVIRONMENTS}

    def test_disabled_examples_are_valid_offline(self):
        validate_environments(self.environments)
        self.assertTrue(all(not value["deployment_enabled"] for value in self.environments.values()))

    def test_runtime_below_23_is_rejected(self):
        self.environments["dev"]["ai_runtime_minor"] = "2.1"
        with self.assertRaisesRegex(ConfigError, "2.3 or later"):
            validate_environments(self.environments)

    def test_23_baseline_and_later_runtime_are_accepted(self):
        for version in ("2.3", "2.4"):
            self.environments["dev"]["ai_runtime_minor"] = version
            validate_environments(self.environments)

    def test_traditional_api_onboarding_is_rejected(self):
        catalog = read_yaml(ROOT / "catalog.yaml")
        catalog["http"] = []
        with self.assertRaisesRegex(ConfigError, "only LLM, MCP, and A2A"):
            validate_catalog(catalog)

    def test_control_plane_reuse_is_rejected(self):
        self.environments["prod"]["ai_gateway_id"] = self.environments["sandbox"]["ai_gateway_id"]
        with self.assertRaisesRegex(ConfigError, "isolated"):
            validate_environments(self.environments)

    def test_sandbox_external_provider_is_rejected(self):
        env = self.environments["sandbox"]
        env["llm_upstream_url"] = "https://api.openai.com/v1/chat/completions"
        env["allowed_upstream_hosts"].remove("llm.sandbox.invalid")
        env["allowed_upstream_hosts"].append("api.openai.com")
        with self.assertRaisesRegex(ConfigError, "dedicated DNS"):
            validate_environments(self.environments)

    def test_enabled_placeholders_are_rejected(self):
        self.environments["dev"]["deployment_enabled"] = True
        with self.assertRaisesRegex(ConfigError, "placeholder"):
            validate_environments(self.environments)

    def test_missing_environment_is_rejected(self):
        del self.environments["test"]
        with self.assertRaisesRegex(ConfigError, "five"):
            validate_environments(self.environments)

    def test_contract_path_cannot_escape_bundle(self):
        catalog = read_yaml(ROOT / "catalog.yaml")
        catalog["llm"]["contract"] = "contracts/../../secret"
        with self.assertRaisesRegex(ConfigError, "inside"):
            validate_catalog(catalog)


if __name__ == "__main__":
    unittest.main()
