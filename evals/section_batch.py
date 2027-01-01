"""Private extraction benchmark over intake captures. Never calls a publisher."""

import argparse
import json
import os
from pathlib import Path
import re
import time

import statements
import shortlists
from controller import Job, Hold, check_source, local_json, normalized, save


def prepare(capture, work):
    packet = json.loads((capture / "input.json").read_text())
    check_source(packet)
    if not packet.get("archive_sha256") or not packet.get("doi"):
        raise Hold("identity_review")
    job = Job("draft", packet["url"])
    job.root = work
    body, receipt = job.verify_archive(packet, packet["archive_metadata"])
    if receipt["coverage"] != packet["coverage"]:
        raise Hold("coverage_changed")
    packet["body_markdown"] = normalized(body.read_text())
    save(work / "packet.json", packet)
    return packet


FRAME = re.compile(
    r"^(?:(?:the|this) (?:authors?|researchers|paper|study|results|findings)\b"
    r"|according to\b|based on (?:the |this )?(?:study|research|paper)\b"
    r"|it (?:has been|was) (?:reported|suggested|observed)\b)",
    re.I,
)


def measure(folder, complete=local_json, **reading):
    start = time.monotonic()
    packet = prepare(folder, folder / "sections")
    doc = statements.build(folder / "sections", complete, **reading)
    items = doc["items"]
    if any(packet["body_markdown"][i["start"] : i["end"]] != i["quote"] for i in items):
        raise Hold("span_error")
    save(folder / "sections" / "suggestions.json", doc)
    return dict(
        outcome="suggestions" if items else "empty",
        coverage=packet["coverage"],
        inspected=doc["inspected"],
        invalid=doc["rejected"],
        **({"recovery": dict(doc["recovery"])} if "recovery" in doc else {}),
        subjects=len({i["subject"].casefold() for i in items}),
        count=len(items),
        highlighted=sum(i["highlight"] for i in items),
        introductions=sum(i["section"] == "Introduction" for i in items),
        reporting_frames=sum(bool(FRAME.search(i["text"])) for i in items),
        seconds=round(time.monotonic() - start, 2),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--count", type=int, required=True, choices=range(1, 201), metavar="1..200"
    )
    parser.add_argument(
        "--wait", type=int, default=0, help="Seconds to wait for each pending capture"
    )
    shortlists.arguments(parser)
    args = parser.parse_args()
    requested = (
        shortlists.options(args)
        if args.ranking != "current"
        or args.limit
        or args.cleanup
        or args.second_look
        or args.recover_abstracts
        else {}
    )
    os.umask(0o077)
    os.environ.setdefault("LOCAL_LLM_MODEL", "qwen4-35b-a3b")
    for number in range(args.count):
        folder = args.root.resolve() / f"case{number:03d}"
        work = folder / "sections"
        done = folder / "done.json"
        deadline = time.monotonic() + args.wait
        while (
            not done.exists()
            and not (folder / "failure").exists()
            and time.monotonic() < deadline
        ):
            time.sleep(2)
        if not done.exists():
            print(json.dumps(dict(case=number, outcome="missing_capture")), flush=True)
            continue
        capture = json.loads(done.read_text())
        if capture["case"] != number:
            raise ValueError("Capture number mismatch")
        if capture["outcome"] not in ("abstract", "full"):
            result = dict(outcome=capture["outcome"])
        elif (work / "metrics.json").exists():
            result = json.loads((work / "metrics.json").read_text())
            if {k: v for k, v in result.get("reading", {}).items() if v} != {
                k: v for k, v in requested.items() if v
            }:
                raise ValueError("Reading options changed. Use a fresh private batch.")
        else:
            work.mkdir(mode=0o700)
            try:
                result = measure(folder, **requested)
            except Hold as error:
                result = dict(outcome=str(error))
            if requested:
                result["reading"] = requested
            save(work / "metrics.json", result)
        print(json.dumps(dict(case=number, **result)), flush=True)


if __name__ == "__main__":
    main()
