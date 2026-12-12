import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from policy_options import apply_policy_options


def llm_document():
    return {
        "ai_gateway_policies": [
            {
                "ref": "request-limit",
                "type": "rate-limiting-advanced",
                "config": {"limit": [60]},
            },
            {
                "ref": "prompt-guard",
                "type": "ai-prompt-guard",
                "config": {"deny_patterns": ["(?i)BLOCK_ME_TEST"]},
            },
        ],
        "ai_gateway_models": [
            {"policies": ["request-limit#name", "prompt-guard#name"]}
        ],
    }


class PolicyOptionTests(unittest.TestCase):
    def test_folder_defaults_leave_policy_configuration_unchanged(self):
        document = llm_document()
        apply_policy_options(document, "llm", "folder-default", "", "folder-default", "")
        self.assertEqual(document["ai_gateway_policies"][0]["config"]["limit"], [60])
        self.assertEqual(document["ai_gateway_models"][0]["policies"], [
            "request-limit#name",
            "prompt-guard#name",
        ])

    def test_custom_limit_and_literal_prompt_phrases_are_applied(self):
        document = llm_document()
        apply_policy_options(document, "llm", "custom", "120", "folder-default", "ignore.*,secret")
        self.assertEqual(document["ai_gateway_policies"][0]["config"]["limit"], [120])
        self.assertEqual(
            document["ai_gateway_policies"][1]["config"]["deny_patterns"],
            [r"(?i)ignore\.\*", r"(?i)secret"],
        )

    def test_json_phrase_input_preserves_commas(self):
        document = llm_document()
        apply_policy_options(
            document,
            "llm",
            "folder-default",
            "",
            "folder-default",
            'json:["private, key"]',
        )
        self.assertEqual(
            document["ai_gateway_policies"][1]["config"]["deny_patterns"],
            [r"(?i)private,\ key"],
        )

    def test_disabling_policies_detaches_them_without_removing_definitions(self):
        document = llm_document()
        apply_policy_options(document, "llm", "disabled", "", "disabled", "")
        self.assertEqual(document["ai_gateway_models"][0]["policies"], [])
        self.assertEqual(len(document["ai_gateway_policies"]), 2)

    def test_rejects_prompt_guard_for_mcp(self):
        document = {
            "ai_gateway_policies": [],
            "ai_gateway_mcp_servers": [{"policies": []}],
        }
        with self.assertRaisesRegex(ValueError, "only be enabled for an LLM"):
            apply_policy_options(document, "mcp", "folder-default", "", "enabled", "")

    def test_rejects_invalid_custom_limit(self):
        with self.assertRaisesRegex(ValueError, "whole-number"):
            apply_policy_options(llm_document(), "llm", "custom", "0.5", "folder-default", "")

    def test_rejects_empty_prompt_phrase(self):
        with self.assertRaisesRegex(ValueError, "must not be empty"):
            apply_policy_options(llm_document(), "llm", "folder-default", "", "folder-default", "first,,third")


if __name__ == "__main__":
    unittest.main()
