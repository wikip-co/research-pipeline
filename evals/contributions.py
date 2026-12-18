"""Dry-run one verified archive against distinct existing pages. No publication or queue writes."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import background
from replay import attempt

RETRY = {
    "evidence_declined",
    "evidence_format",
    "evidence_reference",
    "secondary_only",
    "duplicate_outcome",
    "subsection_review",
    "missing_outcome",
    "validation_review",
    "evidence_review",
    "support_review",
    "null_direction",
    "contrast_review",
    "markup_review",
}

STOP = {
    "identity_review",
    "retraction",
    "preprint",
    "editorial_notice",
    "metadata_review",
    "already_cited",
    "clef_unavailable",
    "invalid_output",
    "tool_error",
    "timeout",
}


def targets(packet, candidates, used):
    if packet.get("coverage") != "full":
        return []
    return list(
        dict.fromkeys(
            page["path"]
            for page, _ in background.choices_for(packet["body_markdown"], candidates)
            if page["path"] not in used
        )
    )


def read(path):
    return json.loads(path.read_bytes())


def run(source, root, *, extra=2, clef="required", recover=False):
    if not 0 <= extra <= 3:
        raise ValueError("Up to three extra targets")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    root.mkdir(mode=0o700)
    first = root / "primary"
    rows = []
    seen = set()
    with (root / "results.jsonl").open("x") as log:

        def process(folder, path=None, *, retry=False):
            options = {"recovery": True} if retry else {}
            result = attempt(
                source, folder, "evidence", clef, background_target=path, **options
            )
            if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
                raise ValueError("Source changed")
            if result["outcome"] == "candidate":
                plan = read(folder / "plan.json")
                target = plan["target_path"]
                if target in seen or (
                    path
                    and (
                        path != target
                        or any(
                            b["claim_kind"] != "background_fact"
                            for b in plan["bullets"]
                        )
                    )
                ):
                    raise ValueError("Unexpected or repeated target")
                seen.add(target)
                result["basis"] = plan["bullets"][0]["claim_kind"]
            result.update(folder=folder.name, input_sha256=digest)
            rows.append(result)
            print(json.dumps(result), file=log, flush=True)
            return result

        primary = process(first)
        if (
            recover
            and primary["outcome"] in RETRY
            and (first / "selection.json").exists()
        ):
            alternative = process(root / "recovery", retry=True)
            if alternative["outcome"] in STOP:
                return rows
        if (
            extra
            and primary["outcome"] not in STOP
            and (first / "candidates.json").exists()
            and (first / "packet.json").exists()
        ):
            packet = read(
                first / "initial-packet.json"
                if (first / "initial-packet.json").is_file()
                else first / "packet.json"
            )
            pages = targets(packet, read(first / "candidates.json"), seen)
            for i, path in enumerate(pages[:extra]):
                row = process(root / f"background-{i + 1}", path)
                if row["outcome"] in STOP:
                    break
    return rows


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--extra", type=int, default=2, choices=range(4))
    parser.add_argument(
        "--recover",
        action="store_true",
        help="Try an alternate selection once on eligible held primary drafts",
    )
    args = parser.parse_args()
    rows = run(args.packet, args.out, extra=args.extra, recover=args.recover)
    print(
        json.dumps(
            dict(
                attempts=len(rows),
                candidates=sum(r["outcome"] == "candidate" for r in rows),
            )
        )
    )
