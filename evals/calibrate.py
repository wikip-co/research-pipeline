"""Fit a title-only priority split and report errors on separate examples."""

import json
import statistics
import sys
from pathlib import Path


def report(rows):
    # The #51 alert contains only the journal. Score it but never fit on it.
    fitting = [r for r in rows if r["group"] in ("merged", "development") and r["case"] != "51"]
    low = max(r["p"] for r in fitting if not r["expected"])
    high = min(r["p"] for r in fitting if r["expected"])
    if low >= high:
        raise ValueError("No clean split. Review labels and keep triage disabled.")
    threshold = round((low + high) / 2, 6)
    results = dict(backend=rows[0]["backend"], threshold=threshold, fit_n=len(fitting))
    for group in ("development", "merged", "recovered", "validation", "support"):
        subset = [r for r in rows if r["group"] == group]

        def missed(cut, subset=subset):
            return [r["case"] for r in subset if (r["p"] >= cut) != r["expected"]]

        results[group] = dict(
            n=len(subset),
            median_ms=statistics.median(r["ms"] for r in subset),
            errors_at_half=missed(0.5),
            errors=missed(0.5 if group == "support" else threshold),
        )
    return results


if __name__ == "__main__":
    inputs = [[json.loads(line) for line in Path(p).read_text().splitlines()] for p in sys.argv[1:]]
    if len(inputs) != 2 or [
        tuple((r[k] for k in ("group", "case", "digest", "expected"))) for r in inputs[0]
    ] != [tuple((r[k] for k in ("group", "case", "digest", "expected"))) for r in inputs[1]]:
        raise SystemExit("Supply two matched shadow files")
    print(json.dumps([report(rows) for rows in inputs], indent=2))
