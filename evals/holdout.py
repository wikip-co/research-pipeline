"""Replay frozen title labels without exporting alerts or changing queue order."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from decisions import decision, FIT
from triage import BACKENDS


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("backend", choices=BACKENDS)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    rows = json.loads(args.snapshot.read_text())["result"]["articles"]
    port, threshold = BACKENDS[args.backend]
    for line in Path(__file__).with_name("holdout.tsv").read_text().splitlines():
        i, expected, digest = line.split()
        title = rows[int(i)]["title"]
        if hashlib.sha256(title.encode()).hexdigest() != digest:
            raise ValueError(f"Snapshot changed at {i}")
        result = decision(title, FIT, port=port)
        print(json.dumps(dict(case=i, expected=bool(int(expected)), digest=digest,
                              backend=args.backend, accepted=result["p"] >= threshold,
                              **result)), flush=True)


if __name__ == "__main__":
    main()
