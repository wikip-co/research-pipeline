"""Regression and fixture tests for paper-specific glossary & conservative contextualization (Priority 2)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import glossary


class GlossaryTests(unittest.TestCase):
    def test_biomedical_and_multiword_abbreviations_with_evidence(self):
        body = (
            "Abstract. Omega-3 fatty acids, principally eicosapentaenoic acid (EPA) and "
            "docosahexaenoic acid (DHA), were studied in patients with schizophrenia assessed "
            "with the Positive and Negative Syndrome Scale (PANSS). Expression of Neuropeptide Y (NPY) "
            "was measured in adult male Wistar rats exposed to an electromagnetic field (EMF) "
            "and treated with melatonin (Mel) in the EMF-Mel group compared with the control group (Cont). "
            "Astaxanthin (ATX) was also tested in colorectal cancer (CRC) cells."
        )
        g = glossary.build_glossary(body)
        abbr = g["abbreviations"]
        self.assertEqual(abbr["EPA"]["expansion"], "eicosapentaenoic acid")
        self.assertEqual(abbr["DHA"]["expansion"], "docosahexaenoic acid")
        self.assertEqual(abbr["PANSS"]["expansion"], "Positive and Negative Syndrome Scale")
        self.assertEqual(abbr["NPY"]["expansion"], "Neuropeptide Y")
        self.assertEqual(abbr["EMF"]["expansion"], "electromagnetic field")
        self.assertEqual(abbr["Mel"]["expansion"], "melatonin")
        self.assertEqual(abbr["ATX"]["expansion"], "astaxanthin")
        self.assertEqual(abbr["CRC"]["expansion"], "colorectal cancer")
        # Evidence spans must be populated and match source text
        for code in ("EPA", "DHA", "PANSS", "NPY", "EMF", "ATX", "CRC"):
            self.assertGreaterEqual(abbr[code]["start"], 0)
            self.assertGreater(abbr[code]["end"], abbr[code]["start"])
            self.assertIn(code, abbr[code]["quote"])
        # Compound group EMF-Mel decomposed from EMF + Mel
        self.assertIn("EMF-Mel", g["compound_groups"])
        self.assertIn("electromagnetic field (EMF)", g["compound_groups"]["EMF-Mel"]["expansion"])
        self.assertIn("melatonin (Mel)", g["compound_groups"]["EMF-Mel"]["expansion"])
        # Group code Cont captured
        self.assertIn("Cont", g["groups"])
        # Models and comparators captured
        self.assertTrue(any("Wistar rats" in m["value"] for m in g["models"]))
        self.assertTrue(any("control" in c["value"].lower() for c in g["comparators"]))

    def test_ambiguous_and_conflicting_abbreviations_never_auto_expanded(self):
        body = (
            "Introduction. Reactive oxygen species (ROS) were measured. "
            "Discussion. Review of systems (ROS) was also documented. "
            "ROS increased in treated animals."
        )
        g = glossary.build_glossary(body)
        self.assertNotIn("ROS", g["abbreviations"])
        self.assertIn("ROS", g["ambiguous_abbreviations"])
        self.assertEqual(len(g["ambiguous_abbreviations"]["ROS"]), 2)

        row = {
            "text": "ROS increased in treated animals.",
            "quote": "ROS increased in treated animals.",
            "subject": "Curcumin",
        }
        res = glossary.contextualize_statement(row, g, body)
        self.assertFalse(res["changed"])
        self.assertEqual(res["text"], row["text"])
        self.assertTrue(any(n["kind"] == "ambiguous_abbreviation" and n["term"] == "ROS" for n in res["notes"]))

    def test_contextualize_expands_unambiguous_and_strips_copied_marker(self):
        body = (
            "Methods. Positive and Negative Syndrome Scale (PANSS) scores were evaluated. "
            "Electromagnetic field (EMF) and melatonin (Mel) were combined in the EMF-Mel group. "
            "Supplementation with folic acid reduces homocysteine concentrations [88]."
        )
        g = glossary.build_glossary(body)

        r1 = {
            "text": "Vitamin D and probiotics reduced the PANSS score.",
            "quote": "Vitamin D and probiotics reduced the PANSS score.",
            "subject": "Vitamin D",
        }
        c1 = glossary.contextualize_statement(r1, g, body)
        self.assertTrue(c1["changed"])
        self.assertIn("Positive and Negative Syndrome Scale (PANSS)", c1["text"])
        self.assertEqual(c1["additions"][0]["term"], "PANSS")

        r2 = {
            "text": "Intense mitotic activity was not observed in the EMF-Mel group.",
            "quote": "Intense mitotic activity was not observed in the EMF-Mel group.",
            "subject": "Melatonin",
        }
        c2 = glossary.contextualize_statement(r2, g, body)
        self.assertTrue(c2["changed"])
        self.assertIn("electromagnetic field (EMF)-melatonin (Mel)", c2["text"])

        r3 = {
            "text": "Supplementation with folic acid reduces homocysteine concentrations [88].",
            "quote": "Supplementation with folic acid reduces homocysteine concentrations [88].",
            "subject": "Folic acid",
            "markers": ["[88]"],
        }
        c3 = glossary.contextualize_statement(r3, g, body)
        self.assertEqual(c3["text"], "Supplementation with folic acid reduces homocysteine concentrations.")

    def test_satisfactory_statement_remains_unchanged(self):
        body = "Curcumin (CUR) reduced knee pain in 60 adults with osteoarthritis compared with placebo (p = 0.02)."
        g = glossary.build_glossary(body)
        row = {
            "text": "Curcumin reduced knee pain in 60 adults with osteoarthritis compared with placebo (p = 0.02).",
            "quote": body,
            "subject": "Curcumin",
        }
        res = glossary.contextualize_statement(row, g, body)
        self.assertFalse(res["changed"])
        self.assertEqual(res["text"], row["text"])

    def test_title_definition_expands_abstract_acronym(self):
        title = "Vitamin D Deficiency in Transfusion-Dependent Thalassemia (TDT): A Narrative Review"
        body = "More than 60% of TDT patients remain vitamin D deficient despite supplementation."
        g = glossary.build_glossary(body, title=title)
        self.assertIn("TDT", g["abbreviations"])
        res = glossary.contextualize_statement(
            {"text": body, "quote": body, "subject": "Vitamin D"}, g, body
        )
        self.assertIn("Transfusion-Dependent Thalassemia (TDT)", res["text"])


if __name__ == "__main__":
    unittest.main()
