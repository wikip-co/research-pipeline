"""Replay reading order at matched caps, with an optional separate abstract audit."""

import argparse
import json
import os
import time
from collections import Counter, defaultdict
from pathlib import Path

import reading_checks as checks
import replication as rep
import shortlists as sl
import statements


def measure(items, spans, scores):
    """Use the same candidates and the same parser for every list."""
    result = {}
    for mode, limit in (
        ("current", 3),
        ("current", 4),
        ("balanced", 3),
        ("balanced", 4),
        ("hybrid", 3),
    ):
        selected = [items[i] for i in sl.choose(items, mode, limit, scores)]
        counts = rep.count(selected, spans)
        for name, pattern in (
            ("null", checks.NULL),
            ("limited", checks.LIMIT),
            ("generic", checks.GENERIC),
            ("advice", checks.ADVICE),
        ):
            counts[name] = sum(bool(pattern.search(i["text"])) for i in selected)
        result[f"{mode}_{limit}"] = counts
    return result


def run(root, dest, complete=None):
    raw = (root / "blind.json").read_bytes()
    sources = json.loads(raw)
    rows = [json.loads(line) for line in (root / "scores").read_text().splitlines()]
    if (
        not rows
        or len(rows) != len(sources)
        or len({s["doi"].casefold() for s in sources}) != len(rows)
    ):
        raise ValueError("Incomplete or repeated cases")
    terms = statements.page_terms() if complete else None
    if complete and not terms:
        raise ValueError("Second look requires the configured page catalog")
    dest.mkdir(mode=0o700)
    summary = Counter()
    totals = defaultdict(Counter)
    for n, (source, result) in enumerate(zip(sources, rows, strict=True)):
        if result["case"] != n:
            raise ValueError("Case mismatch")
        if result["outcome"] in (
            "identity_review",
            "abstract_unavailable",
            "partial_source",
        ):
            summary["unavailable"] += 1
            continue
        doc, packet, spans = rep.load_case(root, n, source, result)
        data = rep.cached(root / "ranking" / f"{n}.json", doc, None)
        items = doc["items"]
        summary.update(papers=1, original=len(items))
        for name, counts in measure(items, spans, data["probs"]).items():
            totals[name].update(counts)
        body = packet["body_markdown"]
        if complete:
            article = root / "batch" / f"case{n:03}" / "sections" / "article.txt"
            abstract = list(
                statements.collect(article.read_text(), packet, recover_abstracts=True)
            )
            before = len(items)
            old = rep.count(items, abstract)["tail_hits"]
            started = time.perf_counter()
            checks.recover(doc, packet, abstract, complete, terms)
            elapsed = time.perf_counter() - started
            extra = items[before:]
            if any(body[i["start"] : i["end"]] != i["quote"] for i in extra):
                raise ValueError("Unbound recovery")
            rep.write(
                dest / f"{n}.json",
                {
                    "case": n,
                    "sha256": doc["sha256"],
                    "log": doc["recovery"],
                    "extra": extra,
                },
            )
            summary.update({"retry_" + k: v for k, v in doc["recovery"].items()})
            summary.update(
                papers_added=bool(extra),
                empty_recovered=bool(not before and extra),
                old_hits=old,
                new_hits=rep.count(items, abstract)["tail_hits"],
                seconds=elapsed,
            )
            del items[before:]
        sl.apply(doc, body, cleanup=True)
        summary["cleanup_changes"] += sum("before_cleanup" in i for i in items)
    report = {"input_sha256": rep.digest(raw), "summary": summary, "totals": totals}
    rep.write(dest / "report.json", report)
    return report


if __name__ == "__main__":
    from controller import local_json

    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--second-look", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            run(args.root, args.output, local_json if args.second_look else None)
        )
    )
