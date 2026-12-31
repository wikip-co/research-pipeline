import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import section_batch as batch


class PrivateBatch(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.folder = Path(t.name)
        self.work = self.folder / "sections"
        self.work.mkdir()
        self.packet = dict(
            title="Study of tea",
            doi="10.1/test",
            url="https://example.org",
            coverage="abstract",
            archive_sha256="test",
            archive_metadata="metadata",
        )
        self.source = "Tea had no effect in a small trial of ten adults."
        (self.folder / "input.json").write_text(json.dumps(self.packet))

    def test_mismatch_stops_before_extraction(self):
        with (
            patch.dict(os.environ, RESEARCH_WIKI_REPO=".", RESEARCH_WIKI_DOMAIN="."),
            patch.object(
                batch.Job, "verify_archive", return_value=(None, {"coverage": "full"})
            ),
        ):
            with self.assertRaisesRegex(batch.Hold, "coverage_changed"):
                batch.measure(
                    self.folder, lambda *a: self.fail("Unexpected model call")
                )

    def test_bound_private_output(self):
        def verify(job, packet, meta):
            receipt = dict(coverage="abstract", sha256="test")
            batch.save(job.root / "verify.json", dict(ok=True, result=receipt))
            text = job.root / "article.txt"
            text.write_text(self.source)
            return text, receipt

        def complete(*args, **kwargs):
            return {
                "statements": [
                    dict(
                        first=0,
                        last=0,
                        subject="Tea",
                        kind="Finding",
                        topic="Outcome",
                        text=self.source,
                    )
                ]
            }

        with (
            patch.dict(os.environ, RESEARCH_WIKI_REPO=".", RESEARCH_WIKI_DOMAIN="."),
            patch.object(batch.Job, "verify_archive", verify),
        ):
            report = batch.measure(self.folder, complete)
        self.assertEqual(report["count"], 1)
        result = json.loads((self.work / "suggestions.json").read_text())
        self.assertEqual(result["items"][0]["quote"], self.source)
        self.assertFalse((self.work / "receipt.json").exists())
