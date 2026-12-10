#!/usr/bin/env python3
"""Preview or deploy an already built bundle to one explicitly bound environment."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from common import (ConfigError, ENVIRONMENTS, read_yaml, require, run,
                    validate_catalog, validate_environments, validate_live_values)
from promotion import verify_bundle, sha256, write_json, read_json
from smoke import SmokeError, smoke


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def konnect_get(base, path, token):
    request = Request(base + path, headers={"Authorization": f"Bearer {token}",
                                          "Accept": "application/json"})
    try:
        with build_opener(NoRedirect).open(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        raise ConfigError(f"Konnect preflight failed (HTTP {error.code})") from None
    except URLError:
        raise ConfigError("Konnect preflight could not reach the management endpoint") from None


def preflight(env, token):
    require(env["deployment_enabled"] is True, f"{env['name']}: live operations are disabled")
    validate_live_values(env)
    require(os.environ.get("EXPECTED_AI_GATEWAY_ID") == env["ai_gateway_id"],
            "EXPECTED_AI_GATEWAY_ID must match the bundle target; set it on the GitHub environment")
    require(os.environ.get("EXPECTED_NAMESPACE") == env["namespace"],
            "EXPECTED_NAMESPACE must match the target namespace")
    require(bool(token), "KONNECT_TOKEN is required")
    base = f"https://{env['region']}.api.konghq.com"
    ai = konnect_get(base, "/v1/ai-gateways/" + env["ai_gateway_id"], token)
    require(ai.get("id") == env["ai_gateway_id"] and ai.get("name") == env["ai_gateway_name"],
            "AI Gateway ID/name binding failed")
    return base, ai.get("config_version")


def approval_binding(bundle, env, version):
    return {
        "manifest_sha256": sha256(bundle / "manifest.json"),
        "environment": env["name"],
        "gateway_id": env["ai_gateway_id"],
        "namespace": env["namespace"],
        "config_version": version,
        "release_run_id": os.environ["RELEASE_RUN_ID"],
        "run_id": os.environ["GITHUB_RUN_ID"],
        "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "pipeline_sha": os.environ["GITHUB_SHA"],
    }


def deploy(bundle, environment, operation, plan_dir=None):
    verify_bundle(bundle)
    environments = {name: read_yaml(bundle / "environments" / f"{name}.yaml") for name in ENVIRONMENTS}
    validate_environments(environments)
    catalog = read_yaml(bundle / "catalog.yaml")
    validate_catalog(catalog)
    env = environments[environment]
    token = os.environ.get("KONNECT_TOKEN", "")
    base, version = preflight(env, token)
    if operation in ("deploy", "execute"):
        require(bool(os.environ.get("SMOKE_BEARER_TOKEN")),
                "SMOKE_BEARER_TOKEN is required before any configuration is changed")
    command_env = {"KONGCTL_DEFAULT_KONNECT_PAT": token,
                   "KONGCTL_NO_TELEMETRY": "true"}
    state = bundle / "rendered" / environment
    def plan_to(plan):
        run("kongctl", "plan", "--mode", "apply", "--filename", state / "ai.yaml",
            "--output-file", plan, "--base-url", base,
            "--require-namespace", os.environ["EXPECTED_NAMESPACE"], env=command_env)
        run("kongctl", "diff", "--plan", plan, "--base-url", base, env=command_env)

    def execute(plan):
        run("kongctl", "apply", "--plan", plan, "--auto-approve", "--base-url", base, env=command_env)

    if operation in ("prepare", "execute"):
        require(plan_dir is not None, "Saved plan directory is required")
        plan = plan_dir / "ai-plan.json"
        metadata = plan_dir / "approval.json"
        expected = approval_binding(bundle, env, version)
        if operation == "prepare":
            plan_dir.mkdir(parents=True, exist_ok=False)
            plan_to(plan)
            write_json(metadata, {**expected, "created": int(time.time()), "plan_sha256": sha256(plan)})
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                output.write(f"approval_hash={sha256(metadata)}\n")
            return
        require(sha256(metadata) == os.environ.get("APPROVAL_HASH"), "Plan metadata digest mismatch")
        saved = read_json(metadata)
        require(all(saved.get(k) == v for k, v in expected.items()), "Plan target, run or live configuration changed")
        require(0 <= time.time() - saved["created"] <= 86400, "Plan expired; start a fresh deployment")
        require(sha256(plan) == saved["plan_sha256"], "Executable plan digest mismatch")
        execute(plan)
    else:
        # Interactive/local preview or execution. CI always uses prepare/execute for writes.
        with tempfile.TemporaryDirectory(prefix="onboarding-plan-") as temporary:
            plan = Path(temporary) / "ai-plan.json"
            plan_to(plan)
            if operation == "plan":
                return
            execute(plan)
    smoke(bundle, env, catalog)
    print(f"Deployment and protocol smoke checks passed for {environment}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--environment", choices=ENVIRONMENTS, required=True)
    parser.add_argument("--operation", choices=("plan", "deploy", "prepare", "execute"), default="plan")
    parser.add_argument("--plan-dir", type=Path)
    args = parser.parse_args()
    try:
        deploy(args.bundle, args.environment, args.operation, args.plan_dir)
    except (ValueError, KeyError, OSError, SmokeError, subprocess.CalledProcessError) as error:
        print(f"Deployment stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
