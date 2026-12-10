#!/usr/bin/env bash
# Install the pinned Konnect AI CLI on GitHub's Ubuntu x64 runner.
set -euo pipefail

ONBOARDING_BIN="${RUNNER_TEMP:-/tmp}/onboarding-tools/bin"
mkdir -p "$ONBOARDING_BIN"
python3 - "$ONBOARDING_BIN" <<'PY'
import hashlib
import io
from pathlib import Path
import sys
import zipfile
from urllib.request import Request, urlopen

VERSION = "1.30.0"
# Official v1.30.0 kongctl_linux_amd64.zip release asset SHA-256.
SHA256 = "ddee60da168dec6c87fa51b9f2b5d0e89fcab26c50fdb9a71d76be9d96ec015d"
URL = f"https://github.com/Kong/kongctl/releases/download/v{VERSION}/kongctl_linux_amd64.zip"
request = Request(URL, headers={"User-Agent": "konnect-ai-onboarding-installer"})
with urlopen(request, timeout=60) as response:
    archive = response.read()
if hashlib.sha256(archive).hexdigest() != SHA256:
    raise SystemExit("kongctl download checksum mismatch")
with zipfile.ZipFile(io.BytesIO(archive)) as package:
    binaries = [item for item in package.infolist()
                if not item.is_dir() and Path(item.filename).name == "kongctl"]
    if len(binaries) != 1:
        raise SystemExit("Expected exactly one kongctl binary")
    binary = Path(sys.argv[1]) / "kongctl"
    binary.write_bytes(package.read(binaries[0]))
    binary.chmod(0o755)
print(f"Installed kongctl {VERSION}; pinned SHA-256 verified.")
PY
if [[ -n "${GITHUB_PATH:-}" ]]; then
  printf '%s\n' "$ONBOARDING_BIN" >> "$GITHUB_PATH"
else
  printf 'Add this directory to PATH: %s\n' "$ONBOARDING_BIN"
fi
