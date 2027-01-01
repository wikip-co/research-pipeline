"""Tests for EXP-0033 three-method ranking evaluation runner, isolation, and metrics."""

import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import exp0033


def _make_item(text: str, start: int = 0) -> dict:
    return {
        "text": text,
        "quote": text,
        "kind": "Finding",
        "subject": "Ginger",
        "topic": "Outcome",
        "section": "Abstract",
        "start": start,
        "end": start + len(text),
        "highlight": True,
    }


class Exp0033Tests(unittest.TestCase):
    def test_prior_exposure_exclusion_by_doi_url_and_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "logs/prev").mkdir(parents=True)
            (root / "logs/prev/blind.json").write_text(
                json.dumps(
                    [
                        {
                            "doi": "https://doi.org/10.1000/seen-doi/full",
                            "url": "https://example.org/p1/abstract",
                            "title": "Seen Paper By Exact Normalized Title",
                        }
                    ]
                )
            )
            alerts_db = root / "alerts.db"
            with sqlite3.connect(alerts_db) as cx:
                cx.executescript(
                    """
                    CREATE TABLE articles(
                        article_key TEXT, paper_key TEXT, title TEXT, url TEXT, doi TEXT,
                        source_host TEXT, score REAL, status TEXT, processed_at TEXT,
                        is_open_access INT, alert_name TEXT, received_at TEXT
                    );
                    INSERT INTO articles VALUES
                      ('k1','p1','Different Title A','https://example.org/new1','10.1000/seen-doi','example.org',9,'selected',NULL,1,'a','2026-12-30'),
                      ('k2','p2','Different Title B','https://example.org/p1/full','10.1000/unseen-doi-1','example.org',9,'selected',NULL,1,'a','2026-12-30'),
                      ('k3','p3','Seen Paper by Exact Normalized Title!','https://example.org/new3','10.1000/unseen-doi-2','example.org',9,'selected',NULL,1,'a','2026-12-30'),
                      ('k4','p4','Genuinely Unseen Paper One','https://example.org/new4','10.1000/fresh-1','example.org',8,'selected',NULL,1,'a','2026-12-30'),
                      ('k5','p5','Genuinely Unseen Paper Two','https://example.org/new5','10.1000/fresh-2','example.org',7,'selected',NULL,0,'a','2026-12-30');
                    """
                )
            excl = exp0033.collect_prior_exposures(root)
            selected, log = exp0033.screen_candidates(alerts_db, excl, target_count=10, seed=33)
            self.assertEqual({s["doi"] for s in selected}, {"10.1000/fresh-1", "10.1000/fresh-2"})
            reasons = {r["article_key"]: r["reason"] for r in log}
            self.assertEqual(reasons["k1"], "prior_exposure_doi")
            self.assertEqual(reasons["k2"], "prior_exposure_url")
            self.assertEqual(reasons["k3"], "prior_exposure_title")

    def test_stage_three_methods_single_exposure_and_no_overwrite(self):
        cases = []
        for i in range(18):
            body = f"Finding one for paper {i}. Finding two for paper {i}. Finding three for paper {i}."
            i0 = _make_item(f"Finding one for paper {i}.", 0)
            s1 = body.index("Finding two")
            i1 = _make_item(f"Finding two for paper {i}.", s1)
            s2 = body.index("Finding three")
            i2 = _make_item(f"Finding three for paper {i}.", s2)
            cases.append(
                {
                    "case": i,
                    "doi": f"10.1000/exp33-{i}",
                    "sha256": "a" * 64,
                    "coverage": "full" if i % 2 == 0 else "abstract",
                    "study_type": "rct" if i % 3 == 0 else "in_vivo_animal",
                    "body": body,
                    "items": [i0, i1, i2],
                    "lists": {"current": [0, 1, 2], "clef": [2, 0, 1], "balanced": [1, 2, 0]},
                }
            )
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "exp0033-schedule"
            meta = exp0033.stage_three_method_schedule(cases, dest, seed=33, per_method=6)
            self.assertEqual(meta["staged_papers"], 18)
            for m in exp0033.METHODS:
                self.assertEqual(sum(meta["coverage_by_method"][m].values()), 6)
            tasks = json.loads((dest / "tasks.json").read_text())
            key = json.loads((dest / "key.json").read_text())
            # Single exposure: every DOI appears exactly once
            self.assertEqual(len({t["doi"] for t in tasks}), 18)
            self.assertEqual(set(key.values()), set(exp0033.METHODS))
            self.assertTrue(all(len(t["items"]) <= 3 for t in tasks))
            # Never overwrites existing schedule
            with self.assertRaises(FileExistsError):
                exp0033.stage_three_method_schedule(cases, dest, seed=33, per_method=6)

    def test_evaluate_pending_and_completed_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            tasks = [
                {
                    "kind": "wording",
                    "arms": [arm],
                    "card": {"doi": f"10.1/{i}", "items": [{"text": "A"}]},
                }
                for i, arm in enumerate(["current", "current", "clef", "clef", "balanced", "balanced"])
            ]
            (d / "tasks.json").write_text(json.dumps(tasks))
            db = d / "results.db"
            # Pending when results.db absent
            pending = exp0033.evaluate_results(d, db)
            self.assertEqual(pending["status"], "pending_human_review")
            self.assertEqual(pending["completed"], 0)

            # Populate all 6 completed synthetic ratings
            with sqlite3.connect(db) as cx:
                cx.execute("CREATE TABLE results(task TEXT PRIMARY KEY, result TEXT, created REAL)")
                for idx, t in enumerate(tasks):
                    k = hashlib.sha256(
                        json.dumps(t, sort_keys=True, ensure_ascii=False).encode()
                    ).hexdigest()
                    res = {
                        "seconds": 30.0,
                        "timing": {"reading": 10.0, "source": 15.0 if idx % 2 == 0 else 0.0, "editing": 5.0},
                        "answers": [{"choice": "keep" if idx % 2 == 0 else "edit", "text": "Fixed" if idx % 2 else "", "flags": []}],
                    }
                    cx.execute("INSERT INTO results VALUES(?,?,0)", (k, json.dumps(res)))
            done = exp0033.evaluate_results(d, db)
            self.assertEqual(done["status"], "completed")
            for m in exp0033.METHODS:
                self.assertEqual(done["methods"][m]["papers"], 2)
                self.assertEqual(done["methods"][m]["useful_total"], 2)
                self.assertEqual(done["methods"][m]["source_verified_screens"], 1)
                self.assertIsNotNone(done["methods"][m]["useful_per_hour_ci95"])


if __name__ == "__main__":
    unittest.main()
