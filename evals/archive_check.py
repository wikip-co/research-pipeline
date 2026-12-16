"""Repeat the December 11 archive and selection gates without drafting or publishing."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from controller import check_source, Hold, normalized
from decisions import FIT, decision


def check(meta):
    article = json.loads(meta.read_text())
    article["url"] = article["requested_source"]
    try:
        check_source(article)
    except Hold as exc:
        return {"result": str(exc)}
    with tempfile.TemporaryDirectory() as work:
        out = Path(work) / "text"
        proc = subprocess.run(["source-archiver", "verify", meta, "--text-out", out],
                              capture_output=True, text=True, timeout=60)
        if proc.returncode:
            return {"result": "unusable", "error": json.loads(proc.stderr)["error"]}
        coverage = json.loads(proc.stdout)["result"]["coverage"]
        if coverage != "full":
            return {"result": coverage}
        source = article["title"] + "\n" + normalized(out.read_text())[:3000]
        score = decision(source, FIT)
        return {"result": "candidate" if score["p"] >= .5 else "scope_review", **score}


def main(root):
    records = {}
    with (root / "review-2026-12-11/evidence.csv").open() as f:
        for row in csv.DictReader(f):
            if row["archive_metadata"]:
                records[row["outcome"]] = check(root / row["archive_metadata"])
    for name, pattern in (("47-recovered", "*250159"), ("51-journal", "*14102260")):
        records[name] = check(next((root / "archives/2026/12").glob("20261215" + pattern + "/metadata.json")))
    print(json.dumps(records, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
