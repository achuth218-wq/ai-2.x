"""Create a new service folder from its family's example and refresh deployment selectors."""
import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile
import yaml
from folders import ROOT, sync, inventory

EXAMPLES = {"llm": "assistant", "mcp": "tools", "a2a": "helper"}
GROUPS = {"llm": "ai_gateway_models", "mcp": "ai_gateway_mcp_servers", "a2a": "ai_gateway_agents"}


class Env(str): pass
class Ref(str): pass
class Loader(yaml.SafeLoader): pass
class Dumper(yaml.SafeDumper): pass
for tag, cls in (("!env", Env), ("!ref", Ref)):
    Loader.add_constructor(tag, lambda loader, node, c=cls: c(loader.construct_scalar(node)))
    Dumper.add_representer(cls, lambda dumper, value, t=tag: dumper.represent_scalar(t, str(value)))


def create(kind, slug):
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", slug):
        raise ValueError("Use lowercase letters, digits and hyphens, starting with a letter")
    family = ROOT / kind.upper()
    source = family / EXAMPLES[kind]
    target = family / slug
    if target.exists() or slug in inventory():
        raise ValueError(f"Folder already exists: {target}")
    with tempfile.TemporaryDirectory(dir=ROOT) as work:
        draft = Path(work) / slug
        shutil.copytree(source, draft)
        manifest = draft / "manifest.yaml"
        doc = yaml.load(manifest.read_text(), Loader=Loader)
        endpoint, = doc[GROUPS[kind]]
        name = f"onboarding-{kind}-{slug}"
        endpoint.update(ref=name, name=name, display_name=slug)
        metadata = draft / "service.json"
        service = json.loads(metadata.read_text())
        old_path = service["path"]
        path = old_path.rsplit("/", 1)[0] + "/" + slug
        service.update(name=slug, path=path)
        metadata.write_text(json.dumps(service, indent=2)+"\n")
        route = endpoint["config"]["route"]
        route["paths"] = [path]
        if kind == "llm":
            route["model"]["values"] = [slug]
        mapping = {}
        for index, policy in enumerate(doc["ai_gateway_policies"], 1):
            new = f"{name}-p{index}"
            mapping[policy["ref"]+"#name"] = Ref(new+"#name")
            policy.update(ref=new, name=new, display_name=f"{slug} {policy['type']}")
            if "namespace" in policy["config"]:
                policy["config"]["namespace"] = new
        endpoint["policies"] = [mapping[ref] for ref in endpoint["policies"]]
        manifest.write_text(yaml.dump(doc, Dumper=Dumper,sort_keys=False))
        contract = draft / service["contract"]
        contract.write_text(contract.read_text().replace(old_path,path).replace("enum: [assistant]",f"enum: [{slug}]"))
        for p in (draft/"environments").glob("*.json"):
            cfg = json.loads(p.read_text())
            cfg[kind+"_upstream_url"] = f"https://{slug}.{p.stem}.invalid"
            p.write_text(json.dumps(cfg,indent=2)+"\n")
        draft.rename(target)
    sync()
    print(f"Created {kind.upper()}/{slug}. Review the service files and commit the updated selectors.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=EXAMPLES)
    p.add_argument("slug")
    args=p.parse_args()
    create(args.kind,args.slug)
