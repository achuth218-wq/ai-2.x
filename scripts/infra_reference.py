#!/usr/bin/env python3
"""Read one Konnect gateway and ask Terraform to verify its non-secret reference."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "onboarding/scripts"))
from common import ENVIRONMENTS, read_yaml, validate_environments, require
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.error import HTTPError, URLError


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("environment", choices=ENVIRONMENTS)
    args = parser.parse_args()
    configs = {name: read_yaml(ROOT / "onboarding/environments" / f"{name}.yaml") for name in ENVIRONMENTS}
    validate_environments(configs)
    env = configs[args.environment]
    gateway_id = os.environ["EXPECTED_AI_GATEWAY_ID"]
    require(gateway_id == env["ai_gateway_id"] and env["namespace"] == os.environ["EXPECTED_NAMESPACE"],
            "The selected environment must match the independent gateway ID and namespace.")
    require(not gateway_id.startswith("00000000-"), "Replace the sample UUID before reference verification.")
    url = f"https://{env['region']}.api.konghq.com/v1/ai-gateways/{gateway_id}"
    request = Request(url, headers={"Authorization": "Bearer " + os.environ["KONNECT_TOKEN"]})
    with build_opener(NoRedirect()).open(request, timeout=30) as response:
        live = json.load(response)
    values = {
        "target": {"environment": args.environment, "region": env["region"], "gateway_id": gateway_id,
                   "gateway_name": env["ai_gateway_name"], "namespace": env["namespace"]},
        "observed": {"id": live["id"], "name": live["name"], "min_runtime_version": live.get("min_runtime_version")},
        "expected_gateway_id": gateway_id,
        "expected_namespace": os.environ["EXPECTED_NAMESPACE"],
    }
    # The Terraform process receives only public fields. The management token stays in Python.
    child_env = {key: value for key, value in os.environ.items() if key != "KONNECT_TOKEN"}
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "reference.tfvars.json"
        path.write_text(json.dumps(values), encoding="utf-8")
        for command in (["init", "-backend=false", "-input=false"], ["validate"],
                        ["plan", "-input=false", "-lock=false", "-var-file=" + str(path)]):
            subprocess.run(["terraform", *command], cwd=ROOT / "terraform", env=child_env, check=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, HTTPError, URLError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Reference check failed ({type(exc).__name__}). Check the target binding, token and API connectivity.")
