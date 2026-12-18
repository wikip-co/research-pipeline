import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import background
import findings


class Background(unittest.TestCase):
    def setUp(self):
        self.page = {"title": "Ginger", "path": "ginger.md"}
        self.quote = "Prior research found that ginger reduced pain in mice [4]."
        self.packet = dict(
            study_type="Review", body_markdown="## Introduction " + self.quote, coverage="full"
        )

    def test_cited_prior_work(self):
        reply = dict(
            index=0, text="Earlier studies found ginger reduced pain in mice.", subsection="Mouse pain"
        )
        plan = background.propose(self.packet, [self.page], lambda *a, **kw: reply)
        self.assertEqual(plan["bullets"][0]["source_quote"], self.quote)
        self.assertEqual(plan["bullets"][0]["claim_kind"], "background_fact")
        for body in (
            "## Introduction " + self.quote.replace("[4]", ""),
            "## Results " + self.quote,
            "## Introduction Text. ## References " + self.quote,
            self.quote,
        ):
            self.assertFalse(background.passages(body))
        with self.assertRaises(findings.Review):
            background.propose(dict(self.packet, coverage="abstract"), [self.page], lambda *a, **kw: reply)
        with self.assertRaises(findings.Review):
            background.propose(self.packet, [self.page], lambda *a, **kw: dict(reply, index=-1))


class Intake(unittest.TestCase):
    def test_preserves_window_and_limits_work(self):
        import triage
        from unittest.mock import patch

        rows = [dict(title=str(i)) for i in range(7)]
        with patch.object(triage, "decision", side_effect=lambda t, *a, **kw: {"p": int(t) % 2}) as call:
            result = list(triage.stream(rows, [], limit=4, window=2))
        self.assertEqual(call.call_count, 4)
        self.assertEqual(result, [rows[i] for i in (1, 0, 3, 2, 4, 5, 6)])
        with patch.object(triage, "decision", side_effect=ConnectionError):
            self.assertEqual(list(triage.stream(rows, [])), rows)


class BackgroundSelection(unittest.TestCase):
    def test_no_direct_publication(self):
        import subprocess

        cli = Path(__file__).resolve().parents[1] / "bin/research-test"
        for option in ("--local-only", "--publish"):
            proc = subprocess.run([cli, option, "--background", "https://example.org/"], capture_output=True)
            self.assertEqual(proc.returncode, 2)
            self.assertIn(b"dry run", proc.stderr)

    def test_year_is_not_an_author_year_reference(self):
        self.assertFalse(
            background.passages("## Introduction In a previous year (2021) ginger reduced inflammation.")
        )
        self.assertTrue(
            background.passages("## Introduction In mice, ginger reduced inflammation (Smith et al., 2021).")
        )


class Specificity(unittest.TestCase):
    def test_compound_not_its_parent_or_food(self):
        quote = "Epigallocatechin gallate (EGCG) is a type of catechin enriched in green tea with antioxidant activity [2]."
        pages = [{"title":x} for x in ("Green Tea","Catechin","Epigallocatechin gallate")]
        self.assertEqual(background.choices_for("## Introduction "+quote,pages),[(pages[2],quote)])
        self.assertFalse(background.choices_for("## Introduction "+quote,pages[:2]))
        self.assertFalse(background.supports_target("Pectins found in various fruits and vegetables inhibit activity [1].", "Fruits and Vegetables"))
        self.assertTrue(background.supports_target("Prior work reported that ginger reduced pain in mice [2].","Ginger"))
