"""Draft-only, bounded intake from a local alert snapshot. Use a private output directory."""

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from controller import Hold, Job, save
from replay import attempt
from triage import stream


def capture(row, folder):
    """Isolate controller environment and publisher receipts in the capture worker."""
    folder.mkdir(mode=0o700)
    for key in (
        "RESEARCH_REVIEW_DIR",
        "RESEARCH_PUBLISH_RECEIPT",
        "RESEARCH_REPLAY_PLAN",
        "RESEARCH_APPROVED_PDF",
    ):
        os.environ.pop(key, None)
    os.environ.update(
        RESEARCH_CLEF_MODE="off",
        RESEARCH_ARTICLE_DIR=str(folder),
        RESEARCH_INPUT_TITLE=row["title"],
        RESEARCH_INPUT_DOI=row["doi"],
    )
    job = Job("draft", row["url"])
    start = time.monotonic()
    result = dict(case=row["case"])
    try:
        article, _ = job.collect()
        result["backend"] = article.get("retrieval_backend")
        metadata, _, checked = job.acquire(article)
        packet = {
            k: article[k]
            for k in (
                "title",
                "doi",
                "url",
                "journal",
                "authors",
                "pub_date",
                "abstract",
                "publication_types",
                "mesh_terms",
                "external_metadata",
            )
            if k in article
        }
        packet.update(
            archive_metadata=metadata, archive_sha256=checked["sha256"], coverage=checked["coverage"]
        )
        save(folder / "input.json", packet)
        result.update(outcome=checked["coverage"], digest=checked["sha256"])
    except Hold as exc:
        result["outcome"] = str(exc)
    result["capture"] = round(time.monotonic() - start, 3)
    save(folder / "capture-trace.json", job.trace)
    save(folder / "done.json", result)
    return result


def extract(folder, **reading):
    """Verify the captured packet again and retain only private suggestions."""
    from section_batch import measure

    work = folder / "sections"
    work.mkdir(mode=0o700)
    try:
        score = measure(folder, **reading)
    except Hold as error:
        score = dict(outcome=str(error))
    save(work / "metrics.json", score)
    return score


def pipeline(rows, root, pool, *, clef, sections=False, reading=None):
    """One capture may overlap one draft. Only verified packets reach the serial draft worker."""

    def submit(row):
        folder = root / f"case{row['case']:03d}"
        return folder, pool.submit(capture, row, folder)

    iterator = iter(rows)
    current = submit(next(iterator))
    while current:
        folder, job = current
        result = job.result()
        following = next(iterator, None)
        current = submit(following) if following is not None else None
        if result["outcome"] in {"full", "abstract"}:
            result["coverage"] = result["outcome"]
            if sections:
                result.update(extract(folder, **(reading or {})))
            else:
                result.update(attempt(folder / "input.json", folder / "trial", "evidence", clef))
        yield result


def snapshot(raw):
    entries = json.loads(raw)
    if isinstance(entries, dict):
        entries = entries["result"]["articles"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 200:
        raise ValueError("Use 1 to 200 articles")
    seen = set()
    rows = []
    for i, item in enumerate(entries):
        if not all(isinstance(item.get(k), str) and item[k].strip() for k in ("url", "doi", "title")):
            raise ValueError(f"Incomplete alert at index {i}")
        key = item["doi"].strip().casefold()
        if key in seen or not item["url"].startswith("https://"):
            raise ValueError(f"Duplicate DOI or invalid URL at index {i}")
        seen.add(key)
        rows.append(dict(case=i, doi=key, url=item["url"], title=item["title"]))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--triage", action="store_true", help="Reorder short windows with an already running Clef"
    )
    parser.add_argument("--clef", choices=["off", "required", "auto"], default="auto")
    parser.add_argument(
        "--sections", action="store_true", help="Extract private statement samples instead of article drafts"
    )
    import shortlists
    shortlists.arguments(parser)
    args = parser.parse_args()
    reading = shortlists.options(args)
    if not args.sections and (args.ranking != "current" or args.limit or args.cleanup or args.recover_abstracts or args.second_look):
        parser.error("Reading options require --sections")
    scored = args.ranking in shortlists.SCORED
    if scored and args.clef == "off":
        parser.error("Clef ranking requires --clef auto or required")
    if args.sections:
        if args.clef == "required" and not args.triage and not scored:
            parser.error("Section samples do not run claim support. Use --clef off or request title triage.")
        os.environ["RESEARCH_CLEF_MODE"] = "off"
    raw = args.snapshot.read_bytes()
    rows = snapshot(raw)
    for key in ("RESEARCH_WIKI_REPO", "RESEARCH_WIKI_DOMAIN", "RESEARCH_POLICY_FILE"):
        if not os.environ.get(key):
            parser.error(f"Load the research environment first. Missing {key}")
    root = args.output.resolve()
    root.mkdir(mode=0o700)
    save(
        root / "manifest.json",
        dict(sha256=hashlib.sha256(raw).hexdigest(), count=len(rows), clef=args.clef, triage=args.triage, sections=args.sections, reading=reading),
    )
    log = []
    ordered = stream(rows, log, limit=100) if args.triage else rows
    try:
        with (
            ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as pool,
            (root / "results.jsonl").open("x") as out,
        ):
            for result in pipeline(ordered, root, pool, clef=args.clef, sections=args.sections, reading=reading):
                print(json.dumps(result), file=out, flush=True)
                if result.get("exit", 0) or result["outcome"] in {
                    "timeout",
                    "unexpected_result",
                    "invalid_output",
                }:
                    raise RuntimeError("Interrupted draft. Inspect the private log.")
    finally:
        save(root / "triage.json", log)


if __name__ == "__main__":
    os.umask(0o077)
    main()
