"""Discover installable service folders and synchronize the Actions choice list."""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/ai-services.yml"
KINDS = ("llm", "mcp", "a2a")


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
    options = "".join("          - " + key + "\n" for key in inventory())
    current = WORKFLOW.read_text()
    updated, count = re.subn(r"(?<=        # BEGIN SERVICE FOLDERS\n).*?(?=        # END SERVICE FOLDERS)",
                             options, current, flags=re.S)
    if count != 1:
        raise ValueError("Missing selector markers in workflow")
    if updated != current:
        if check:
            raise ValueError("Refresh the dropdown: python3 scripts/folders.py")
        WORKFLOW.write_text(updated)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    sync(parser.parse_args().check)
