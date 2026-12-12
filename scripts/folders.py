"""Discover service folders and synchronize deployment selector lists."""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("llm", "mcp", "a2a")
WORKFLOW = ROOT / ".github/workflows/ai-services.yml"
ISSUE_FORM = ROOT / ".github/ISSUE_TEMPLATE/ai-service-deployment.yml"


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


def select_service(family, name):
    if family not in KINDS:
        raise ValueError(f"Unknown AI deployment type: {family}")
    folder = inventory().get(name)
    if folder is None:
        raise ValueError(f"Unknown service folder: {name}")
    actual_family = folder.parent.name.lower()
    if actual_family != family:
        raise ValueError(
            f"Selected folder {name!r} belongs to {actual_family.upper()}, not {family.upper()}"
        )
    return folder


def sync(check=False):
    options = "".join("          - " + name + "\n" for name in inventory())
    pattern = r"(?<=        # BEGIN SERVICE FOLDERS\n).*?(?=        # END SERVICE FOLDERS)"
    for selector in (WORKFLOW, ISSUE_FORM):
        current = selector.read_text()
        updated, count = re.subn(pattern, options, current, flags=re.S)
        if count != 1:
            raise ValueError(f"Missing service folder selector markers in {selector}")
        if check and updated != current:
            raise ValueError("Refresh deployment selectors: python3 scripts/folders.py")
        if updated != current:
            selector.write_text(updated)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    sync(parser.parse_args().check)
