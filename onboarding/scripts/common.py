"""Small shared helpers; environment data is literal, never executable templates."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit
from uuid import UUID

import yaml

ENVIRONMENTS = ("sandbox", "dev", "test", "preprod", "prod")


class ConfigError(ValueError):
    """Invalid or unsafe onboarding configuration."""


def require(condition, message):
    if not condition:
        raise ConfigError(message)


class UniqueLoader(yaml.SafeLoader):
    pass


def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        require(key not in result, f"Duplicate YAML key: {key}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def read_yaml(path):
    return yaml.load(Path(path).read_text(), Loader=UniqueLoader)


def write_yaml(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(value, sort_keys=False))


def run(*arguments, env=None):
    # Arguments are a list, never interpolated into a shell. Never pass tokens here.
    subprocess.run([str(arg) for arg in arguments], check=True,
                   env={**os.environ, "KONGCTL_NO_TELEMETRY": "true", **(env or {})})


def https_url(value):
    require(isinstance(value, str), "Expected an HTTPS URL")
    url = urlsplit(value)
    require(url.scheme == "https" and bool(url.hostname) and not url.username
            and not url.password and not url.query and not url.fragment,
            f"Expected an HTTPS URL without credentials, query, or fragment: {value}")
    return url


def validate_environments(environments):
    require(set(environments) == set(ENVIRONMENTS), "All five environment files are required")
    all_ids, all_names, all_namespaces = set(), set(), set()
    proxy_environments = {}
    for name, env in environments.items():
        require(env["name"] == name, f"Environment identity mismatch: {name}")
        require(type(env["deployment_enabled"]) is bool, "deployment_enabled must be boolean")
        require(env["region"] in ("us", "eu", "au", "me", "in", "sg"), "Unsupported Konnect region")
        version = re.fullmatch(r"(\d+)\.(\d+)", str(env["ai_runtime_minor"]))
        require(version is not None and tuple(map(int, version.groups())) >= (2, 3),
                "AI Gateway runtime must be 2.3 or later, expressed as major.minor")
        gateway_id = env.get("ai_gateway_id")
        try:
            valid_id = isinstance(gateway_id, str) and str(UUID(gateway_id)) == gateway_id
        except ValueError:
            valid_id = False
        require(valid_id, f"onboarding/environments/{name}.yaml: ai_gateway_id must be a lowercase "
                "gateway UUID with hyphens (8-4-4-4-12 hexadecimal characters)")
        require(gateway_id not in all_ids, "Each environment's AI Gateway must be isolated")
        all_ids.add(gateway_id)
        require(env["ai_gateway_name"] not in all_names, "AI Gateway names must be distinct")
        all_names.add(env["ai_gateway_name"])
        require(env["namespace"] == f"onboarding-{name}", "Namespace must match the environment")
        require(env["namespace"] not in all_namespaces, "Namespaces must be unique")
        all_namespaces.add(env["namespace"])
        url = https_url(env["ai_proxy_url"])
        require(url.path in ("", "/"), "Proxy URLs must be origins without path prefixes")
        origin = (url.hostname, url.port or 443)
        require(proxy_environments.get(origin, name) == name,
                "Gateway proxy origins cannot be shared across environments")
        proxy_environments[origin] = name
        upstreams = [env[key] for key in ("llm_upstream_url", "mcp_upstream_url", "a2a_upstream_url")]
        hosts = {https_url(value).hostname for value in upstreams}
        require(hosts == set(env["allowed_upstream_hosts"]),
                f"{name}: upstream host allowlist must exactly match configured backends")
        require(bool(env["auth_strategy_name"]) and bool(env["model_provider_name"]),
                "Existing AI authentication strategy and provider names are required")
        if name == "sandbox":
            require(type(env["sandbox"]["mocks_only"]) is bool, "sandbox.mocks_only must be boolean")
        if name == "sandbox" and env["sandbox"]["mocks_only"]:
            suffix = env["sandbox"]["upstream_dns_suffix"]
            require(isinstance(suffix, str) and "." in suffix and not suffix.startswith("."),
                    "Use a dedicated sandbox DNS suffix")
            require(all(host.endswith("." + suffix) for host in hosts),
                    "Sandbox upstreams must all be under its dedicated DNS suffix")
            require(env["model_name"] == "mock-chat", "Sandbox must use the mock-chat model")
        if env["deployment_enabled"]:
            validate_live_values(env)
    # A sandbox backend must not also appear in another environment.
    sandbox_hosts = set(environments["sandbox"]["allowed_upstream_hosts"])
    for name in ENVIRONMENTS[1:] if environments["sandbox"]["sandbox"]["mocks_only"] else ():
        require(not sandbox_hosts.intersection(environments[name]["allowed_upstream_hosts"]),
                "Sandbox backends cannot be shared with promotion environments")


def validate_live_values(env):
    text = json.dumps(env)
    require(".invalid" not in text and "REPLACE" not in text,
            f"{env['name']}: replace all placeholder hosts before enabling live operations")
    require(not env["ai_gateway_id"].startswith("00000000-"), "Replace the sample AI Gateway UUID")


def validate_catalog(catalog):
    require(set(catalog) == {"llm", "mcp", "a2a"}, "Catalog must contain only LLM, MCP, and A2A onboarding")
    names = [catalog[k]["name"] for k in ("llm", "mcp", "a2a")]
    require(len(names) == len(set(names)), "AI resource names must be unique")
    for item in catalog.values():
        require(bool(re.fullmatch(r"[a-z][a-z0-9-]*", item["name"])), "Use lowercase resource names")
        path = Path(item["contract"])
        require(not path.is_absolute() and ".." not in path.parts and path.parts[0] == "contracts",
                "Contract paths must stay inside contracts/")
    paths = [catalog[k]["path"] for k in ("llm", "mcp", "a2a")]
    require(all(re.fullmatch(r"/[a-z0-9/-]+", path) and not path.endswith("/") for path in paths),
            "AI route prefixes must be simple absolute paths")
    require(all(not a.startswith(b + "/") and not b.startswith(a + "/") and a != b for i, a in enumerate(paths)
                for b in paths[i + 1:]), "AI route prefixes must not overlap")
    require(1 <= catalog["llm"]["max_tokens"] <= 128, "Example LLM output budget must be 1–128 tokens")
