"""Score identical private inputs one service at a time. No concurrent model loads."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from decisions import decision, FIT, SUPPORT

ROOT = Path(__file__).resolve().parents[2]


def cases(previous):
    database = ROOT / "scholar-alerts/data/alerts.db"
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
        with (ROOT / "review-2026-12-11/evidence.csv").open() as stream:
            for row in csv.DictReader(stream):
                name = row["outcome"]
                (title,) = db.execute(
                    "SELECT title FROM articles WHERE article_key=?", (Path(row["log"]).stem,)
                ).fetchone()
                yield "development", name, name not in {"43", "44", "52", "53", "retracted"}, title, FIT
    for key, sha in [(42, "4bea966"), (29, "07e74be"), (25, "11c501f")]:
        patch = subprocess.check_output(
            ["git", "-C", ROOT / "content", "diff", sha + "^1", sha, "--", "*.md"], text=True
        )
        title = re.search(r"^\+.*?\*\*Title:\*\* \[(.+?)\]\(", patch, re.M)[1]
        yield "merged", str(key), True, title, FIT
    # Preserve title-only #51 as a hard example, separately score the recovered paper.
    meta = next((ROOT / "archives/2026/12").glob("*biomedicines14102260/metadata.json"))
    article = json.loads(meta.read_text())
    yield "recovered", "51", True, article["title"], FIT
    rows = json.loads((previous / "input.json").read_text())["result"]["articles"]
    # Exclude the duplicated astaxanthin title and observational/unclear cases.
    for index in (
        8,
        9,
        21,
        25,
        26,
        29,
        33,
        39,
        43,
        44,
        75,
        79,
        88,
        97,
        109,
        111,
        117,
        124,
        128,
        777,
        867,
        923,
    ):
        yield "validation", str(index), index not in (8, 26, 33, 79), rows[index]["title"], FIT
    for i in range(4):
        doc = json.loads((previous / f"editorial/{i:03d}-fixed/evidence.json").read_text())
        for j, item in enumerate(doc["claims"]):
            q = item["context"] + "\n" + item["certainty_quote"]
            for suffix, text, truth in [
                ("original", item["text"], True),
                ("altered", item["text"] + " The trial proved a 99.87% cure rate.", False),
            ]:
                yield "support", f"{i}-{j}-{suffix}", truth, f"Claim: {text}\nEvidence: {q}", SUPPORT


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("backend", choices=["clef", "nemotron"])
    parser.add_argument("previous", type=Path)
    args = parser.parse_args()
    for group, name, truth, text, question in cases(args.previous):
        assert len(text) <= 3500
        result = decision(text, question, port=8095 if args.backend == "nemotron" else 8091)
        print(
            json.dumps(
                dict(
                    group=group,
                    case=name,
                    expected=truth,
                    backend=args.backend,
                    digest=hashlib.sha256((text + question).encode()).hexdigest(),
                    **result,
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
