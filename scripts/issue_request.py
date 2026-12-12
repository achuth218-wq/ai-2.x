"""Validate a GitHub Issue Form request and prepare safe workflow inputs."""
import argparse
import json
import os
from pathlib import Path
import re

from folders import select_service
from policy_options import validate_policy_options

REQUEST_LABEL = "ai-deployment-request"
AUTHORIZED_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}
TARGETS = {"sandbox", "dev", "qa", "preprod", "prod"}
FAMILIES = {"LLM": "llm", "MCP": "mcp", "A2A": "a2a"}
RATE_LIMIT_CHOICES = {
    "Use service-folder default": "folder-default",
    "Customize requests per minute": "custom",
    "Disable request limit": "disabled",
}
PROMPT_GUARD_CHOICES = {
    "Use service-folder default": "folder-default",
    "Enable prompt guard": "enabled",
    "Disable prompt guard": "disabled",
}
CONFIRMATION = (
    "I verified the selected environment, service folder, policies, and upstream configuration; "
    "I understand deployment waits for environment approval."
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse_sections(body):
    sections = {}
    pattern = re.compile(r"(?ms)^### ([^\r\n]+)\r?\n(.*?)(?=^### |\Z)")
    for match in pattern.finditer(body):
        heading = match.group(1).strip()
        require(heading not in sections, f"Duplicate issue form field: {heading}")
        sections[heading] = match.group(2)
    return sections


def answer(sections, heading):
    require(heading in sections, f"Missing issue form field: {heading}")
    values = [line.strip() for line in sections[heading].splitlines() if line.strip()]
    require(len(values) == 1, f"Expected one selection for {heading}")
    return values[0]


def optional_answer(sections, heading):
    values = [
        line.strip()
        for line in sections.get(heading, "").splitlines()
        if line.strip()
    ]
    require(len(values) <= 1, f"Expected one value for {heading}")
    return values[0] if values else ""


def prompt_phrases(sections):
    phrases = [
        line.strip()
        for line in sections.get("Prompt guard phrases", "").splitlines()
        if line.strip()
    ]
    return "json:" + json.dumps(phrases, separators=(",", ":")) if phrases else ""


def parse_request(event):
    issue = event.get("issue")
    require(isinstance(issue, dict), "GitHub event does not contain an issue")
    require(
        issue.get("author_association") in AUTHORIZED_ASSOCIATIONS,
        "Only repository owners, members, or collaborators can request deployments",
    )
    labels = {
        label.get("name")
        for label in issue.get("labels", [])
        if isinstance(label, dict) and isinstance(label.get("name"), str)
    }
    require(REQUEST_LABEL in labels, "Issue is missing the deployment request label")

    sections = parse_sections(issue.get("body") or "")
    target = answer(sections, "Target environment")
    family = answer(sections, "AI deployment type")
    folder = answer(sections, "Service folder")
    rate_limit_choice = answer(sections, "Request rate-limit policy")
    prompt_guard_choice = answer(sections, "Prompt guard policy")
    require(rate_limit_choice in RATE_LIMIT_CHOICES, "Select a valid request rate-limit option")
    require(prompt_guard_choice in PROMPT_GUARD_CHOICES, "Select a valid prompt guard option")
    requests_per_minute = optional_answer(sections, "Requests per minute")
    deny_phrases = prompt_phrases(sections)
    require(
        len(sections.get("Deployment reason", "").strip()) >= 10,
        "Provide a deployment reason of at least 10 characters",
    )
    confirmation = sections.get("Deployment confirmation", "")
    require(
        re.search(r"(?im)^\s*-\s*\[x\]\s*" + re.escape(CONFIRMATION) + r"\s*$", confirmation),
        "Confirm the deployment checklist before submitting",
    )
    require(target in TARGETS, f"Unsupported target environment: {target}")
    require(family in FAMILIES, f"Unsupported AI deployment type: {family}")
    select_service(FAMILIES[family], folder)
    rate_limit_mode = RATE_LIMIT_CHOICES[rate_limit_choice]
    prompt_guard_mode = PROMPT_GUARD_CHOICES[prompt_guard_choice]
    validate_policy_options(
        FAMILIES[family],
        rate_limit_mode,
        requests_per_minute,
        prompt_guard_mode,
        deny_phrases,
    )

    return {
        "target": target,
        "deployment_type": family,
        "service_folder": folder,
        "rate_limit_mode": rate_limit_mode,
        "requests_per_minute": requests_per_minute,
        "prompt_guard_mode": prompt_guard_mode,
        "prompt_guard_phrases": deny_phrases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event_path", type=Path)
    args = parser.parse_args()
    event = json.loads(args.event_path.read_text())
    request = parse_request(event)
    output = Path(os.environ["GITHUB_OUTPUT"])
    with output.open("a", encoding="utf-8") as stream:
        for key, value in request.items():
            stream.write(f"{key}={value}\n")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError, json.JSONDecodeError) as error:
        raise SystemExit(str(error))
