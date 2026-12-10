#!/usr/bin/env python3
"""Seal release files and verify GitHub provenance before environment promotion.

Only the standard library is required. This module never deploys resources or
downloads artifacts. A workflow first verifies the producing run, downloads its
named artifact, and then verifies the artifact's manifest or deployment receipt.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ENVIRONMENTS = ("sandbox", "dev", "test", "preprod", "prod")
MANIFEST_NAME = "manifest.json"
SHA_RE = re.compile(r"[0-9a-f]{40}\Z")
DIGEST_RE = re.compile(r"[0-9a-f]{64}\Z")
REPOSITORY_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")


class PromotionError(ValueError):
    """A release or its provenance failed a required check."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise PromotionError(message)


def positive_id(value: Any, label: str) -> str:
    require(isinstance(value, (str, int)) and not isinstance(value, bool),
            f"{label} must be a positive integer")
    text = str(value)
    require(bool(re.fullmatch(r"[1-9][0-9]*", text)),
            f"{label} must be a positive integer")
    return text


def validate_sha(value: Any) -> str:
    require(isinstance(value, str) and bool(SHA_RE.fullmatch(value)),
            "source_sha must be a full, lowercase 40-character Git commit SHA")
    return value


def validate_repository(value: Any) -> str:
    require(isinstance(value, str) and bool(REPOSITORY_RE.fullmatch(value)),
            "Repository must have the form owner/repository")
    return value


def no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path: Path) -> dict[str, Any]:
    require(not path.is_symlink(), f"Symbolic links are not allowed: {path}")
    with path.open(encoding="utf-8") as stream:
        value = json.load(stream, object_pairs_hook=no_duplicate_keys)
    require(isinstance(value, dict), f"Expected a JSON object: {path}")
    return value


def write_json(path: Path, value: dict[str, Any]) -> None:
    require(not path.is_symlink(), f"Refusing to replace symbolic link: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_member(name: Any) -> str:
    require(isinstance(name, str) and bool(name), "Invalid manifest file name")
    path = PurePosixPath(name)
    require(not path.is_absolute() and str(path) == name,
            f"Manifest path is not canonical and relative: {name}")
    require(all(part not in (".", "..") for part in path.parts),
            f"Manifest path escapes the bundle: {name}")
    require("\\" not in name and "\x00" not in name,
            f"Invalid manifest path: {name}")
    require(name != MANIFEST_NAME, "A manifest cannot hash itself")
    return name


def bundle_files(bundle: Path) -> dict[str, str]:
    require(bundle.is_dir() and not bundle.is_symlink(),
            "Bundle must be an existing directory, not a symbolic link")
    files: dict[str, str] = {}
    for path in sorted(bundle.rglob("*")):
        mode = path.lstat().st_mode
        require(not stat.S_ISLNK(mode), f"Symbolic links are not allowed: {path}")
        if stat.S_ISDIR(mode):
            continue
        require(stat.S_ISREG(mode), f"Only regular files are allowed: {path}")
        relative = path.relative_to(bundle).as_posix()
        if relative == MANIFEST_NAME:
            continue
        files[validate_member(relative)] = sha256(path)
    require(bool(files), "Cannot promote an empty bundle")
    return files


def seal_bundle(bundle: Path, source_sha: str) -> dict[str, Any]:
    manifest = {
        "schema_version": 1,
        "source_sha": validate_sha(source_sha),
        "files": bundle_files(bundle),
    }
    write_json(bundle / MANIFEST_NAME, manifest)
    return manifest


def verify_bundle(bundle: Path, source_sha: str | None = None) -> dict[str, Any]:
    manifest = read_json(bundle / MANIFEST_NAME)
    require(set(manifest) == {"schema_version", "source_sha", "files"},
            "Unexpected manifest fields")
    require(type(manifest["schema_version"]) is int and manifest["schema_version"] == 1,
            "Unsupported manifest schema_version")
    validate_sha(manifest["source_sha"])
    if source_sha is not None:
        require(manifest["source_sha"] == validate_sha(source_sha),
                "Bundle source SHA differs from its verified release run")
    expected = manifest["files"]
    require(isinstance(expected, dict) and bool(expected), "Manifest files must be a nonempty object")
    for name, digest in expected.items():
        validate_member(name)
        require(isinstance(digest, str) and bool(DIGEST_RE.fullmatch(digest)),
                f"Invalid SHA-256 digest for {name}")
    actual = bundle_files(bundle)
    require(set(expected) == set(actual), "Bundle file membership differs from its manifest")
    for name, digest in actual.items():
        require(expected[name] == digest, f"Bundle file was modified: {name}")
    return manifest


def manifest_summary(bundle: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_sha": manifest["source_sha"],
        "manifest_sha256": sha256(bundle / MANIFEST_NAME),
        "file_count": len(manifest["files"]),
    }


def check_run(run: dict[str, Any], repository: dict[str, Any], *,
              run_id: str, workflow: str) -> dict[str, Any]:
    """Validate API responses without trusting the artifact's own assertions."""
    run_id = positive_id(run_id, "run_id")
    require(bool(re.fullmatch(r"[A-Za-z0-9_.-]+\.ya?ml", workflow)),
            "Workflow must be a YAML filename without directory components")
    full_name = validate_repository(repository.get("full_name"))
    repository_id = positive_id(repository.get("id"), "repository.id")
    require(positive_id(run.get("id"), "run.id") == run_id, "Unexpected workflow run ID")
    require(run.get("status") == "completed" and run.get("conclusion") == "success",
            "Producing workflow run must have completed successfully")
    require(run.get("event") in ("push", "workflow_dispatch"),
            "Only push or workflow_dispatch runs can produce promotion artifacts")
    require(run.get("head_branch") == "main", "Producing workflow must run from main")
    expected_path = f".github/workflows/{workflow}"
    require(run.get("path") == expected_path, "Artifact was produced by an unexpected workflow")
    for field in ("repository", "head_repository"):
        candidate = run.get(field)
        require(isinstance(candidate, dict), f"Missing workflow {field}")
        require(str(candidate.get("id")) == repository_id
                and candidate.get("full_name", "").lower() == full_name.lower(),
                "Workflow repository does not match the current repository")
    return {
        "run_id": run_id,
        "run_attempt": positive_id(run.get("run_attempt"), "run_attempt"),
        "source_sha": validate_sha(run.get("head_sha")),
        "repository": full_name,
        "repository_id": repository_id,
        "workflow": expected_path,
        "event": run["event"],
        "status": "success",
    }


def github_get(path: str) -> dict[str, Any]:
    base_url = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    require(base_url == "https://api.github.com",
            "This template supports GitHub.com; explicitly adapt the API host for GitHub Enterprise")
    token = os.environ.get("GH_TOKEN", "")
    require(bool(token), "GH_TOKEN is required to verify workflow provenance")
    request = Request(
        base_url + path,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "konnect-onboarding-promotion",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            value = json.load(response, object_pairs_hook=no_duplicate_keys)
    except HTTPError as error:
        raise PromotionError(f"GitHub API provenance check failed (HTTP {error.code})") from None
    except URLError:
        raise PromotionError("Could not reach GitHub API for provenance verification") from None
    require(isinstance(value, dict), "GitHub API returned an unexpected response")
    return value


def verify_run(run_id: str, workflow: str) -> dict[str, Any]:
    run_id = positive_id(run_id, "run_id")
    repository_name = validate_repository(os.environ.get("GITHUB_REPOSITORY"))
    repository = github_get(f"/repos/{repository_name}")
    require(repository.get("full_name", "").lower() == repository_name.lower(),
            "GitHub repository response does not match GITHUB_REPOSITORY")
    run = github_get(f"/repos/{repository_name}/actions/runs/{run_id}")
    return check_run(run, repository, run_id=run_id, workflow=workflow)


def make_receipt(bundle: Path, environment: str, release_run_id: str, *,
                 run_id: str, run_attempt: str, repository: str) -> dict[str, Any]:
    require(environment in ENVIRONMENTS, "Unknown deployment environment")
    manifest = verify_bundle(bundle)
    return {
        "schema_version": 1,
        "status": "success",
        "operation": "deploy",
        "environment": environment,
        "release_run_id": positive_id(release_run_id, "release_run_id"),
        "source_sha": manifest["source_sha"],
        "manifest_sha256": sha256(bundle / MANIFEST_NAME),
        "run_id": positive_id(run_id, "run_id"),
        "run_attempt": positive_id(run_attempt, "run_attempt"),
        "repository": validate_repository(repository),
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }


def verify_receipt(bundle: Path, receipt: dict[str, Any], environment: str,
                   release_run_id: str, run_metadata: dict[str, Any] | None = None) -> None:
    require(environment in ENVIRONMENTS, "Unknown predecessor environment")
    manifest = verify_bundle(bundle)
    require(type(receipt.get("schema_version")) is int and receipt["schema_version"] == 1,
            "Unsupported receipt schema_version")
    require(receipt.get("status") == "success" and receipt.get("operation") == "deploy",
            "A successful deployment receipt is required; plans cannot be promoted")
    require(receipt.get("environment") == environment, "Receipt belongs to the wrong environment")
    require(receipt.get("source_sha") == manifest["source_sha"], "Receipt source SHA does not match")
    require(receipt.get("manifest_sha256") == sha256(bundle / MANIFEST_NAME),
            "Receipt manifest digest does not match this release")
    require(positive_id(receipt.get("release_run_id"), "receipt.release_run_id")
            == positive_id(release_run_id, "release_run_id"),
            "Receipt belongs to a different release workflow run")
    positive_id(receipt.get("run_id"), "receipt.run_id")
    positive_id(receipt.get("run_attempt"), "receipt.run_attempt")
    validate_repository(receipt.get("repository"))
    if run_metadata is not None:
        require(run_metadata.get("status") == "success", "Predecessor run was not verified successfully")
        for key in ("run_id", "run_attempt", "repository"):
            require(receipt.get(key) == run_metadata.get(key),
                    f"Receipt {key} does not match the verified predecessor run")


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    seal = commands.add_parser("seal", help="Hash every release file and write manifest.json")
    seal.add_argument("--bundle", type=Path, required=True)
    seal.add_argument("--source-sha", required=True)
    verify = commands.add_parser("verify", help="Check exact bundle membership and all hashes")
    verify.add_argument("--bundle", type=Path, required=True)
    verify.add_argument("--source-sha", help="Require the SHA returned by verify-run")
    run = commands.add_parser("verify-run", help="Verify a successful main-branch GitHub workflow run")
    run.add_argument("--run-id", required=True)
    run.add_argument("--workflow", required=True, help="Expected workflow YAML filename")
    run.add_argument("--output", type=Path, required=True)
    receipt = commands.add_parser("receipt", help="Record success AFTER deployment and smoke checks")
    receipt.add_argument("--bundle", type=Path, required=True)
    receipt.add_argument("--environment", choices=ENVIRONMENTS, required=True)
    receipt.add_argument("--release-run-id", required=True)
    receipt.add_argument("--output", type=Path, required=True)
    check = commands.add_parser("verify-receipt", help="Require a successful predecessor deployment of this release")
    check.add_argument("--bundle", type=Path, required=True)
    check.add_argument("--receipt", type=Path, required=True)
    check.add_argument("--environment", choices=ENVIRONMENTS, required=True)
    check.add_argument("--release-run-id", required=True)
    check.add_argument("--run-metadata", type=Path, help="Output of predecessor verify-run")
    return cli


def main() -> int:
    args = parser().parse_args()
    try:
        if args.command == "seal":
            result = manifest_summary(args.bundle, seal_bundle(args.bundle, args.source_sha))
        elif args.command == "verify":
            result = manifest_summary(args.bundle, verify_bundle(args.bundle, args.source_sha))
        elif args.command == "verify-run":
            result = verify_run(args.run_id, args.workflow)
            write_json(args.output, result)
        elif args.command == "receipt":
            result = make_receipt(
                args.bundle, args.environment, args.release_run_id,
                run_id=os.environ.get("GITHUB_RUN_ID", ""),
                run_attempt=os.environ.get("GITHUB_RUN_ATTEMPT", ""),
                repository=os.environ.get("GITHUB_REPOSITORY", ""),
            )
            write_json(args.output, result)
        else:
            metadata = read_json(args.run_metadata) if args.run_metadata else None
            verify_receipt(args.bundle, read_json(args.receipt), args.environment,
                           args.release_run_id, metadata)
            result = {"verified": True, "environment": args.environment}
        print(json.dumps(result, sort_keys=True))
        return 0
    except (PromotionError, OSError, json.JSONDecodeError) as error:
        print(f"Promotion blocked: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
