"""Private review stopwatch for dry-run artifacts. Never approves or publishes anything."""

import argparse
import hashlib
import json
import os
import statistics
import time
from collections import Counter
from pathlib import Path

DECISIONS = {
    "candidate": ("usable", "edit", "reject"),
    "hold": ("recoverable", "justified", "unresolved"),
}
ISSUES = (
    "access",
    "metadata",
    "scope",
    "target",
    "duplicate",
    "format",
    "numbers",
    "comparison",
    "population",
    "balance",
    "support",
    "wording",
    "other",
)


def load(path):
    return json.loads(path.read_text())


def fingerprint(folder):
    """Bind a timed inspection to the exact source and draft without copying text into the log."""
    digest = hashlib.sha256()
    for name in (
        "done",
        "scrape",
        "registry",
        "input",
        "packet",
        "plan",
        "proposal",
        "revision",
        "evidence",
        "review",
        "trace",
        "stdout",
        "receipt",
        "corrected",
        "draft",
    ):
        file = folder / (name + ".json")
        if file.exists():
            digest.update(name.encode())
            digest.update(hashlib.sha256(file.read_bytes()).digest())
    return digest.hexdigest()


def kind(folder):
    if (folder / "trace.json").exists():
        trace = load(folder / "trace.json")
        if any(row.get("mode", "draft") != "draft" for row in trace):
            raise ValueError("Only inspect dry runs")
        if any(row.get("step") == "hold" for row in trace):
            return "hold"
    if (folder / "review.json").exists():
        return "candidate"
    if (folder / "done.json").exists() and load(folder / "done.json")["outcome"] not in ("full", "abstract"):
        return "hold"
    raise ValueError("No completed reviewable case")


def review_card(folder):
    """Local display only. Retain exact quotations, original article and rendered change."""

    def read(name):
        path = folder / (name + ".json")
        return load(path) if path.is_file() else {}

    packet = read("packet") or read("input") or read("scrape").get("result", {})
    status = read("stdout").get("result") or read("receipt") or read("done")
    draft = (read("corrected") or read("draft")).get("result", {}).get("publish", {})
    plan = read("plan") or read("revision") or read("proposal")
    return dict(
        kind=kind(folder),
        title=packet.get("title"),
        doi=packet.get("doi"),
        coverage=packet.get("coverage"),
        abstract=packet.get("abstract"),
        target=plan.get("target_entity"),
        claims=plan.get("bullets", []),
        disposition=status.get("disposition") or status.get("outcome"),
        validation=draft.get("validation"),
        diff=status.get("diff") or draft.get("diff"),
    )


def write(path, data):
    with path.open("x") as out:
        json.dump(data, out)


def start(folder, reviewer):
    if reviewer not in ("ai", "human"):
        raise ValueError("Specify reviewer type")
    write(
        folder / "editor-start.json",
        dict(
            kind=kind(folder),
            reviewer=reviewer,
            digest=fingerprint(folder),
            wall=time.time(),
            start=time.monotonic(),
        ),
    )


def finish(folder, decision, issues, corrections):
    now = time.monotonic()
    session = load(folder / "editor-start.json")
    elapsed = now - session["start"]
    if elapsed < 0 or abs(time.time() - session["wall"] - elapsed) > 3:
        raise ValueError("Interrupted timer")
    if session["digest"] != fingerprint(folder):
        raise ValueError("Case changed during inspection")
    if decision not in DECISIONS[session["kind"]] or not set(issues) <= set(ISSUES):
        raise ValueError("Invalid review")
    if type(corrections) is not int or corrections < 0 or (decision == "edit" and not corrections):
        raise ValueError("Count needed corrections")
    if decision == "usable" and (corrections or issues):
        raise ValueError("Usable means no corrections required")
    if decision != "usable" and not issues:
        raise ValueError("Identify the issue")
    record = dict(
        reviewer=session["reviewer"],
        kind=session["kind"],
        digest=session["digest"],
        seconds=round(elapsed, 3),
        decision=decision,
        issues=sorted(set(issues)),
        corrections=corrections,
    )
    write(folder / "editor-result.json", record)
    return record


def summarize(folders):
    rows = []
    seen = set()
    for folder in folders:
        row = load(folder / "editor-result.json")
        if row["digest"] in seen or row["digest"] != fingerprint(folder):
            raise ValueError("Duplicate or changed case")
        seen.add(row["digest"])
        rows.append(row)
    if not rows or len({r["reviewer"] for r in rows}) != 1:
        raise ValueError("Summarize one reviewer type at a time")
    summary = dict(reviewer=rows[0]["reviewer"], reviewed=len(rows))
    for group in DECISIONS:
        items = [r for r in rows if r["kind"] == group]
        if not items:
            continue
        times = [r["seconds"] for r in items]
        summary[group] = dict(
            decisions=Counter(r["decision"] for r in items),
            issues=Counter(i for r in items for i in r["issues"]),
            total_seconds=round(sum(times), 3),
            median_seconds=statistics.median(times),
            corrections_needed=sum(r["corrections"] for r in items),
        )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="action")
    sub.add_parser("show").add_argument("folder", type=Path)
    begin = sub.add_parser("start")
    begin.add_argument("folder", type=Path)
    begin.add_argument("--reviewer", required=True, choices=("human", "ai"))
    end = sub.add_parser("finish")
    end.add_argument("folder", type=Path)
    end.add_argument("decision", choices=sum(DECISIONS.values(), ()))
    end.add_argument("--issue", action="append", choices=ISSUES, default=[])
    end.add_argument("--corrections", type=int, default=0)
    sub.add_parser("summary").add_argument("folders", nargs="+", type=Path)
    args = parser.parse_args()
    if args.action in {"start", "show"}:
        card = review_card(args.folder)
        if args.action == "start":
            start(args.folder, args.reviewer)
        print(json.dumps(card, indent=2))
    elif args.action == "finish":
        print(json.dumps(finish(args.folder, args.decision, args.issue, args.corrections)))
    else:
        print(json.dumps(summarize(args.folders), indent=2))


if __name__ == "__main__":
    os.umask(0o077)
    main()
