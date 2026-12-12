import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from issue_request import parse_request


def event(body, author_association="COLLABORATOR", labels=None):
    return {
        "issue": {
            "author_association": author_association,
            "labels": [{"name": label} for label in (labels or ["ai-deployment-request"])],
            "body": body,
        }
    }


VALID_BODY = """### Target environment

sandbox

### AI deployment type

LLM

### Service folder

assistant

### Request rate-limit policy

Use service-folder default

### Requests per minute

### Prompt guard policy

Use service-folder default

### Prompt guard phrases

### Deployment reason

Test a sandbox assistant.

### Deployment confirmation

- [x] I verified the selected environment, service folder, policies, and upstream configuration; I understand deployment waits for environment approval.
"""


class IssueRequestTests(unittest.TestCase):
    def test_parses_valid_request(self):
        self.assertEqual(
            parse_request(event(VALID_BODY)),
            {
                "target": "sandbox",
                "deployment_type": "LLM",
                "service_folder": "assistant",
                "rate_limit_mode": "folder-default",
                "requests_per_minute": "",
                "prompt_guard_mode": "folder-default",
                "prompt_guard_phrases": "",
            },
        )

    def test_rejects_untrusted_issue_author(self):
        with self.assertRaisesRegex(ValueError, "Only repository owners"):
            parse_request(event(VALID_BODY, author_association="NONE"))

    def test_rejects_folder_from_different_family(self):
        body = VALID_BODY.replace("LLM\n\n### Service folder", "MCP\n\n### Service folder")
        with self.assertRaisesRegex(ValueError, "belongs to LLM, not MCP"):
            parse_request(event(body))

    def test_rejects_issue_without_request_label(self):
        with self.assertRaisesRegex(ValueError, "missing the deployment request label"):
            parse_request(event(VALID_BODY, labels=["question"]))

    def test_requires_deployment_reason(self):
        body = VALID_BODY.replace("Test a sandbox assistant.", "short")
        with self.assertRaisesRegex(ValueError, "deployment reason of at least 10 characters"):
            parse_request(event(body))

    def test_requires_confirmation(self):
        body = VALID_BODY.replace("- [x]", "- [ ]")
        with self.assertRaisesRegex(ValueError, "Confirm the deployment checklist"):
            parse_request(event(body))

    def test_parses_custom_policy_settings(self):
        body = VALID_BODY.replace(
            "### Request rate-limit policy\n\nUse service-folder default",
            "### Request rate-limit policy\n\nCustomize requests per minute",
        ).replace(
            "### Requests per minute\n\n### Prompt guard policy",
            "### Requests per minute\n\n120\n\n### Prompt guard policy",
        ).replace(
            "### Prompt guard phrases\n\n### Deployment reason",
            "### Prompt guard phrases\n\nprivate key\ninternal-only\n\n### Deployment reason",
        )
        request = parse_request(event(body))
        self.assertEqual(request["rate_limit_mode"], "custom")
        self.assertEqual(request["requests_per_minute"], "120")
        self.assertEqual(
            request["prompt_guard_phrases"],
            'json:["private key","internal-only"]',
        )

    def test_preserves_commas_in_literal_prompt_phrases(self):
        body = VALID_BODY.replace(
            "### Prompt guard phrases\n\n### Deployment reason",
            "### Prompt guard phrases\n\nprivate, key\n\n### Deployment reason",
        )
        request = parse_request(event(body))
        self.assertEqual(request["prompt_guard_phrases"], 'json:["private, key"]')

    def test_rejects_prompt_guard_for_mcp(self):
        body = VALID_BODY.replace("assistant\n\n### Request rate-limit policy", "tools\n\n### Request rate-limit policy")
        body = body.replace("LLM\n\n### Service folder", "MCP\n\n### Service folder")
        body = body.replace(
            "### Prompt guard policy\n\nUse service-folder default",
            "### Prompt guard policy\n\nEnable prompt guard",
        )
        with self.assertRaisesRegex(ValueError, "only be enabled for an LLM"):
            parse_request(event(body))


if __name__ == "__main__":
    unittest.main()
