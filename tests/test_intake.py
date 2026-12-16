import json
import sys
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import intake


class IntakeTest(unittest.TestCase):
    def test_snapshot_rejects_bad_or_duplicate_source_before_work(self):
        good = dict(doi="10.1234/X", title="Example", url="https://example.org/article")
        data = intake.snapshot(json.dumps({"result": {"articles": [good]}}))
        self.assertEqual(data[0]["case"], 0)
        for group in ([], [good, dict(good, doi=good["doi"].lower())], [dict(good, url="file:///etc/test")]):
            with self.assertRaises(ValueError):
                intake.snapshot(json.dumps(group))

    def test_order_single_lookahead_and_no_drafting_on_hold(self):
        events = []

        class Pool:
            def submit(self, worker, row, folder):
                events.append(("capture", row["case"]))
                future = Future()
                future.set_result(
                    dict(case=row["case"], outcome="partial_source" if row["case"] == 1 else "abstract")
                )
                return future

        def draft(packet, output, mode, clef):
            events.append(("draft", packet.parent.name))
            self.assertEqual((mode, clef), ("evidence", "required"))
            return dict(outcome="candidate")

        with patch.object(intake, "attempt", draft):
            rows = list(intake.pipeline([dict(case=i) for i in range(3)], Path("."), Pool(), clef="required"))
        self.assertEqual(
            events,
            [("capture", 0), ("capture", 1), ("draft", "case000"), ("capture", 2), ("draft", "case002")],
        )
        self.assertEqual([r["outcome"] for r in rows], ["candidate", "partial_source", "candidate"])
