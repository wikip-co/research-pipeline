"""Separate false accepts and rejects on exactly matched, prelabelled cases."""
import argparse
import json
from pathlib import Path


def compare(*runs):
    result = {}
    cohort = None
    for rows in runs:
        ids = set()
        counts = dict(true_accept=0, true_reject=0, false_accept=0, false_reject=0)
        errors = []
        backend = None
        for row in rows:
            if backend is None:
                backend = row["backend"]
            truth, accepted = row["expected"], row["accepted"]
            key = (row["case"], truth, row.get("digest"))
            if (type(truth) is not bool or type(accepted) is not bool or key in ids
                    or row["backend"] != backend):
                raise ValueError("Invalid label, duplicate or mixed run")
            ids.add(key)
            status = ("true_" if truth == accepted else "false_") + ("accept" if accepted else "reject")
            counts[status] += 1
            if truth != accepted:
                errors.append(dict(case=row["case"], error=status))
        if not ids or backend in result or (cohort is not None and cohort != ids):
            raise ValueError("Expected matched, distinct runs")
        cohort = ids
        result[backend] = dict(**counts, errors=errors)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(*[[json.loads(line) for line in path.read_text().splitlines()]
                               for path in args.runs]), indent=2))
