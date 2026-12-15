"""Publish a deployed AI model or provider to a Konnect Developer Portal."""
import argparse
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def require(value, message):
    if not value:
        raise ValueError(message)
    return value


def api(method, url, token, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    request = Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    })
    try:
        with urlopen(request, timeout=30) as response:
            body = response.read()
            return json.loads(body) if body else {}
    except HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"Konnect returned HTTP {error.code} for {method} {url}: {detail}") from error


def portal_service(base, portal_id, token, definition):
    configured = os.environ.get("KONNECT_PORTAL_SERVICE_ID")
    if configured:
        return configured
    result = api("GET", f"{base}/v3/portals/{portal_id}/services", token)
    services = result.get("data", []) if isinstance(result, dict) else result
    for service in services:
        if service.get("name") == definition["service_name"]:
            return service["id"]
    created = api("POST", f"{base}/v3/portals/{portal_id}/services", token, {
        "name": definition["service_name"],
        "display_name": definition["display_name"],
        "description": definition["description"],
        "visibility": definition.get("visibility", "public"),
    })
    return created.get("id") or created.get("data", {}).get("id")


def model_definition(target, folder):
    definition = json.loads((folder / "portal.json").read_text())
    service_doc = json.loads((folder / "service.json").read_text())
    contract = (folder / service_doc["contract"]).read_text()
    target_config = json.loads((ROOT / "environments" / f"{target}.json").read_text())
    proxy = require(target_config.get("ai_proxy_url"), f"Set ai_proxy_url in environments/{target}.json")
    contract = contract.replace(
        f"https://contract.invalid{service_doc['path']}",
        proxy.rstrip("/") + service_doc["path"],
    )
    return definition, contract


def provider_definition(target, folder):
    provider = json.loads((folder / "provider.json").read_text())
    settings = json.loads((folder / "environments" / f"{target}.json").read_text())
    name = settings["provider_name"]
    definition = {
        "service_name": name,
        "display_name": f"{name} provider",
        "description": f"Kong AI Gateway {provider['type']} model provider registration.",
        "document_slug": f"{name}-provider",
        "document_name": f"{name} provider",
        "document_format": "markdown",
        "visibility": "private",
    }
    document = (
        f"# {name}\n\n"
        f"Provider type: `{provider['type']}`\n\n"
        "This provider is registered on the environment's Kong AI Gateway. "
        "Credentials are managed through Konnect AI Vault and are not exposed here.\n"
    )
    return definition, document


def publish(target, selection):
    family, slug = selection.split("/", 1)
    folder = ROOT / family / slug
    if family == "PROVIDER":
        definition, document = provider_definition(target, folder)
    elif (folder / "portal.json").exists():
        definition, document = model_definition(target, folder)
    else:
        print(f"No portal.json for {selection}; Developer Portal publication is not configured")
        return

    token = require(os.environ.get("KONNECT_TOKEN"), "KONNECT_TOKEN is empty")
    portal_id = require(os.environ.get("KONNECT_PORTAL_ID"), "Set KONNECT_PORTAL_ID on the GitHub Environment")
    region = os.environ.get("KONNECT_REGION", "us")
    base = os.environ.get("KONNECT_PORTAL_API_BASE", f"https://{region}.api.konghq.com").rstrip("/")
    service_id = require(portal_service(base, portal_id, token, definition), "Konnect did not return a Developer Portal service id")
    path = os.environ.get(
        "KONNECT_PORTAL_DOCUMENT_PATH",
        f"/v3/portals/{portal_id}/services/{service_id}/documents/{definition['document_slug']}",
    )
    api(os.environ.get("KONNECT_PORTAL_DOCUMENT_METHOD", "PUT"), path if path.startswith("http") else base + path, token, {
        "slug": definition["document_slug"],
        "name": definition["document_name"],
        "content": document,
        "format": definition["document_format"],
    })
    print(f"Published {selection} to Developer Portal service {service_id} for {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("selection")
    args = parser.parse_args()
    publish(args.target, args.selection)
