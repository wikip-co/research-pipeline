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


def held_selection(source, previous):
    """Require a completed dry hold with the same verified bytes and a saved selection."""
    original = read(source)
    packet = read(previous / "packet.json")
    receipt = read(previous / "stdout.json")["result"]
    checked = read(previous / "verify.json")["result"]
    trace = read(previous / "trace.json")
    reason = receipt.get("disposition")
    if (reason not in RETRY or receipt.get("action") != "skip"
            or receipt.get("published") is not False or receipt.get("pr_url")
            or (previous / "review.json").exists()
            or not (previous / "selection.json").is_file()
            or not trace or trace[0].get("mode") != "draft"
            or trace[-1].get("step") != "hold" or trace[-1].get("reason") != reason
            or any(item.get("step") == "alternate_selection" for item in trace)
            or any(not original.get(k) or original[k] != packet.get(k)
                   for k in ("archive_sha256", "title", "doi", "url"))
            or checked.get("sha256") != original["archive_sha256"]):
        raise ValueError("Not an eligible matching primary hold")
    return reason


def run(source, root, *, extra=2, clef="required", recover=False, previous=None):
    if not 0 <= extra <= 3:
        raise ValueError("Up to three extra targets")
    if previous and (not recover or clef != "required"):
        raise ValueError("Existing holds require explicit recovery and full support checks")
    reason = held_selection(source, previous) if previous else None
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    root.mkdir(mode=0o700)
    first = previous or root / "primary"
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

        primary = {"outcome": reason} if previous else process(first)
        if (
            recover
            and primary["outcome"] in RETRY
            and (first / "selection.json").exists()
        ):
            alternative = process(root / "recovery", retry=True)
            if alternative["outcome"] in STOP or alternative.get("exit", 0):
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
    parser.add_argument("--from-hold", type=Path, help="Reuse a matching completed primary hold without rerunning it")
    parser.add_argument("--extra", type=int, default=2, choices=range(4))
    parser.add_argument(
        "--recover",
        action="store_true",
        help="Try an alternate selection once on eligible held primary drafts",
    )
    args = parser.parse_args()
    rows = run(args.packet, args.out, extra=args.extra, recover=args.recover, previous=args.from_hold)
    print(
        json.dumps(
            dict(
                attempts=len(rows),
                candidates=sum(r["outcome"] == "candidate" for r in rows),
            )
        )
    )
