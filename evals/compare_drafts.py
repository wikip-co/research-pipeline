"""Paired first-pass analysis. Each article counts once regardless of extra page proposals."""

import argparse
from collections import Counter
import json
from math import comb
from pathlib import Path

INVALID = {
    "invalid_output",
    "unexpected_result",
    "tool_error",
    "timeout",
    "clef_unavailable",
    "verification_unavailable",
}


def index(rows):
    indexed = {}
    for row in rows:
        case = row["case"]
        if case in indexed or type(case) is not int or not row["outcome"]:
            raise ValueError("Duplicate or invalid case")
        if (
            row.get("exit", 0)
            or row["outcome"] in INVALID
            or INVALID.intersection(row.get("additional", []))
        ):
            raise ValueError("Incomplete attempt")
        indexed[case] = row
    return indexed


def exact(gained, lost):
    # Exact paired sign test under equal probabilities of gain and loss.
    n = gained + lost
    return min(1, 2 * sum(comb(n, i) for i in range(min(gained, lost) + 1)) / 2**n)


def compare(before, after, count):
    a, b = index(before), index(after)
    if not 0 < count <= 200 or set(a) != set(b) or set(a) != set(range(count)):
        raise ValueError("Pair every incoming article")
    used = set()
    transitions = Counter()
    for case, x in a.items():
        y = b[case]
        if x.get("coverage") or y.get("coverage") or x.get("digest") or y.get("digest"):
            if (
                not x.get("digest")
                or x["digest"] in used
                or x.get("coverage") not in {"full", "abstract"}
                or x["digest"] != y.get("digest")
                or x["coverage"] != y.get("coverage")
            ):
                raise ValueError("Mismatched or duplicate source")
            used.add(x["digest"])
        elif (
            x["outcome"] != y["outcome"]
            or x["outcome"] == "candidate"
            or y.get("additional")
        ):
            raise ValueError("Changed acquisition without source")
        transitions[x["outcome"], y["outcome"]] += 1
    gained = sum(
        v for (x, y), v in transitions.items() if x != "candidate" and y == "candidate"
    )
    lost = sum(
        v for (x, y), v in transitions.items() if x == "candidate" and y != "candidate"
    )
    extra = Counter(item for r in after for item in r.get("additional", []))
    return dict(
        articles=count,
        captures=len(used),
        before=Counter(r["outcome"] for r in before),
        after=Counter(r["outcome"] for r in after),
        gained=gained,
        lost=lost,
        retained=transitions["candidate", "candidate"],
        paired_p=round(exact(gained, lost), 5),
        additional=extra,
        articles_with_candidate=sum(
            "candidate" in [r["outcome"], *r.get("additional", [])] for r in after
        ),
        transitions=[
            dict(before=x, after=y, count=v)
            for (x, y), v in sorted(transitions.items())
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--count", type=int, required=True)
    args = parser.parse_args()
    print(
        json.dumps(
            compare(
                *[
                    [json.loads(line) for line in f.read_text().splitlines()]
                    for f in (args.before, args.after)
                ],
                args.count,
            ),
            indent=2,
        )
    )
