"""Compare reading lists on a frozen section batch and stage masked, single-exposure tasks."""

import argparse
import copy
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import random
import time

import desk
import shortlists as sl
import statements
from paired_statements import verified


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def write(path, data):
    with path.open("x") as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False)


def load_case(root, n, source, result):
    folder = root / "batch" / f"case{n:03}" / "sections"
    doc = desk.load(folder, "suggestions")
    packet = verified(folder, doc)
    if (
        doc["doi"].casefold() != source["doi"].casefold()
        or result["coverage"] != packet["coverage"]
        or doc.get("recover_abstracts")
        or doc.get("reading")
        or doc["rejected"] != result["invalid"]
        or sum(i["highlight"] for i in doc["items"]) != result["highlighted"]
        or doc["inspected"] != result["inspected"]
        or len(doc["items"]) != result["count"]
        or result["outcome"] != ("suggestions" if doc["items"] else "empty")
    ):
        raise ValueError("Mismatched candidate pool")
    spans = list(statements.collect((folder / "article.txt").read_text(), packet))
    if len(spans) != doc["inspected"]:
        raise ValueError("Parser changed")
    return doc, packet, spans


def cached(path, doc, score):
    # Bind to the whole document, its order and the exact scoring instructions.
    key = digest(json.dumps([doc, sl.QUESTION], sort_keys=True).encode())
    if not path.exists():
        if score is None:
            raise ValueError("Missing frozen scores")
        start = time.perf_counter()
        probs = sl.probabilities(doc["items"], score)
        write(path, dict(key=key, probs=probs, seconds=time.perf_counter() - start))
    data = json.loads(path.read_text())
    items = doc["items"]
    if data["key"] != key or len(data["probs"]) != len(items):
        raise ValueError("Score receipt mismatch")
    values = dict(zip((r["quote"] for r in items), data["probs"], strict=True))
    if sl.probabilities(items, values.__getitem__) != data["probs"]:
        raise ValueError("Contradictory scores")
    return data


def count(items, spans):
    last = [s for s in spans if s["section"] == "Abstract"][-2:]
    return Counter(
        selected=len(items),
        articles=bool(items),
        ranges=len({(r["start"], r["end"]) for r in items}),
        introductions=any(r["section"] == "Introduction" for r in items),
        conclusions=any(r["section"] == "Conclusion" for r in items),
        background=any("background" in r["kind"].lower() for r in items),
        limitations=any(r["kind"] == "Limitation" for r in items),
        tail_hits=sum(
            any(r["start"] < s["end"] and s["start"] < r["end"] for r in items)
            for s in last
        ),
    )


def stage(cases, dest, seed, repeats):
    """One list per paper. Balance assignment within source coverage, without looking at scores."""
    rng = random.Random(seed)
    tasks = []
    key = {}
    for coverage in ("abstract", "full"):
        eligible = [
            c for c in cases if c["coverage"] == coverage and all(c["lists"].values())
        ]
        rng.shuffle(eligible)
        if len(eligible) < repeats * len(sl.MODES):
            raise ValueError("Too few complete cases for balanced tasks")
        arms = list(sl.MODES) * repeats
        rng.shuffle(arms)
        for case, arm in zip(eligible, arms):
            ident = str(case["case"])
            key[ident] = arm
            rows = [
                {
                    k: case["items"][i][k]
                    for k in ("text", "kind", "subject", "quote", "start", "end")
                }
                for i in case["lists"][arm]
            ]
            tasks.append(
                {k: case[k] for k in ("case", "doi", "coverage", "body", "sha256")}
                | dict(id=ident, items=rows)
            )
    rng.shuffle(tasks)
    dest.mkdir(mode=0o700)
    write(dest / "tasks.json", tasks)
    write(dest / "key.json", key)
    write(dest / "outlines.json", {"by_subject": {}})


def run(root, dest, score, seed, repeats):
    raw = (root / "blind.json").read_bytes()
    sources = json.loads(raw)
    rows = [json.loads(line) for line in (root / "scores").read_text().splitlines()]
    if (
        not rows
        or len(rows) != len(sources)
        or len({s["doi"].casefold() for s in sources}) != len(rows)
    ):
        raise ValueError("Incomplete or repeated cases")
    dest.mkdir(mode=0o700, exist_ok=True)
    totals = {k: Counter() for k in ("pool", *sl.MODES)}
    cases = []
    summary = Counter(incoming=len(rows))
    for n, (src, row) in enumerate(zip(sources, rows, strict=True)):
        if row["case"] != n:
            raise ValueError("Out of order")
        summary[row["outcome"]] += 1
        if row["outcome"] in (
            "identity_review",
            "abstract_unavailable",
            "partial_source",
        ):
            continue
        if row["outcome"] not in ("suggestions", "empty"):
            raise ValueError("Unexpected disposition")
        doc, p, spans = load_case(root, n, src, row)
        data = cached(dest / f"{n}.json", doc, score)
        items = doc["items"]
        body = p["body_markdown"]
        summary[p["coverage"]] += 1
        summary["abstract_tail_spans"] += min(
            2, sum(s["section"] == "Abstract" for s in spans)
        )
        summary["clef_seconds"] += data["seconds"]
        summary["scored_quotes"] += len({r["quote"] for r in items})
        summary["extraction_seconds"] += row["seconds"]
        summary["rejected"] += row["invalid"]
        summary["inspected"] += row["inspected"]
        start = time.process_time()
        lists = {
            m: sl.choose(items, m, None if m == "coverage" else 3, data["probs"])
            for m in sl.MODES
        }
        summary["selection_cpu_seconds"] += time.process_time() - start
        totals["pool"].update(count(items, spans))
        for mode, ids in lists.items():
            totals[mode].update(count([items[i] for i in ids], spans))
        # Independent wording diagnostic. Human ranking tasks use identical baseline text.

        cleaned = sl.apply(copy.deepcopy(doc), body, cleanup=True)
        summary["cleanup_changes"] += sum(
            "before_cleanup" in r for r in cleaned["items"]
        )
        summary["reference_checks"] += sum(
            "context_check" in r for r in cleaned["items"]
        )
        cases.append(
            dict(
                case=n,
                doi=doc["doi"],
                sha256=doc["sha256"],
                coverage=p["coverage"],
                body=body,
                items=items,
                lists=lists,
            )
        )
    if repeats:
        stage(cases, dest / "ratings", seed, repeats)
    out = dict(
        input_sha256=digest(raw),
        totals=totals,
        summary=summary,
        seed=seed,
        repeats=repeats,
    )
    write(dest / "orders.json", {c["case"]: c["lists"] for c in cases})
    write(dest / "report.json", out)
    return out


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--score", action="store_true", help="Fill absent scores from local Clef"
    )
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument(
        "--per-method-per-coverage", type=int, choices=range(0, 21), default=0
    )
    args = parser.parse_args()
    print(
        json.dumps(
            run(
                args.root,
                args.output,
                sl.local_score if args.score else None,
                args.seed,
                args.per_method_per_coverage,
            )
        )
    )
