"""Render native entities using the AI Gateway 2.3 baseline schema.

The gateway, upstream model provider, and inbound OIDC strategy are provisioned
by the platform team. This module manages only models, MCP endpoints, and agents.
These baseline fields also work with later compatible AI Gateway releases; the
platform owns runtime upgrades. No version-specific feature is enabled here.
"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import subprocess
import tempfile
from uuid import UUID

from jsonschema import Draft202012Validator

from common import read_yaml, require


RESOURCE_TYPES = (
    "ai_gateway_models", "ai_gateway_mcp_servers", "ai_gateway_agents",
)


def render_ai(env: dict, catalog: dict) -> dict:
    """Create a plain YAML document; existing names never contain credentials."""
    gateway_ref = "existing-ai-gateway"

    def identity(item):
        return {
            "ref": "onboarding-" + item["name"],
            "ai_gateway": gateway_ref,
            "name": "onboarding-" + item["name"],
            "display_name": "Onboarding " + item["name"],
            "enabled": True,
            "labels": {"environment": env["name"], "application": "onboarding"},
            "access": {"auth_strategies": [env["auth_strategy_name"]]},
        }

    def route(item):
        return {
            "paths": [item["path"]], "protocols": ["https"],
            "strip_path": True, "preserve_host": False,
        }

    llm, mcp, a2a = (catalog[k] for k in ("llm", "mcp", "a2a"))
    model = {
        **identity(llm),
        "type": "model",
        "formats": [{"type": "openai"}],
        "capabilities": ["generate"],
        "config": {
            "route": {**route(llm), "model": {
                "body_param": "model", "values": [llm["name"]],
            }},
            "logging": {"payloads": False},
            "max_request_body_size": 1048576,
        },
        "targets": [{
            "name": env["model_name"],
            "provider": env["model_provider_name"],
            "allow_auth_override": False,
            "config": {
                "type": "openai", "upstream_url": env["llm_upstream_url"],
                "max_tokens": llm["max_tokens"],
            },
        }],
    }
    mcp_server = {
        **identity(mcp),
        # This mode accepts inbound MCP requests and can enforce an auth strategy.
        # upstream-server is instead a source for an aggregating listener.
        "type": "passthrough-listener",
        "access": {
            "auth_strategies": [env["auth_strategy_name"]],
            "acl_attribute_type": "oauth_access_token",
            # Kong expects a jq expression, not a bare claim name.
            "access_token_claim_field": ".scope",
        },
        "config": {
            "url": env["mcp_upstream_url"], "route": route(mcp),
            "logging": {"payloads": False}, "max_request_body_size": 1048576,
        },
    }
    agent = {
        **identity(a2a),
        "type": "a2a",
        "config": {
            "url": env["a2a_upstream_url"], "route": route(a2a),
            "logging": {"payloads": False}, "max_request_body_size": 1048576,
        },
    }
    return {
        "_defaults": {"kongctl": {"namespace": env["namespace"]}},
        # Exact ID avoids name ambiguity. Preflight separately verifies its name.
        "ai_gateways": [{"ref": gateway_ref, "_external": {"id": env["ai_gateway_id"]}}],
        "ai_gateway_models": [model],
        "ai_gateway_mcp_servers": [mcp_server],
        "ai_gateway_agents": [agent],
    }


@lru_cache(maxsize=None)
def resource_schema(resource_type: str) -> dict:
    """Use the installed, pinned kongctl schema without credentials or API calls."""
    with tempfile.TemporaryDirectory(prefix="onboarding-schema-") as directory:
        result = subprocess.run(
            ["kongctl", "--no-telemetry", "--log-file", str(Path(directory) / "kongctl.log"),
             "explain", resource_type, "--output", "json"],
            check=True, capture_output=True, text=True,
        )
    return json.loads(result.stdout)


def validate_ai(path: Path) -> None:
    """Validate payload schemas offline; live plan checks remote references later.

    `explain` describes managed payloads, not the entire YAML loader document.
    The small external-parent/defaults envelope is therefore checked explicitly.
    """
    document = read_yaml(path)
    require(set(document) == {"_defaults", "ai_gateways", *RESOURCE_TYPES},
            "Only the three onboarding AI resource types may be managed")
    defaults = document["_defaults"]
    require(set(defaults) == {"kongctl"} and set(defaults["kongctl"]) == {"namespace"},
            "AI defaults must contain only the ownership namespace")
    require(bool(defaults["kongctl"]["namespace"]), "An explicit namespace is required")
    require(len(document["ai_gateways"]) == 1, "Exactly one external AI Gateway is required")
    gateway = document["ai_gateways"][0]
    require(set(gateway) == {"ref", "_external"} and set(gateway["_external"]) == {"id"},
            "The platform AI Gateway must be referenced by its exact external ID")
    require(str(UUID(gateway["_external"]["id"])) == gateway["_external"]["id"],
            "The AI Gateway ID must be a canonical UUID")
    refs = {gateway["ref"]}
    for resource_type in RESOURCE_TYPES:
        validator = Draft202012Validator(resource_schema(resource_type))
        require(bool(document[resource_type]), f"Missing {resource_type}")
        for resource in document[resource_type]:
            errors = sorted(validator.iter_errors(resource), key=lambda e: str(e.path))
            require(not errors, f"{resource_type}: {errors[0].message if errors else ''}")
            require(resource["ai_gateway"] == gateway["ref"], "AI resource has the wrong parent")
            require(resource["ref"] not in refs, "AI resource refs must be unique")
            refs.add(resource["ref"])
            require(len(resource.get("access", {}).get("auth_strategies", [])) == 1,
                    "Every AI endpoint must reference its existing OIDC auth strategy")
