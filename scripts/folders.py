"""Discover installable service folders and synchronize the Actions choice list."""
import argparse
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/ai-services.yml"
KINDS = ("llm", "mcp", "a2a", "provider")


def inventory():
    result = {}
    for kind in KINDS:
        for directory in sorted((ROOT / kind.upper()).glob("*")):
            if not directory.is_dir():
                continue
            if directory.resolve() != directory or not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", directory.name):
                raise ValueError(f"Invalid service directory: {directory}")
            for name in (("provider.json",) if kind == "provider" else ("service.json", "manifest.yaml")):
                if not (directory / name).is_file():
                    raise ValueError(f"Missing {directory / name}")
            result[directory.relative_to(ROOT).as_posix()] = directory
    if not result:
        raise ValueError("No service folders found")
    return result


def sync(check=False):
    folders = inventory()
    entries = []
    for selector, directory in folders.items():
        family, subfolder = selector.split("/")
        metadata = "provider.json" if family == "PROVIDER" else "service.json"
        name = json.loads((directory / metadata).read_text())["name"]
        entries.append(dict(selector=selector, family=family, subfolder=subfolder, name=name))
    registry = json.dumps({"services": entries}, indent=2) + "\n"
    options = "".join(f'          - "{name}"\n' for name in sorted({d.name for d in folders.values()}))
    current = WORKFLOW.read_text()
    updated, count = re.subn(r"(?<=        # BEGIN SERVICE FOLDERS\n).*?(?=        # END SERVICE FOLDERS)",
                             options, current, flags=re.S)
    if count != 1:
        raise ValueError("Missing selector markers in workflow")
    registry_file = ROOT / "service-registry.json"
    if not registry_file.exists() or registry_file.read_text() != registry:
        if check:
            raise ValueError("Refresh service-registry.json with python3 scripts/folders.py")
        registry_file.write_text(registry)
    if updated != current:
        if check:
            raise ValueError("Refresh the dropdown: python3 scripts/folders.py")
        WORKFLOW.write_text(updated)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--select", nargs=2, metavar=("FAMILY", "SUBFOLDER"))
    args = parser.parse_args()
    if args.select:
        family, subfolder = args.select
        folders = inventory()
        if f"{family}/{subfolder}" not in folders:
            choices = sorted(d.name for d in folders.values() if d.parent.name == family)
            parser.error(f"Unknown pair {family}/{subfolder}. Available in {family}: {', '.join(choices)}")
    else:
        sync(args.check)
