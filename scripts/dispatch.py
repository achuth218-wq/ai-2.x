"""Execute a dispatch with an explicit, immutable selection."""
import argparse
import hashlib
import os
from pathlib import Path
from folders import inventory
from service import GROUP, ROOT, TARGETS, require, run


def execute(target, selection, operation):
    kinds = (selection,)
    def review_digest():
        h = hashlib.sha256()
        for kind in kinds:
            h.update((ROOT/"review"/kind/"metadata.json").read_bytes())
        return h.hexdigest()
    if operation == "apply":
        require(review_digest() == os.environ.get("REVIEW_DIGEST"), "Metadata differs from the planning job")
    for kind in kinds:
        print(f"{operation}: {target}/{kind}",flush=True)
        run(target,kind,operation)
    if operation == "plan":
        with open(os.environ["GITHUB_OUTPUT"],"a") as f:
            print("digest="+review_digest(), file=f)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("target", choices=TARGETS)
    p.add_argument("kind", choices=inventory())
    p.add_argument("operation", choices=("plan","apply"))
    a = p.parse_args()
    try:
        execute(a.target,a.kind,a.operation)
    except (ValueError,RuntimeError) as e:
        raise SystemExit(e)
