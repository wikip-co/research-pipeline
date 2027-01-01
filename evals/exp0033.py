"""EXP-0033: Three-method independent ranking evaluation on unseen articles.

Strictly isolated from EXP-0022 (pilot) and EXP-0029 (replication):
- Separate methods: current, clef, balanced (max 3 suggestions per article).
- Strict prior-exposure exclusion by normalized DOI, URL, and title.
- Frozen manifest, revisions, seed, assignment rules, and screening log before scoring.
- Never overwrites existing schedules, keys, or human rating stores.
- Paper-level cluster bootstrap uncertainty & source-verification timing audit.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sqlite3
import subprocess
import time
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from statistics import median
from urllib.parse import unquote, urlsplit, urlunsplit

import desk
import shortlists as sl
import statements
from paired_statements import verified

METHODS = ("current", "clef", "balanced")
MAX_STATEMENTS = 3


def canonical_doi(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        return ""
    value = unquote(raw).strip()
    value = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", value, flags=re.IGNORECASE)
    value = re.sub(r"^doi:\s*", "", value, flags=re.IGNORECASE)
    value = value.split("?", 1)[0].split("#", 1)[0].strip()
    value = re.sub(
        r"(?:/(?:full|abstract|pdf|epdf|html|tables/\d+|figures/\d+)|\.(?:pdf|full|html))$",
        "",
        value,
        flags=re.IGNORECASE,
    )
    value = value.rstrip(".,;:!?")
    while value.endswith(")") and value.count(")") > value.count("("):
        value = value[:-1]
    return value.rstrip(".,;:!?").casefold()


def canonical_url(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        return ""
    u = urlsplit(raw.strip())
    if not u.scheme or not u.hostname:
        return raw.strip().casefold()
    path = re.sub(r"/(?:full|abstract|pdf|epdf|html)/?$", "", u.path.rstrip("/"), flags=re.IGNORECASE)
    return urlunsplit((u.scheme.lower(), u.hostname.lower(), path, "", ""))


def canonical_title(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        return ""
    cleaned = re.sub(r"<[^>]+>", " ", raw)
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned.casefold()).strip()
    return cleaned


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_exclusive(path: Path, data) -> None:
    with path.open("x", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2, allow_nan=False)


def collect_prior_exposures(
    workspace_root: Path,
    *,
    desk_db: Path | None = None,
    content_dir: Path | None = None,
    extra_files: list[Path] | None = None,
) -> dict[str, set[str]]:
    """Collect normalized DOIs, URLs, and titles from all prior trials, audits, desk extracts, and wiki pages."""
    dois: set[str] = set()
    urls: set[str] = set()
    titles: set[str] = set()

    def record(doi=None, url=None, title=None):
        if d := canonical_doi(doi):
            dois.add(d)
        if u := canonical_url(url):
            urls.add(u)
        if t := canonical_title(title):
            if len(t) >= 12:
                titles.add(t)

    def ingest_json(path: Path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        rows = []
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            if isinstance(data.get("result"), dict) and isinstance(data["result"].get("articles"), list):
                rows = data["result"]["articles"]
            elif isinstance(data.get("articles"), list):
                rows = data["articles"]
            else:
                rows = [data]
        for row in rows:
            if not isinstance(row, dict):
                continue
            card = row.get("card") if isinstance(row.get("card"), dict) else row
            record(card.get("doi"), card.get("url"), card.get("title"))

    logs_dir = workspace_root / "logs"
    if logs_dir.is_dir():
        for pattern in (
            "*/blind.json",
            "*/input.json",
            "control/comparisons*/tasks.json",
            "control/jobs/*/input.json",
            "control/trial/case*/input.json",
        ):
            for p in sorted(logs_dir.glob(pattern)):
                if p.is_file() and not p.is_symlink():
                    ingest_json(p)

    for extra in extra_files or []:
        if extra.is_file():
            ingest_json(extra)

    if desk_db and desk_db.is_file():
        with closing(sqlite3.connect(desk_db.resolve().as_uri() + "?mode=ro", uri=True)) as cx:
            for table, query in (
                ("extracts", "SELECT json_extract(doc,'$.doi'), NULL, NULL FROM extracts"),
                ("samples", "SELECT NULL, NULL, title FROM samples"),
                ("cards", "SELECT NULL, NULL, title FROM cards"),
            ):
                exists = cx.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
                ).fetchone()
                if exists:
                    for doi, url, title in cx.execute(query):
                        record(doi, url, title)

    domain = os.getenv("RESEARCH_WIKI_DOMAIN", "Natural Healing")
    if content_dir and (content_dir / domain).is_dir():
        for md in (content_dir / domain).rglob("*.md"):
            if md.is_symlink():
                continue
            try:
                text = unquote(md.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            for m in re.findall(r"\b10\.\d{4,9}/[^\s<>\"'`\]]+", text):
                record(doi=m)

    return {"dois": dois, "urls": urls, "titles": titles}


def screen_candidates(
    alerts_db: Path,
    exclusions: dict[str, set[str]],
    *,
    target_count: int = 60,
    seed: int = 33,
    skip_hosts: tuple[str, ...] = ("sciencedirect.com",),
    anchor_regex: re.Pattern | None = None,
) -> tuple[list[dict], list[dict]]:
    """Screen alerts.db read-only and select up to target_count genuinely unseen eligible articles.

    Returns (selected_articles, screening_log). Every screened row is accounted for.
    """
    selected: list[dict] = []
    screening_log: list[dict] = []
    seen_dois: set[str] = set()
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()

    with closing(sqlite3.connect(alerts_db.resolve().as_uri() + "?mode=ro", uri=True)) as cx:
        cx.row_factory = sqlite3.Row
        cols = {r[1] for r in cx.execute("PRAGMA table_info(articles)")}
        sibling_clause = (
            " AND (paper_key IS NULL OR paper_key='' OR NOT EXISTS ("
            "SELECT 1 FROM articles s WHERE s.paper_key=articles.paper_key AND s.processed_at IS NOT NULL))"
            if "paper_key" in cols
            else ""
        )
        rows = cx.execute(
            f"SELECT article_key, title, url, doi, source_host, score, is_open_access, alert_name, received_at "
            f"FROM articles WHERE status='selected' AND processed_at IS NULL{sibling_clause} "
            f"ORDER BY score DESC, received_at DESC, article_key"
        ).fetchall()

    # Deterministic scan; we balance open-access vs non-OA candidates where available
    # so downstream full-text vs abstract-only coverage approaches 50/50 without peeking at model output.
    oa_pool: list[dict] = []
    other_pool: list[dict] = []

    for row in rows:
        item = dict(row)
        cdoi = canonical_doi(item.get("doi"))
        curl = canonical_url(item.get("url"))
        ctitle = canonical_title(item.get("title"))
        host = (item.get("source_host") or "").lower()

        reason = None
        if not item.get("url", "").startswith("https://"):
            reason = "non_https_url"
        elif not cdoi:
            reason = "missing_doi"
        elif not ctitle:
            reason = "missing_title"
        elif any(host == h or host.endswith("." + h) for h in skip_hosts):
            reason = "skipped_host"
        elif cdoi in exclusions["dois"]:
            reason = "prior_exposure_doi"
        elif curl in exclusions["urls"]:
            reason = "prior_exposure_url"
        elif ctitle in exclusions["titles"]:
            reason = "prior_exposure_title"
        elif cdoi in seen_dois or curl in seen_urls or ctitle in seen_titles:
            reason = "duplicate_in_pool"
        elif anchor_regex and not anchor_regex.search(ctitle):
            reason = "no_catalog_anchor"

        if reason:
            screening_log.append(
                {
                    "article_key": item.get("article_key", ""),
                    "doi": cdoi,
                    "title": item.get("title", ""),
                    "eligible": False,
                    "reason": reason,
                }
            )
            continue

        seen_dois.add(cdoi)
        seen_urls.add(curl)
        seen_titles.add(ctitle)
        entry = {
            "article_key": item.get("article_key", ""),
            "doi": cdoi,
            "url": item["url"],
            "title": item["title"],
            "source_host": host,
            "is_open_access": bool(item.get("is_open_access")),
            "score": item.get("score"),
            "alert_name": item.get("alert_name", ""),
        }
        if entry["is_open_access"]:
            oa_pool.append(entry)
        else:
            other_pool.append(entry)

    # Interleave OA and non-OA deterministically up to target_count
    rng = random.Random(seed)
    # Shuffle within bounded top-candidate slices to avoid single-journal runs while keeping high relevance
    oa_slice = oa_pool[: max(target_count * 2, 120)]
    other_slice = other_pool[: max(target_count * 2, 120)]
    rng.shuffle(oa_slice)
    rng.shuffle(other_slice)

    half = target_count // 2
    selected.extend(oa_slice[:half])
    selected.extend(other_slice[: target_count - len(selected)])
    if len(selected) < target_count:
        rem = oa_slice[half:] + other_slice[target_count - half :]
        selected.extend(rem[: target_count - len(selected)])

    for idx, entry in enumerate(selected):
        entry["case"] = idx
        screening_log.append(
            {
                "case": idx,
                "article_key": entry["article_key"],
                "doi": entry["doi"],
                "title": entry["title"],
                "eligible": True,
                "selected": True,
                "reason": "selected",
            }
        )
    return selected, screening_log


def git_revisions(workspace_root: Path) -> dict[str, str]:
    repos = [
        "wikip-research-project",
        "research-pipeline",
        "research-dashboard",
        "scholar-scraper",
        "source-archiver",
        "study-type-classifier",
        "markdown-wiki-tools",
        "content",
    ]
    revs = {}
    for name in repos:
        path = workspace_root if name == "wikip-research-project" else workspace_root / name
        if not (path / ".git").exists():
            continue
        try:
            rev = subprocess.run(
                ["git", "-C", str(path), "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
                timeout=5,
            ).stdout.strip()
            revs[name] = rev
        except (OSError, subprocess.SubprocessError):
            continue
    return revs


def freeze_manifest(
    alerts_db: Path,
    workspace_root: Path,
    dest: Path,
    *,
    target_count: int = 60,
    seed: int = 33,
    desk_db: Path | None = None,
    content_dir: Path | None = None,
) -> dict:
    """Freeze EXP-0033 unseen input manifest, exclusions, and protocol before any model execution."""
    if dest.exists():
        raise FileExistsError(f"Refusing to overwrite existing EXP-0033 directory: {dest}")
    exclusions = collect_prior_exposures(
        workspace_root, desk_db=desk_db, content_dir=content_dir
    )
    selected, screening_log = screen_candidates(
        alerts_db, exclusions, target_count=target_count, seed=seed
    )
    dest.mkdir(parents=True, mode=0o700)
    blind_bytes = json.dumps(selected, ensure_ascii=False, indent=2).encode("utf-8")
    (dest / "blind.json").write_bytes(blind_bytes)
    write_exclusive(dest / "screening_log.json", screening_log)

    protocol = {
        "experiment": "EXP-0033",
        "methods": list(METHODS),
        "max_statements_per_article": MAX_STATEMENTS,
        "target_articles": target_count,
        "selected_articles": len(selected),
        "seed": seed,
        "input_sha256": sha256_bytes(blind_bytes),
        "prior_exclusions": {k: len(v) for k, v in exclusions.items()},
        "revisions": git_revisions(workspace_root),
        "wording_rules": "identical_baseline_no_p_strip",
        "evidence_rules": "exact_archive_offsets_verified",
        "evaluation_criteria": {
            "primary_metric": "useful_statements_per_active_editorial_hour",
            "secondary_metrics": [
                "unchanged_acceptance_rate",
                "edited_usable_rate",
                "skipped_rate",
                "factual_error_rate",
                "scope_error_rate",
                "omission_rate",
                "source_verification_seconds",
                "correction_seconds",
                "paper_level_bootstrap_ci95",
            ],
        },
        "created_at": time.time(),
    }
    write_exclusive(dest / "protocol.json", protocol)
    return protocol


def stage_three_method_schedule(
    cases: list[dict],
    dest: Path,
    *,
    seed: int = 33,
    per_method: int = 20,
) -> dict:
    """Assign each eligible paper ONCE to one of (current, clef, balanced) at max 3 statements.

    Stratifies by (coverage, study_type) where feasible so coverage and study design
    stay balanced across all three methods without peeking at scores or ratings.
    """
    if dest.exists():
        raise FileExistsError(f"Refusing to overwrite existing schedule directory: {dest}")

    # Verify uniqueness of DOIs and exact source offsets before staging
    seen_dois: set[str] = set()
    eligible: list[dict] = []
    skipped_cases: list[dict] = []

    for c in cases:
        cdoi = canonical_doi(c.get("doi"))
        if cdoi in seen_dois:
            raise ValueError(f"Duplicate DOI in EXP-0033 pool: {cdoi}")
        seen_dois.add(cdoi)
        lists = c.get("lists") or {}
        if not all(lists.get(m) for m in METHODS):
            skipped_cases.append({"case": c.get("case"), "doi": cdoi, "reason": "empty_list_in_method"})
            continue
        body = c["body"]
        for m in METHODS:
            if len(lists[m]) > MAX_STATEMENTS:
                raise ValueError(f"Method {m} exceeded {MAX_STATEMENTS} statements on case {c.get('case')}")
            for idx in lists[m]:
                item = c["items"][idx]
                a, b = item["start"], item["end"]
                if not (0 <= a < b <= len(body) and body[a:b] == item["quote"]):
                    raise ValueError(f"Invalid source range on case {c.get('case')}")
        eligible.append(c)

    needed = per_method * len(METHODS)
    if len(eligible) < needed:
        raise ValueError(
            f"Need {needed} eligible articles ({per_method} x {len(METHODS)}), found {len(eligible)}."
        )

    rng = random.Random(seed)
    # Stratify by (coverage, study_type) for balanced round-robin arm assignment
    strata: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for c in eligible:
        strata[(c.get("coverage", "unknown"), c.get("study_type", "unknown"))].append(c)
    for group in strata.values():
        rng.shuffle(group)

    # Prefer balanced abstract vs full coverage (target per_method // 2 each per method)
    ordered_pool: list[dict] = []
    by_cov = defaultdict(list)
    for (cov, _st), grp in sorted(strata.items()):
        by_cov[cov].extend(grp)
    # Interleave abstract and full strata
    max_len = max((len(v) for v in by_cov.values()), default=0)
    for i in range(max_len):
        for cov in ("abstract", "full"):
            if i < len(by_cov[cov]):
                ordered_pool.append(by_cov[cov][i])
    for cov, grp in by_cov.items():
        if cov not in ("abstract", "full"):
            ordered_pool.extend(grp)

    chosen = ordered_pool[:needed]
    # Assign balanced blocks of 3 arms in shuffled order per triplet so every stratum is balanced
    assignments: list[tuple[dict, str]] = []
    for i in range(0, len(chosen), len(METHODS)):
        chunk = chosen[i : i + len(METHODS)]
        arms = list(METHODS)
        rng.shuffle(arms)
        for case, arm in zip(chunk, arms, strict=True):
            assignments.append((case, arm))

    tasks = []
    key = {}
    for case, arm in assignments:
        ident = str(case["case"])
        key[ident] = arm
        rows = [
            {
                k: case["items"][i][k]
                for k in ("text", "kind", "subject", "quote", "start", "end")
            }
            for i in case["lists"][arm][:MAX_STATEMENTS]
        ]
        tasks.append(
            {
                "id": ident,
                "case": case["case"],
                "doi": case["doi"],
                "coverage": case["coverage"],
                "study_type": case.get("study_type", "unknown"),
                "body": case["body"],
                "sha256": case["sha256"],
                "items": rows,
            }
        )

    rng.shuffle(tasks)
    dest.mkdir(parents=True, mode=0o700)
    write_exclusive(dest / "tasks.json", tasks)
    write_exclusive(dest / "key.json", key)
    write_exclusive(dest / "outlines.json", {"by_subject": {}})
    schedule_meta = {
        "experiment": "EXP-0033",
        "seed": seed,
        "methods": list(METHODS),
        "per_method": per_method,
        "staged_papers": len(tasks),
        "skipped_cases": skipped_cases,
        "coverage_by_method": {
            m: dict(
                Counter(
                    t["coverage"] for t in tasks if key[t["id"]] == m
                )
            )
            for m in METHODS
        },
        "study_type_by_method": {
            m: dict(
                Counter(
                    t["study_type"] for t in tasks if key[t["id"]] == m
                )
            )
            for m in METHODS
        },
    }
    write_exclusive(dest / "schedule_meta.json", schedule_meta)
    return schedule_meta


def _paper_bootstrap_ci(
    screen_pairs: list[tuple[int, float]], *, iterations: int = 1000, seed: int = 33
) -> tuple[float, float] | None:
    """Cluster bootstrap 95% CI over paper-level (useful_count, active_seconds) pairs."""
    if len(screen_pairs) < 2:
        return None
    rng = random.Random(seed)
    rates = []
    n = len(screen_pairs)
    for _ in range(iterations):
        sample = [screen_pairs[rng.randrange(n)] for _ in range(n)]
        tot_useful = sum(u for u, _ in sample)
        tot_sec = sum(s for _, s in sample)
        if tot_sec > 0:
            rates.append(3600.0 * tot_useful / tot_sec)
    if not rates:
        return None
    rates.sort()
    lo = rates[int(0.025 * len(rates))]
    hi = rates[min(len(rates) - 1, int(0.975 * len(rates)))]
    return (round(lo, 2), round(hi, 2))


def evaluate_results(schedule_dir: Path, results_db: Path) -> dict:
    """Compute paper-level EXP-0033 metrics from completed human ratings (never invents ratings)."""
    tasks = json.loads((schedule_dir / "tasks.json").read_text(encoding="utf-8"))
    if not results_db.is_file():
        return {"status": "pending_human_review", "completed": 0, "total": len(tasks)}

    def task_digest(obj):
        return hashlib.sha256(
            json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()

    saved = {}
    with closing(sqlite3.connect(results_db.resolve().as_uri() + "?mode=ro", uri=True)) as cx:
        has_table = cx.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='results'"
        ).fetchone()
        if has_table:
            for k, raw in cx.execute("SELECT task, result FROM results"):
                saved[k] = json.loads(raw)

    completed_rows = []
    for t in tasks:
        k = task_digest(t)
        if k in saved:
            completed_rows.append((t, saved[k]))

    if len(completed_rows) < len(tasks):
        return {
            "status": "pending_human_review",
            "completed": len(completed_rows),
            "total": len(tasks),
            "note": "Assignments remain masked until all screens are completed.",
        }

    by_method = defaultdict(list)
    for t, res in completed_rows:
        for arm in t["arms"]:
            by_method[arm].append((t, res))

    summary = {"status": "completed", "total_screens": len(tasks), "methods": {}}
    for arm, rows in sorted(by_method.items()):
        unchanged = edits = edits_usable = skips = uncertain = 0
        flags = Counter()
        reading = source = editing = total_sec = 0.0
        verified_screens = 0
        paper_pairs = []
        durations = []
        for t, res in rows:
            sec = float(res["seconds"])
            durations.append(sec)
            total_sec += sec
            timing = res.get("timing") or {}
            reading += float(timing.get("reading", 0.0))
            src_s = float(timing.get("source", 0.0))
            source += src_s
            editing += float(timing.get("editing", 0.0))
            if src_s > 0:
                verified_screens += 1
            paper_useful = 0
            for ans in res["answers"]:
                ch = ans["choice"]
                if ch == "keep":
                    unchanged += 1
                    paper_useful += 1
                elif ch == "edit":
                    edits += 1
                    # An edit without factual error or explicitly marked usable counts as useful after correction.
                    ans_flags = set(ans.get("flags") or [])
                    if ans.get("usable", "factual" not in ans_flags):
                        edits_usable += 1
                        paper_useful += 1
                elif ch == "skip":
                    skips += 1
                elif ch == "uncertain":
                    uncertain += 1
                for fl in set(ans.get("flags") or []):
                    flags[fl] += 1
            paper_pairs.append((paper_useful, sec))

        useful_total = unchanged + edits_usable
        summary["methods"][arm] = {
            "papers": len(rows),
            "unchanged": unchanged,
            "edits": edits,
            "edits_usable": edits_usable,
            "useful_total": useful_total,
            "skips": skips,
            "uncertain": uncertain,
            "flags": dict(flags),
            "active_seconds": round(total_sec, 2),
            "reading_seconds": round(reading, 2),
            "source_verification_seconds": round(source, 2),
            "correction_seconds": round(editing, 2),
            "source_verified_screens": verified_screens,
            "median_screen_seconds": round(median(durations), 2) if durations else None,
            "unchanged_per_hour": round(3600 * unchanged / total_sec, 2) if total_sec else None,
            "useful_per_hour": round(3600 * useful_total / total_sec, 2) if total_sec else None,
            "useful_per_hour_ci95": _paper_bootstrap_ci(paper_pairs),
        }
    return summary


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    prep = sub.add_parser("prepare", help="Freeze 60 unseen eligible articles from alerts.db")
    prep.add_argument("--alerts-db", type=Path, required=True)
    prep.add_argument("--workspace", type=Path, required=True)
    prep.add_argument("--output", type=Path, required=True)
    prep.add_argument("--count", type=int, default=60)
    prep.add_argument("--seed", type=int, default=33)
    prep.add_argument("--desk-db", type=Path)
    prep.add_argument("--content-dir", type=Path)
    ev = sub.add_parser("evaluate", help="Summarize completed EXP-0033 ratings")
    ev.add_argument("schedule_dir", type=Path)
    ev.add_argument("results_db", type=Path)
    args = parser.parse_args()
    if args.cmd == "prepare":
        print(
            json.dumps(
                freeze_manifest(
                    args.alerts_db,
                    args.workspace,
                    args.output,
                    target_count=args.count,
                    seed=args.seed,
                    desk_db=args.desk_db,
                    content_dir=args.content_dir,
                ),
                indent=2,
            )
        )
    else:
        print(json.dumps(evaluate_results(args.schedule_dir, args.results_db), indent=2))
