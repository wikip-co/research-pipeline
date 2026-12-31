import sqlite3
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import paired_statements as trial
import statement_index as index


class Trials(unittest.TestCase):
    def setUp(self):
        self.row = {
            "text": "May change.",
            "subject": "Plant",
            "topic": "Scope",
            "start": 0,
            "end": 11,
            "quote": "May change.",
            "kind": "Finding",
            "highlight": True,
        }
        self.doc = {
            "digest": "one",
            "doi": "10.test/sample",
            "sha256": "sha",
            "items": [self.row],
        }
        self.edits = [
            (1, 0, self.row | {"choice": "skip"}, 1.0),
            (
                2,
                0,
                self.row | {"choice": "keep", "subject": "Edited", "start": 19},
                2.0,
            ),
        ]
        self.bundles = [(2, self.doc, "Example", "abstract", self.edits)]
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        index.initialize(self.db)

    def test_versions_and_lookup(self):
        index.replay(self.db, self.bundles)
        index.replay(self.db, self.bundles)
        current = index.records(self.db, "edited", "Scope")[0]
        self.assertEqual(
            (current["choice"], current["version"], current["start"]), ("keep", 2, 0)
        )
        self.assertFalse(index.records(self.db, "Plant"))
        self.assertEqual(index.save(self.db, 2, 0, 2, current), 3)
        with self.assertRaises(ValueError):
            index.save(self.db, 2, 0, 2, current)

    def test_changed_source_and_history(self):
        index.replay(self.db, self.bundles)
        for key in ["digest", "sha256", "doi", "items"]:
            other = deepcopy(self.bundles)
            other[0][1][key] = "changed"
            with self.assertRaises(ValueError):
                index.replay(self.db, other)
        self.edits.pop()
        with self.assertRaises(ValueError):
            index.replay(self.db, self.bundles)
        self.assertEqual(index.records(self.db)[0]["version"], 2)

    def test_preserves_contradictions(self):
        rows = [
            self.row | {"choice": "keep", "doi": "a"},
            self.row | {"choice": "keep", "doi": "b", "text": "No change."},
            self.row | {"choice": "skip", "doi": "c"},
        ]
        views = index.outlines(rows, True)
        self.assertEqual(views["by_subject"]["plant"]["scope"], rows[:2])
        self.assertEqual(set(views["by_paper"]), {"a", "b"})

    def test_same_pool_and_limits(self):
        items = [self.row | {"start": i} for i in range(5)]
        arms, _ = trial.shortlist(items, lambda text: 0.5)
        self.assertEqual(arms["position"], [4, 3, 2])
        self.assertEqual(arms["minimal"], arms["position"])
        self.assertEqual(arms["current"], [0, 1, 2])
        self.assertEqual(
            trial.minimal(self.row | {"quote": "Conclusion May change."}), "May change."
        )
        self.assertEqual(
            trial.minimal(self.row | {"quote": "Results were unclear."}),
            "Results were unclear.",
        )
