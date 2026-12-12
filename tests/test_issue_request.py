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

### Deployment reason

Test a sandbox assistant.

### Deployment confirmation

- [x] I verified the selected environment, service folder, and upstream configuration; I understand deployment waits for environment approval.
"""


class IssueRequestTests(unittest.TestCase):
    def test_parses_valid_request(self):
        self.assertEqual(
            parse_request(event(VALID_BODY)),
            {
                "target": "sandbox",
                "deployment_type": "LLM",
                "service_folder": "assistant",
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


if __name__ == "__main__":
    unittest.main()
