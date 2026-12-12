"""Discover service folders and synchronize family-specific Actions choice lists."""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("llm", "mcp", "a2a")
WORKFLOWS = {kind: ROOT / f".github/workflows/deploy-{kind}.yml" for kind in KINDS}


def inventory():
    result = {}
    for kind in KINDS:
        for directory in sorted((ROOT / kind.upper()).glob("*")):
            if not directory.is_dir():
                continue
            if directory.resolve() != directory or not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", directory.name):
                raise ValueError(f"Invalid service directory: {directory}")
            for name in ("service.json", "manifest.yaml"):
                if not (directory / name).is_file():
                    raise ValueError(f"Missing {directory / name}")
            if directory.name in result:
                raise ValueError(f"Dropdown names must be unique: {directory.name}")
            result[directory.name] = directory
    if not result:
        raise ValueError("No service folders found")
    return result


def sync(check=False):
    services = inventory()
    updates = {}
    for kind, workflow in WORKFLOWS.items():
        names = [name for name, folder in services.items() if folder.parent.name.lower() == kind]
        if not names:
            raise ValueError(f"No {kind.upper()} service folders found")
        options = "".join("          - " + name + "\n" for name in names)
        current = workflow.read_text()
        updated, count = re.subn(
            r"(?<=        # BEGIN SERVICE FOLDERS\n).*?(?=        # END SERVICE FOLDERS)",
            options,
            current,
            flags=re.S,
        )
        if count != 1:
            raise ValueError(f"Missing selector markers in {workflow}")
        if updated != current:
            updates[workflow] = updated
    if check and updates:
        raise ValueError("Refresh the dropdowns: python3 scripts/folders.py")
    for workflow, content in updates.items():
        workflow.write_text(content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    sync(parser.parse_args().check)
