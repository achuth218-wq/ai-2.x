"""Validate a GitHub Issue Form request and prepare safe workflow inputs."""
import argparse
import json
import os
from pathlib import Path
import re

from folders import select_service

REQUEST_LABEL = "ai-deployment-request"
AUTHORIZED_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}
TARGETS = {"sandbox", "dev", "qa", "preprod", "prod"}
FAMILIES = {"LLM": "llm", "MCP": "mcp", "A2A": "a2a"}
CONFIRMATION = (
    "I verified the selected environment, service folder, and upstream configuration; "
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

    return {
        "target": target,
        "deployment_type": family,
        "service_folder": folder,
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
