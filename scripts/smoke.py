#!/usr/bin/env python3
"""Bounded contract checks after a deployment; no MCP tools or A2A tasks run."""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import ssl
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
import warnings

import yaml
from openapi_schema_validator import OAS30Validator, OAS31Validator
with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    from jsonschema import RefResolver


MAX_RESPONSE_BYTES = 1024 * 1024
REQUEST_TIMEOUT = 10
RESPONSE_DEADLINE = 20
GET_ATTEMPTS = 3
GET_RETRY_DELAY = 2


class SmokeError(RuntimeError):
    """A safe, payload-free explanation of a failed smoke check."""


class TransportError(SmokeError):
    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        # Authorization must never be forwarded to a redirect target.
        return None


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeError(message)


def origin(url: str) -> tuple[str, str, int]:
    try:
        parsed = urlsplit(url)
        require(parsed.scheme == "https" and bool(parsed.hostname), "Smoke URLs must use HTTPS")
        require(parsed.username is None and parsed.password is None,
                "Smoke URLs cannot contain credentials")
        require(not parsed.fragment and not parsed.query, "Smoke URLs cannot contain query or fragment")
        return parsed.scheme, parsed.hostname.lower(), parsed.port or 443
    except (ValueError, TypeError, AttributeError):
        raise SmokeError("Invalid smoke URL") from None


def endpoint(base_url: str, path: str) -> str:
    origin(base_url)
    require(isinstance(path, str) and path.startswith("/") and not path.startswith("//"),
            "Smoke endpoint must be an absolute path")
    url = base_url.rstrip("/") + path
    require(origin(url) == origin(base_url), "Smoke endpoint changed the gateway origin")
    return url


def load_contract(bundle: Path, relative_path: str) -> dict[str, Any]:
    path = (bundle / relative_path).resolve()
    require(path.is_relative_to(bundle.resolve()), "Contract path escapes the release bundle")
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        raise SmokeError("Could not read the bundled contract") from None
    require(isinstance(document, dict), "Contract must be an object")
    return document


def reject_remote_refs(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "$ref":
                require(isinstance(item, str) and item.startswith("#/"),
                        "Smoke contracts must bundle all schema references locally")
            reject_remote_refs(item)
    elif isinstance(value, list):
        for item in value:
            reject_remote_refs(item)


def validate_openapi_response(document: dict[str, Any], path: str,
                              method: str, payload: Any) -> None:
    reject_remote_refs(document)
    try:
        schema = document["paths"][path][method]["responses"]["200"]["content"]["application/json"]["schema"]
        validator_type = OAS31Validator if str(document.get("openapi", "")).startswith("3.1.") else OAS30Validator
        resolver = RefResolver.from_schema(document)
        validator = validator_type(schema, resolver=resolver)
        # Validation messages include payloads; deliberately return only a fixed message.
        require(not any(validator.iter_errors(payload)), "Response does not match its OpenAPI contract")
    except (KeyError, TypeError):
        raise SmokeError("Contract must define a JSON response schema for status 200") from None
    except SmokeError:
        raise
    except Exception:
        raise SmokeError("Could not evaluate the bundled OpenAPI response schema") from None


def decode_json(raw: bytes) -> Any:
    require(len(raw) <= MAX_RESPONSE_BYTES, "Smoke response exceeded its size limit")
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SmokeError("Gateway returned invalid JSON") from None


def rpc_result(message: Any, expected_id: int) -> dict[str, Any] | None:
    require(isinstance(message, dict), "MCP response must be a JSON-RPC object")
    require(message.get("jsonrpc") == "2.0", "MCP response must use JSON-RPC 2.0")
    if message.get("id") != expected_id:
        return None  # Ignore notifications and progress for other requests.
    require("error" not in message, "MCP returned a JSON-RPC error")
    result = message.get("result")
    require(isinstance(result, dict), "MCP response did not contain a result object")
    return result


def sse_result(raw: bytes, expected_id: int) -> dict[str, Any] | None:
    """Parse complete SSE events; an unfinished final event stays buffered."""
    require(len(raw) <= MAX_RESPONSE_BYTES, "Smoke response exceeded its size limit")
    normalized = raw.replace(b"\r\n", b"\n")
    for event in normalized.split(b"\n\n")[:-1]:
        data = b"\n".join(line[5:].lstrip(b" ") for line in event.split(b"\n")
                          if line.startswith(b"data:"))
        if not data:
            continue
        result = rpc_result(decode_json(data), expected_id)
        if result is not None:
            return result
    return None


def decode_rpc(raw: bytes, content_type: str, expected_id: int) -> dict[str, Any]:
    if content_type == "text/event-stream":
        result = sse_result(raw, expected_id)
    else:
        require(content_type == "application/json", "MCP returned an unsupported content type")
        result = rpc_result(decode_json(raw), expected_id)
    require(result is not None, "MCP did not return the requested JSON-RPC result")
    return result


def request_json(url: str, token: str, *, method: str = "GET", body: Any = None,
                 headers: dict[str, str] | None = None, rpc_id: int | None = None,
                 notification: bool = False) -> tuple[Any, dict[str, str]]:
    origin(url)
    require(bool(token) and "\r" not in token and "\n" not in token,
            "SMOKE_BEARER_TOKEN is required")
    request_headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    request_headers.update(headers or {})
    encoded = None
    if body is not None:
        encoded = json.dumps(body, separators=(",", ":")).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    opener = build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))
    request = Request(url, data=encoded, method=method, headers=request_headers)
    try:
        with opener.open(request, timeout=REQUEST_TIMEOUT) as response:
            accepted = (200, 202, 204) if notification else (200,)
            require(response.status in accepted, "Gateway returned an unexpected success status")
            response_headers = {key.lower(): value for key, value in response.headers.items()}
            if notification:
                return None, response_headers
            content_type = response.headers.get_content_type()
            require(content_type in ("application/json", "text/event-stream")
                    or (rpc_id is None and content_type.endswith("+json")),
                    "Gateway returned an unsupported content type")
            raw = bytearray()
            deadline = time.monotonic() + RESPONSE_DEADLINE
            while True:
                require(time.monotonic() < deadline, "Smoke response exceeded its time limit")
                chunk = response.read1(min(8192, MAX_RESPONSE_BYTES + 1 - len(raw)))
                if not chunk:
                    break
                raw.extend(chunk)
                require(len(raw) <= MAX_RESPONSE_BYTES, "Smoke response exceeded its size limit")
                if rpc_id is not None and content_type == "text/event-stream":
                    result = sse_result(bytes(raw), rpc_id)
                    if result is not None:
                        return result, response_headers
            result = decode_rpc(bytes(raw), content_type, rpc_id) if rpc_id is not None else decode_json(bytes(raw))
            return result, response_headers
    except HTTPError as error:
        # Neither the URL, body, nor headers are included in error output.
        raise TransportError(f"Gateway smoke request returned HTTP {error.code}",
                             error.code in (404, 408, 429, 500, 502, 503, 504)) from None
    except (URLError, socket.timeout, TimeoutError, ssl.SSLError, OSError):
        raise TransportError("Gateway smoke request failed to connect or timed out", True) from None


def get_json(url: str, token: str) -> Any:
    for attempt in range(GET_ATTEMPTS):
        try:
            return request_json(url, token)[0]
        except TransportError as error:
            if not error.retryable or attempt == GET_ATTEMPTS - 1:
                raise
            time.sleep(GET_RETRY_DELAY)
    raise SmokeError("Gateway GET smoke check failed")


def validate_tools(actual: dict[str, Any], contract: dict[str, Any]) -> None:
    require("nextCursor" not in actual, "MCP tools/list is paginated; extend the smoke check before promotion")
    tools = actual.get("tools")
    expected = contract.get("tools")
    require(isinstance(tools, list) and isinstance(expected, list), "MCP tools/list must contain a tools array")
    require(all(isinstance(tool, dict) and isinstance(tool.get("name"), str) for tool in tools),
            "MCP tool definitions are invalid")
    actual_by_name = {tool["name"]: tool.get("inputSchema") for tool in tools}
    expected_by_name = {tool["name"]: tool["inputSchema"] for tool in expected}
    require(len(actual_by_name) == len(tools), "MCP returned duplicate tool names")
    require(actual_by_name == expected_by_name, "MCP tool names or input schemas differ from the contract")


def validate_agent_card(actual: Any, contract: dict[str, Any], gateway_url: str) -> None:
    require(isinstance(actual, dict), "A2A agent card must be an object")
    for key in ("name", "version", "protocolVersion"):
        require(actual.get(key) == contract.get(key), f"A2A agent card {key} differs from the contract")
    skills = actual.get("skills")
    expected = contract.get("skills")
    require(isinstance(skills, list) and isinstance(expected, list), "A2A agent card must contain skills")
    require(all(isinstance(skill, dict) and isinstance(skill.get("id"), str) for skill in skills),
            "A2A skill definitions are invalid")
    skills_by_id = {skill["id"]: skill for skill in skills}
    require(len(skills_by_id) == len(skills), "A2A agent card contains duplicate skill IDs")
    require(skills_by_id == {skill["id"]: skill for skill in expected},
            "A2A agent skills differ from the contract")
    require(isinstance(actual.get("url"), str), "A2A agent card must contain its gateway URL")
    gateway_origin = origin(gateway_url)
    require(origin(actual["url"]) == gateway_origin, "A2A agent card URL bypasses the gateway")
    interfaces = actual.get("additionalInterfaces", [])
    require(isinstance(interfaces, list), "A2A additionalInterfaces must be an array")
    for interface in interfaces:
        require(isinstance(interface, dict) and isinstance(interface.get("url"), str),
                "A2A additional interface must contain a URL")
        require(origin(interface["url"]) == gateway_origin,
                "A2A additional interface bypasses the gateway")


def smoke(bundle: Path, env: dict[str, Any], catalog: dict[str, Any], kind: str) -> None:
    """Check one small LLM completion, MCP discovery, and the A2A card."""
    token = os.environ.get("SMOKE_BEARER_TOKEN", "")
    require(bool(token), "SMOKE_BEARER_TOKEN is required")
    if kind == "llm":
        llm = catalog["llm"]
        completion, _ = request_json(
            endpoint(env["ai_proxy_url"], llm["path"] + "/chat/completions"), token,
            method="POST", body={"model": llm["name"], "messages": [{"role": "user", "content": "Reply OK."}],
                                 "max_tokens": min(8, catalog["llm"]["max_tokens"]), "stream": False},
        )
        validate_openapi_response(load_contract(bundle, llm["contract"]), "/chat/completions", "post", completion)

    if kind == "mcp":
        mcp = catalog["mcp"]
        contract = load_contract(bundle, mcp["contract"])
        mcp_url = endpoint(env["ai_proxy_url"], mcp["path"])
        headers = {"Accept": "application/json, text/event-stream"}
        initialized, response_headers = request_json(
            mcp_url, token, method="POST", headers=headers, rpc_id=1,
            body={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": contract["protocolVersion"], "capabilities": {},
                "clientInfo": {"name": "onboarding-smoke", "version": "1.0.0"},
            }},
        )
        require(initialized.get("protocolVersion") == contract["protocolVersion"],
                "MCP protocol negotiation differs from the contract")
        headers["MCP-Protocol-Version"] = contract["protocolVersion"]
        session_id = response_headers.get("mcp-session-id")
        if session_id:
            require(len(session_id) <= 1024 and all(0x21 <= ord(char) <= 0x7E for char in session_id),
                    "MCP returned an invalid session ID")
            headers["Mcp-Session-Id"] = session_id
        request_json(mcp_url, token, method="POST", headers=headers, notification=True,
                     body={"jsonrpc": "2.0", "method": "notifications/initialized"})
        listed, _ = request_json(mcp_url, token, method="POST", headers=headers, rpc_id=2,
                                 body={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        validate_tools(listed, contract)

    if kind == "a2a":
        agent = catalog["a2a"]
        card = get_json(endpoint(env["ai_proxy_url"], agent["path"] + "/.well-known/agent-card.json"), token)
        validate_agent_card(card, load_contract(bundle, agent["contract"]), env["ai_proxy_url"])
