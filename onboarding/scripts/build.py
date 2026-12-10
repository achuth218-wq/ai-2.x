#!/usr/bin/env python3
"""Validate source contracts and build all environment states once, offline."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator
from openapi_spec_validator import validate as validate_openapi

from ai_config import render_ai, validate_ai
from common import (ENVIRONMENTS, read_yaml, require,
                    validate_catalog, validate_environments, write_yaml)
from promotion import seal_bundle

SOURCE = Path(__file__).resolve().parents[1]


def walk(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key, child
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def validate_contracts(source, catalog):
    llm = read_yaml(source / catalog["llm"]["contract"])
    for key, value in walk(llm):
        require(key != "$ref" or value.startswith("#/"), "Bundle contracts must use local $refs")
        require(not key.startswith("x-kong-") or key == "x-kong-name",
                "Keep Gateway policy configuration outside the public API contract")
    validate_openapi(llm)
    operation_ids = []
    for path, operations in llm["paths"].items():
        require(path.startswith("/"), "OpenAPI paths must be absolute")
        require("servers" not in operations, "Use a single root server in the example contract")
        for method, operation in operations.items():
            if method in ("get", "post", "put", "patch", "delete", "options", "head", "trace"):
                require("servers" not in operation, "Operation-level servers are not supported")
                require(bool(operation.get("operationId")), "Every operation needs a stable operationId")
                operation_ids.append(operation["operationId"])
    require(len(operation_ids) == len(set(operation_ids)), "operationId values must be unique")
    require(len(llm.get("servers", [])) == 1, "Use one root server; overlays select its target")
    require(urlsplit(llm["servers"][0]["url"]).path == catalog["llm"]["path"], "LLM contract route mismatch")
    request = llm["paths"]["/chat/completions"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    require(request["properties"]["model"]["enum"] == [catalog["llm"]["name"]], "LLM contract model mismatch")
    require(request["properties"]["max_tokens"]["maximum"] == catalog["llm"]["max_tokens"], "LLM token budget mismatch")
    tools = json.loads((source / catalog["mcp"]["contract"]).read_text())
    require(tools["protocolVersion"] == "2025-06-18" and bool(tools["tools"]), "MCP contract must name its protocol and tools")
    names = [tool["name"] for tool in tools["tools"]]
    require(len(names) == len(set(names)), "MCP tool names must be unique")
    for tool in tools["tools"]:
        Draft202012Validator.check_schema(tool["inputSchema"])
    card = json.loads((source / catalog["a2a"]["contract"]).read_text())
    require(card["protocolVersion"] == "0.3.0" and bool(card["skills"]), "A2A contract requires protocol 0.3.0 and skills")
    require(urlsplit(card["url"]).path == catalog["a2a"]["path"], "A2A contract route mismatch")
    require(len({skill["id"] for skill in card["skills"]}) == len(card["skills"]), "A2A skill IDs must be unique")


def build(source, output, source_sha):
    require(not output.exists(), "Output must be a new directory to prevent stale artifact files")
    catalog = read_yaml(source / "catalog.yaml")
    validate_catalog(catalog)
    environments = {name: read_yaml(source / "environments" / f"{name}.yaml") for name in ENVIRONMENTS}
    validate_environments(environments)
    validate_contracts(source, catalog)
    output.mkdir(parents=True)
    shutil.copytree(source / "contracts", output / "contracts")
    shutil.copytree(source / "environments", output / "environments")
    shutil.copyfile(source / "catalog.yaml", output / "catalog.yaml")
    for name, env in environments.items():
        target = output / "rendered" / name
        write_yaml(target / "ai.yaml", render_ai(env, catalog))
        validate_ai(target / "ai.yaml")
    seal_bundle(output, source_sha)
    print(f"Built one verified bundle for {', '.join(ENVIRONMENTS)}: {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-sha", required=True)
    args = parser.parse_args()
    try:
        build(args.source, args.output, args.source_sha)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        print(f"Build failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
