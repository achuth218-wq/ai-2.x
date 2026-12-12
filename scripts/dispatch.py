"""Execute a dispatch with an explicit, immutable selection."""
import argparse
import hashlib
import os
from pathlib import Path
from folders import KINDS, ROOT, inventory, select_service
from service import TARGETS, require, run


def execute(target, family, selection, operation):
    select_service(family, selection)
    kinds = (selection,)
    def review_digest():
        h = hashlib.sha256()
        for kind in kinds:
            h.update((ROOT/"review"/kind/"metadata.json").read_bytes())
        return h.hexdigest()
    if operation == "apply":
        require(review_digest() == os.environ.get("REVIEW_DIGEST"), "Metadata differs from the planning job")
    for kind in kinds:
        print(f"{operation}: {target}/{family.upper()}/{kind}",flush=True)
        run(
            target,
            kind,
            operation,
            os.environ.get("RATE_LIMIT_MODE", "folder-default"),
            os.environ.get("REQUESTS_PER_MINUTE", ""),
            os.environ.get("PROMPT_GUARD_MODE", "folder-default"),
            os.environ.get("PROMPT_GUARD_PHRASES", ""),
        )
    if operation == "plan":
        with open(os.environ["GITHUB_OUTPUT"],"a") as f:
            print("digest="+review_digest(), file=f)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("target", choices=TARGETS)
    p.add_argument("family", type=str.lower, choices=KINDS)
    p.add_argument("kind", choices=inventory())
    p.add_argument("operation", choices=("plan","apply"))
    a = p.parse_args()
    try:
        execute(a.target,a.family,a.kind,a.operation)
    except (ValueError,RuntimeError) as e:
        raise SystemExit(e)
