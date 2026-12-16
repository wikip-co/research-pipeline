import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import editorial


class Timer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_elapsed_and_no_article_export(self):
        editorial.write(self.folder / "review.json", {"title": "private"})
        with (
            patch("editorial.time.monotonic", side_effect=[10, 16]),
            patch("editorial.time.time", side_effect=[200, 206]),
        ):
            editorial.start(self.folder, "ai")
            result = editorial.finish(self.folder, "edit", ["balance"], 2)
        self.assertEqual(result["seconds"], 6)
        self.assertNotIn("private", json.dumps(result))
        stats = editorial.summarize([self.folder])
        self.assertEqual(stats["candidate"]["corrections_needed"], 2)
        with self.assertRaises(ValueError):
            editorial.summarize([self.folder, self.folder])
        with self.assertRaises(FileExistsError):
            editorial.start(self.folder, "ai")

    def test_stale_case_and_interrupted_timer(self):
        editorial.write(self.folder / "review.json", {})
        editorial.start(self.folder, "human")
        with patch("editorial.time.monotonic", return_value=-1), self.assertRaises(ValueError):
            editorial.finish(self.folder, "usable", [], 0)
        editorial.write(self.folder / "plan.json", {"new": True})
        with self.assertRaises(ValueError):
            editorial.finish(self.folder, "usable", [], 0)

    def test_hold_cannot_be_counted_as_usable(self):
        with self.assertRaises(ValueError):
            editorial.start(self.folder, "ai")
        editorial.write(self.folder / "trace.json", [{"step": "hold"}])
        editorial.start(self.folder, "ai")
        with self.assertRaises(ValueError):
            editorial.finish(self.folder, "usable", [], 0)
        editorial.finish(self.folder, "recoverable", ["format"], 1)
        with self.assertRaises(FileExistsError):
            editorial.finish(self.folder, "recoverable", ["format"], 1)
        self.assertEqual(editorial.summarize([self.folder])["hold"]["decisions"], {"recoverable": 1})

    def test_hold_supersedes_an_intermediate_review(self):
        editorial.write(self.folder / "review.json", {})
        editorial.write(self.folder / "trace.json", [{"step": "hold"}])
        self.assertEqual(editorial.kind(self.folder), "hold")

    def test_reject_publish_trace(self):
        editorial.write(self.folder / "review.json", {})
        editorial.write(self.folder / "trace.json", [{"step": "start", "mode": "publish"}])
        with self.assertRaises(ValueError):
            editorial.start(self.folder, "ai")

    def test_card_displays_evidence_without_copying_it_into_metrics(self):
        editorial.write(self.folder / "trace.json", [{"step": "hold"}])
        editorial.write(self.folder / "packet.json", {"title": "private", "coverage": "abstract"})
        editorial.write(self.folder / "revision.json", {"bullets": [{"source_quote": "source"}]})
        editorial.write(self.folder / "receipt.json", {"disposition": "support_review"})
        view = editorial.review_card(self.folder)
        self.assertEqual(view["disposition"], "support_review")
        self.assertEqual(view["claims"][0]["source_quote"], "source")
        editorial.start(self.folder, "human")
        editorial.finish(self.folder, "unresolved", ["support"], 0)
        self.assertNotIn("private", json.dumps(editorial.summarize([self.folder])))


class PairedArticles(unittest.TestCase):
    def test_same_jobs_and_order_reversal(self):
        import paired_articles as paired

        rows = [("A", True), ("B", False)]
        jobs = [({}, {}, [{}])]
        for name, first in (("nemotron", "overlap"), ("clef", "serial")):
            with (
                patch.object(paired, "decision", side_effect=lambda t, q, port: {"p": float(t == "A")}),
                patch.object(paired.controller, "verify_findings", return_value={}) as audit,
            ):
                record = list(paired.run(name, rows, jobs))
            self.assertEqual(audit.call_count, 2)
            self.assertEqual(record[0]["mode"], first)
            self.assertEqual({r["mode"] for r in record}, {"serial", "overlap"})
            for item in record:
                self.assertEqual(item["score"]["correct"], 2)
                self.assertEqual(item["audit"]["accepted"], [False])
