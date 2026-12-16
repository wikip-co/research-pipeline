"""Compare wall time and decision stability on a frozen title list and saved dry-run audits."""

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import controller
from decisions import FIT, decision
from triage import BACKENDS


def load_cases(snapshot, folders):
    articles = json.loads(snapshot.read_text())["result"]["articles"]
    rows = []
    for line in Path(__file__).with_name("holdout.tsv").read_text().splitlines():
        index, expected, digest = line.split()
        title = articles[int(index)]["title"]
        if hashlib.sha256(title.encode()).hexdigest() != digest:
            raise ValueError("Title snapshot changed")
        rows.append((title, bool(int(expected))))
    jobs = []
    for folder in folders:
        packet, plan, evidence = (
            json.loads((folder / name).read_text()) for name in ("packet.json", "plan.json", "evidence.json")
        )
        if evidence["archive_sha256"] != packet["archive_sha256"]:
            raise ValueError("Evidence and packet differ")
        jobs.append((packet, plan, evidence["claims"]))
    return rows, jobs


def run(name, rows, jobs):
    port, threshold = BACKENDS[name]

    def score():
        started = time.monotonic()
        values = [decision(title, FIT, port=port)["p"] for title, _ in rows]
        correct = sum((p >= threshold) == actual for p, (_, actual) in zip(values, rows, strict=True))
        return dict(seconds=round(time.monotonic() - started, 3), p=values, correct=correct)

    def audit():
        started = time.monotonic()
        answers = []
        for packet, plan, claims in jobs:
            reply = controller.verify_findings(packet, plan, claims)
            answers.append(controller.approved(reply, len(claims)))
        return dict(seconds=round(time.monotonic() - started, 3), accepted=answers)

    modes = ["overlap", "serial"] if name == "nemotron" else ["serial", "overlap"]
    for mode in modes:
        with ThreadPoolExecutor(2) as pool:
            started = time.monotonic()
            if mode == "overlap":
                left = pool.submit(score)
                right = pool.submit(audit)
                x, y = left.result(), right.result()
            else:
                x, y = score(), audit()
            yield dict(name=name, mode=mode, score=x, audit=y, total=round(time.monotonic() - started, 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", choices=BACKENDS)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("folders", type=Path, nargs="+")
    args = parser.parse_args()
    os.environ.setdefault("LOCAL_LLM_MODEL", "qwen4-35b-a3b")
    for row in run(args.backend, *load_cases(args.snapshot, args.folders)):
        print(json.dumps(row), flush=True)
