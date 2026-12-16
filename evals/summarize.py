"""Aggregate private replay manifests. Optional adjudication JSON maps case numbers to labels."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median


def summary(rows, labels):
    results = []
    for mode in sorted({r["mode"] for r in rows}):
        arm = [r for r in rows if r["mode"] == mode]
        candidates = [r for r in arm if r["outcome"] == "candidate"]
        verdicts = Counter(labels.get(mode, {}).get(str(r["case"]), "unreviewed") for r in candidates)
        if set(verdicts) - {"accept", "revise", "reject", "unreviewed"}:
            raise ValueError("Invalid candidate label")
        seconds = [r["seconds"] for r in arm if "seconds" in r]
        total = sum(seconds)
        results.append(
            {
                "mode": mode,
                "attempts": len(arm),
                "outcomes": dict(Counter(r["outcome"] for r in arm)),
                "timed": len(seconds),
                "seconds": round(total, 3),
                "median": median(seconds) if seconds else None,
                "candidate_reviews": dict(verdicts),
                "seconds_per_accepted": round(total / verdicts["accept"], 2)
                if verdicts["accept"] and not verdicts["unreviewed"] and len(seconds) == len(arm)
                else None,
            }
        )
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--labels", type=Path, help="JSON keyed by mode, then zero-based case number")
    args = parser.parse_args()
    manifest = [json.loads(s) for s in (args.directory / "results.jsonl").read_text().splitlines()]
    labels = json.loads(args.labels.read_text()) if args.labels else {}
    print(json.dumps(summary(manifest, labels), indent=2))
