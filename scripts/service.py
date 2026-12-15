"""Operate on the selected environment at the checked-out workflow revision."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import build_opener, Request, HTTPRedirectHandler
from uuid import UUID

import yaml
from folders import inventory

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("dev", "qa", "preprod", "prod", "sandbox")


def require(test, message):
    if not test:
        raise ValueError(message)


class Ref(str):
    pass


class Dumper(yaml.SafeDumper):
    pass


Dumper.add_representer(Ref, lambda d, value: d.represent_scalar("!ref", str(value)))


def manifest(settings, folder):
    class Loader(yaml.SafeLoader):
        pass
    Loader.add_constructor("!env", lambda loader, node: settings[loader.construct_scalar(node).lower()])
    Loader.add_constructor("!ref", lambda loader, node: Ref(loader.construct_scalar(node)))
    return yaml.load((folder / "manifest.yaml").read_text(), Loader=Loader)


def minor(value):
    require(re.fullmatch(r"[0-9]+\.[0-9]+", str(value)), "Expected a major.minor runtime version")
    return tuple(map(int, str(value).split(".")))


def settings(target, kind, folder):
    cfg = json.loads((ROOT / "environments" / f"{target}.json").read_text())
    overlay = json.loads((folder / "environments" / f"{target}.json").read_text())
    require(not cfg.keys() & overlay.keys(), "Service settings cannot override shared gateway identity")
    cfg.update(overlay)
    require(cfg["name"] == target and cfg["namespace"] == "onboarding-" + target, "Incorrect target name or namespace")
    require(cfg["region"] in ("us","eu","au","me","in","sg"), "Unknown Konnect region")
    require(minor(cfg["runtime_minor"]) >= (2,2), "This template targets AI Gateway 2.2+")
    try:
        valid = str(UUID(cfg["ai_gateway_id"])) == cfg["ai_gateway_id"]
    except (ValueError, TypeError, AttributeError):
        valid = False
    require(valid, f"Set ai_gateway_id in environments/{target}.json")
    require(cfg["ai_gateway_id"] == os.environ.get("EXPECTED_AI_GATEWAY_ID"), "Check the selected GitHub Environment's EXPECTED_AI_GATEWAY_ID")
    if kind == "provider":
        provider_type = json.loads((folder / "provider.json").read_text())["type"]
        require(provider_type in ("openai", "anthropic", "azure"), "Unsupported provider type")
        field = "instance" if provider_type == "azure" else "authorization_vault_ref"
        require(set(overlay) == {"provider_name", field}, f"Expected provider_name and {field}")
        require(re.fullmatch(r"[a-z][a-z0-9-]*", overlay["provider_name"]), "Invalid provider name")
        if provider_type == "azure":
            require(re.fullmatch(r"[a-z0-9][a-z0-9-]*", overlay[field]), "Set the Azure resource subdomain")
        else:
            require(re.fullmatch(r"\{vault://[a-zA-Z0-9_-]+/[^{}\s]+\}", overlay[field]), "Set a vault reference for the upstream header")
        return dict(cfg, provider_type=provider_type, owner="kongctl")
    for key in [kind + "_upstream_url"]:
        url = urlsplit(cfg[key])
        require(url.scheme == "https" and url.hostname and not url.hostname.endswith(".invalid") and
                not (url.username or url.password or url.query or url.fragment), f"Set a real HTTPS endpoint for {key}")
    if kind in ("llm","mcp","a2a"):
        limit = cfg[kind + "_requests_per_minute"]
        require(type(limit) is int and limit > 0, f"Set a positive {kind} request limit")
    return cfg


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


GROUP = {"llm": "ai_gateway_models", "mcp": "ai_gateway_mcp_servers", "a2a": "ai_gateway_agents"}


def desired(doc, kind):
    """Convert the native AI manifest to the pinned Terraform provider's union types."""
    result = {k: {} for k in (*GROUP, "policy")}
    for p in doc["ai_gateway_policies"]:
        require(p["ref"] not in result["policy"], "Duplicate policy ref")
        result["policy"][p["ref"]] = {k:p[k] for k in ("name","display_name","type","config")}
    for source in doc[GROUP[kind]]:
        row = {k:v for k,v in source.items() if k not in ("ai_gateway","ref","type")}
        refs = []
        types = set()
        for ref in row["policies"]:
            require(isinstance(ref,Ref) and ref.endswith("#name"), "Expected !ref policy-ref#name")
            key = ref[:-5]
            require(key in result["policy"], f"Unknown policy {key}")
            policy_type = result["policy"][key]["type"]
            require(policy_type not in types, f"Duplicate policy type on {source['name']}: {policy_type}")
            refs.append(key)
            types.add(policy_type)
        row["policies"] = refs
        if kind == "llm":
            row["targets"] = [{**t,"config":{t["config"]["type"]:{k:v for k,v in t["config"].items() if k != "type"}}}
                              for t in row["targets"]]
        if kind == "mcp":
            access = dict(row["access"])
            mode = access.pop("acl_attribute_type")
            row["access"] = {mode: access}
        require(source["ref"] not in result[kind], "Duplicate service ref")
        result[kind][source["ref"]] = row
    return result


def provider_manifest(cfg):
    provider_type = cfg["provider_type"]
    if provider_type == "azure":
        config = {"instance": cfg["instance"], "auth": {"type": "azure", "use_managed_identity": True}}
    else:
        header = "Authorization" if provider_type == "openai" else "x-api-key"
        config = {"auth": {"type": "basic", "headers": [
            {"name": header, "value": cfg["authorization_vault_ref"]}
        ]}}
    name = cfg["provider_name"]
    return {
        "_defaults": {"kongctl": {"namespace": cfg["namespace"]}},
        "ai_gateways": [{"ref": "existing-ai-gateway", "_external": {"id": cfg["ai_gateway_id"]}}],
        "ai_gateway_model_providers": [{
            "ref": name, "ai_gateway": "existing-ai-gateway", "name": name,
            "display_name": name, "type": provider_type, "config": config
        }]
    }


def run(target,selection,operation):
    folder = inventory()[selection]
    kind, slug = folder.parent.name.lower(), folder.name
    cfg=settings(target,kind,folder)
    engine=cfg["owner"]
    require(engine in ("terraform","kongctl"), "Invalid configured owner")
    token=os.environ["KONNECT_TOKEN"]
    require(token,"KONNECT_TOKEN is empty")
    base="https://"+cfg["region"]+".api.konghq.com"
    req=Request(base+"/v1/ai-gateways/"+cfg["ai_gateway_id"],headers={"Authorization":"Bearer "+token})
    with build_opener(NoRedirect).open(req,timeout=30) as response:
        observed=json.load(response)
    require(observed["id"]==cfg["ai_gateway_id"] and observed["name"]==cfg["ai_gateway_name"],"Live gateway mismatch")
    require(minor(observed["min_runtime_version"])>=minor(cfg["runtime_minor"]),"Gateway compatibility floor below configured baseline")
    if kind == "provider":
        doc = provider_manifest(cfg)
    else:
        doc=manifest(cfg,folder)
        require(set(doc) == {"_defaults","ai_gateways","ai_gateway_policies",GROUP[kind]},
                "Folder manifest must contain only its service family and policies")
        require(len(doc[GROUP[kind]]) == 1, "Use one endpoint per service folder")
        require(doc["ai_gateways"] == [{"ref":"existing-ai-gateway","_external":{"id":cfg["ai_gateway_id"]}}],
                "Expected the selected external gateway")
        payload=desired(doc,kind)
    path=ROOT/"review"/selection
    path.mkdir(parents=True,exist_ok=True)
    plan=path/"plan"
    meta=path/"metadata.json"
    binding={"engine":engine,"gateway":observed["id"],"env":target,"folder":selection,"sha":os.environ["GITHUB_SHA"]}
    def digest(file):
        return hashlib.sha256(file.read_bytes()).hexdigest()
    cli_env={**os.environ,"KONGCTL_DEFAULT_KONNECT_PAT":token,"TF_VAR_token":token}
    def cli(*args, cwd=ROOT):
        subprocess.run(args,env=cli_env,cwd=cwd,check=True)
    def tf(*args):
        cli("terraform",*args,cwd=ROOT/"terraform")
    if engine=="terraform":
        org=os.environ.get("TF_ORGANIZATION","")
        require(bool(re.fullmatch("[A-Za-z0-9_-]+",org)) and cli_env.get("TF_TOKEN_app_terraform_io"),"Set TF_ORGANIZATION and TF_TOKEN for HCP state")
        # Preserve state addresses for the three previously shipped example services.
        existing = {"llm/assistant", "mcp/tools", "a2a/helper"}
        suffix = kind if f"{kind}/{slug}" in existing else f"{kind}-{slug}"
        workspace=f"kong-ai-{target}-{suffix}"
        binding.update(org=org,workspace=workspace)
        backend=ROOT/"terraform"/"state.hcl"
        backend.write_text(f'organization = "{org}"\nworkspaces {{ name = "{workspace}" }}\n')
        tf("init","-reconfigure","-input=false","-lockfile=readonly","-backend-config=state.hcl")
    if operation=="plan":
        if engine=="terraform":
            varsfile=ROOT/"terraform"/"input.tfvars.json"
            varsfile.write_text(json.dumps(dict(server_url=base,gateway_id=observed["id"],desired=payload)))
            tf("plan","-input=false","-lock-timeout=120s","-var-file=input.tfvars.json","-out="+str(plan))
            shown=json.loads(subprocess.check_output(["terraform","show","-json",str(plan)],cwd=ROOT/"terraform",env=cli_env))
            require(not any("delete" in r["change"]["actions"] for r in shown.get("resource_changes",[])),
                    "Plan includes deletion/replacement; handle removals through a separately reviewed migration")
        else:
            state=ROOT/"rendered.yaml"
            state.write_text(yaml.dump(doc,Dumper=Dumper,sort_keys=False))
            cli("kongctl","plan","--mode","apply","-f",str(state),"--base-url",base,"--require-namespace",cfg["namespace"],"--output-file",str(plan))
            cli("kongctl","diff","--plan",str(plan),"--base-url",base)
        meta.write_text(json.dumps({**binding,"plan":digest(plan),"time":int(time.time())}))
        return
    saved=json.loads(meta.read_text())
    require(all(saved.get(k)==v for k,v in binding.items()) and digest(plan)==saved["plan"],"Plan or target mismatch")
    require(0<=time.time()-saved["time"]<86400,"Plan expired")
    if engine=="terraform":
        tf("apply","-input=false","-lock-timeout=120s",str(plan))
    else:
        cli("kongctl","apply","--plan",str(plan),"--auto-approve","--base-url",base)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("target",choices=TARGETS)
    p.add_argument("kind",choices=inventory())
    p.add_argument("operation",choices=("plan","apply"))
    args=p.parse_args()
    try:
        run(args.target,args.kind,args.operation)
    except (KeyError,ValueError,RuntimeError,OSError,subprocess.CalledProcessError) as err:
        raise SystemExit(str(err))
