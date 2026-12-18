"""Build offline review files and import editorial decisions into a separate draft folder."""

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import editorial

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from review import manifest

FIELDS = ("subsection", "text")


def load(folder, name):
    path = folder / (name + ".json")
    return editorial.load(path) if path.exists() else {}


def digest(folder):
    sha = hashlib.sha256(editorial.fingerprint(folder).encode())
    for name in (
        "records",
        "related",
        "background-source",
        "audit",
        "support",
        "retry-audit",
        "retry-support",
        "candidates",
    ):
        sha.update(json.dumps(load(folder, name), sort_keys=True).encode())
    return sha.hexdigest()


def card(folder, repo):
    data = editorial.review_card(folder)
    plan = load(folder, "plan")
    packet = load(folder, "packet")
    review = load(folder, "review")
    context = ""
    if data["kind"] == "candidate":
        target = plan["target_path"]
        if (
            not data["diff"]
            or review != manifest(packet, plan, review["base"], data["diff"])
            or review["target"] != target
            or review["archive_sha256"] != packet["archive_sha256"]
            or not any(c["path"] == target for c in load(folder, "candidates"))
        ):
            raise ValueError("Mismatched destination or source")
        # Read the frozen revision, never a model-supplied filesystem path.
        commit = review["base"]
        if not (len(commit) == 40 and all(c in "0123456789abcdef" for c in commit)):
            raise ValueError("Invalid revision")
        content = subprocess.check_output(
            ["git", "-C", repo, "show", f"{commit}:{target}"], text=True
        )
        anchor = content.find(plan["bullets"][0]["heading"])
        context = content[max(0, anchor - 180) : max(0, anchor) + 2200]
    related = load(folder, "related")
    if related:
        text = packet["body_markdown"]
        if related["archive_sha256"] != packet["archive_sha256"] or any(
            text[s["start"] : s["end"]] != s["quote"]
            for group in related["groups"]
            for s in group["hits"]
        ):
            raise ValueError("Invalid related passage")
    data.update(
        related=related,
        digest=digest(folder),
        context=context,
        source=load(folder, "evidence").get("claims", []),
        records=load(folder, "records").get("findings", []),
        background=load(folder, "background-source"),
        audit=load(folder, "retry-audit") or load(folder, "audit"),
        support=load(folder, "retry-support") or load(folder, "support"),
    )
    return data


def build(folders, repo, output):
    cards = [card(f, repo) for f in folders]
    if not cards or len({c["digest"] for c in cards}) != len(cards):
        raise ValueError("Empty or duplicate input")
    template = Path(__file__).with_name("desk.html").read_text()
    raw = (
        json.dumps(cards, ensure_ascii=True)
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    with output.open("x") as out:
        out.write(template.replace("/*CARDS*/", raw))


def revision(folder, row):
    key = digest(folder)
    if row["digest"] != key:
        raise ValueError("Stale source or draft")
    kind = editorial.kind(folder)
    choices = {
        "candidate": {"accept", "defer", "reject"},
        "hold": set(editorial.DECISIONS["hold"]),
    }
    seconds = row["seconds"]
    if (
        row["decision"] not in choices[kind]
        or type(seconds) not in (int, float)
        or not math.isfinite(seconds)
        or not 0 < seconds <= 86400
        or type(row["factual"]) is not bool
        or type(row["note"]) is not str
    ):
        raise ValueError("Invalid decision, timing or annotation")
    if kind == "hold":
        if row["claims"]:
            raise ValueError("Cannot revise a held source")
        return None, 0
    plan = deepcopy(load(folder, "plan"))
    changed = 0
    for b, update in zip(plan["bullets"], row["claims"], strict=True):
        if set(update) != set(FIELDS):
            raise ValueError("Only text and subsection edits are allowed")
        for k in FIELDS:
            if (
                not isinstance(update[k], str)
                or not update[k].strip()
                or any(c in update[k] for c in "\r\n")
            ):
                raise ValueError("Invalid field")
            changed += " ".join(update[k].split()) != " ".join(b[k].split())
            b[k] = update[k]
    if row["decision"] == "accept" and row["factual"] and not changed:
        raise ValueError("Flagged factual error requires a correction")
    return plan, changed


def ingest(folders, decisions, output):
    data = editorial.load(decisions)
    mapping = {digest(f): f for f in folders}
    rows = data["decisions"]
    if (
        data["version"] != 1
        or len(folders) != len(mapping)
        or not rows
        or len({r["digest"] for r in rows}) != len(rows)
    ):
        raise ValueError("Missing or duplicate decisions")
    checked = []
    for r in rows:
        f = mapping[r["digest"]]
        plan, n = revision(f, r)
        checked.append((f, r, plan, n))
    output.mkdir(mode=0o700)
    approved = unchanged = candidates = 0
    for i, (f, r, plan, n) in enumerate(checked):
        dest = output / str(i)
        dest.mkdir(mode=0o700)
        if digest(f) != r["digest"]:
            raise ValueError("Changed input")
        if plan:
            candidates += 1
            editorial.write(dest / "plan.json", plan)
            if n:
                editorial.corrected_hash(f, dest / "plan.json")
            editorial.write(dest / "packet.json", load(f, "packet"))
            if r["decision"] == "accept":
                approved += 1
                unchanged += not n
        editorial.write(dest / "decision.json", dict(r, changed_fields=n))
    seconds = sum(r["seconds"] for r in rows)
    summary = dict(
        reviewed=len(rows),
        pending=len(folders) - len(rows),
        candidates=candidates,
        editorial_acceptances=approved,
        unchanged=unchanged,
        active_seconds=seconds,
        flagged=sum(r["factual"] for r in rows),
        changed_fields=sum(n for _, _, _, n in checked),
        accepted_per_active_hour=round(3600 * approved / seconds, 2)
        if len(rows) == len(folders)
        else None,
        publication_authorized=False,
    )
    editorial.write(output / "summary.json", summary)
    return summary


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--repo", type=Path, default=os.getenv("RESEARCH_WIKI_REPO"))
    parser.add_argument("--import-decisions", type=Path)
    args = parser.parse_args()
    if args.import_decisions:
        print(json.dumps(ingest(args.folders, args.import_decisions, args.out)))
    elif args.repo:
        build(args.folders, args.repo, args.out)
    else:
        parser.error("Supply --repo or load the private research environment")
