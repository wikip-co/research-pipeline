"""Tests for Priority 4 taxonomy & destination resolution."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import taxonomy


class TaxonomyTests(unittest.TestCase):
    def setUp(self):
        self.pages = {
            "resveratrol": ["Natural Healing/Polyphenols/resveratrol.md"],
            "flavonoids": ["Natural Healing/Polyphenols/what-are-flavonoids.md"],
            "curcumin": ["Natural Healing/Polyphenols/curcumin.md"],
            "grape seed extract": ["Natural Healing/Botanicals/grape-seed-extract.md"],
            "vitamin d": ["Natural Healing/Vitamins/vitamin-d.md"],
            "probiotics": ["Natural Healing/Microbiome/probiotics.md"],
            "aloe vera": ["Natural Healing/Botanicals/aloe-vera.md"],
            "omega 3 fatty acids": ["Natural Healing/Lipids/omega-3.md"],
            "epa": ["Natural Healing/Lipids/omega-3.md"],
            "ambig": [
                "Natural Healing/A/ambig.md",
                "Natural Healing/B/ambig.md",
            ],
        }

    def test_exact_plural_and_abbreviation_matching(self):
        r1 = taxonomy.resolve_destination(self.pages, "Resveratrol")
        self.assertEqual(r1["page"], "Natural Healing/Polyphenols/resveratrol.md")
        self.assertEqual(r1["match_reason"], "exact_title_or_alias")

        r2 = taxonomy.resolve_destination(self.pages, "Flavonoid")
        self.assertEqual(r2["page"], "Natural Healing/Polyphenols/what-are-flavonoids.md")
        self.assertEqual(r2["match_reason"], "singular_plural_match")

        r3 = taxonomy.resolve_destination(self.pages, "Eicosapentaenoic acid (EPA)")
        self.assertEqual(r3["page"], "Natural Healing/Lipids/omega-3.md")
        self.assertEqual(r3["match_reason"], "exact_abbreviation")

    def test_formulation_and_constituent_never_silently_auto_route(self):
        r = taxonomy.resolve_destination(self.pages, "Phytosomal curcumin")
        self.assertIsNone(r["page"])
        self.assertEqual(r["candidates"][0]["page"], "Natural Healing/Polyphenols/curcumin.md")
        self.assertEqual(r["candidates"][0]["relationship"], "formulation_or_extract")

        gsp = taxonomy.resolve_destination(self.pages, "Grape seed proanthocyanidins (GSPs)")
        self.assertIsNone(gsp["page"])
        self.assertIn(
            "Natural Healing/Botanicals/grape-seed-extract.md",
            [c["page"] for c in gsp["candidates"]],
        )

    def test_combination_intervention_surfaces_components_without_silent_route(self):
        r = taxonomy.resolve_destination(self.pages, "Vitamin D and probiotics")
        self.assertIsNone(r["page"])
        self.assertEqual(r["match_reason"], "combination_needs_review")
        self.assertEqual(r["combination_parts"], ["Vitamin D", "probiotics"])
        cand_pages = {c["page"] for c in r["candidates"]}
        self.assertEqual(
            cand_pages,
            {
                "Natural Healing/Vitamins/vitamin-d.md",
                "Natural Healing/Microbiome/probiotics.md",
            },
        )

    def test_ambiguous_and_stale_destinations_never_silently_redirect(self):
        amb = taxonomy.resolve_destination(self.pages, "Ambig")
        self.assertIsNone(amb["page"])
        self.assertEqual(len(amb["ambiguous"]), 2)
        self.assertEqual(amb["match_reason"], "ambiguous_exact_match")

        stale_exp = taxonomy.resolve_destination(
            self.pages, "Resveratrol", explicit_destination="Natural Healing/removed.md"
        )
        self.assertIsNone(stale_exp["page"])
        self.assertTrue(stale_exp["stale_destination"])
        self.assertEqual(stale_exp["match_reason"], "stale_override")

        stale_map = taxonomy.resolve_destination(
            self.pages,
            "Grape seed proanthocyanidins",
            confirmed_mappings={"grape seed proanthocyanidins": "Natural Healing/deleted.md"},
        )
        self.assertIsNone(stale_map["page"])
        self.assertTrue(stale_map["stale_destination"])

    def test_confirmed_editorial_mapping_reused_when_present(self):
        r = taxonomy.resolve_destination(
            self.pages,
            "Grape seed proanthocyanidins (GSPs)",
            confirmed_mappings={
                "grape seed proanthocyanidins": "Natural Healing/Botanicals/grape-seed-extract.md"
            },
        )
        self.assertEqual(r["page"], "Natural Healing/Botanicals/grape-seed-extract.md")
        self.assertEqual(r["match_reason"], "confirmed_editorial_mapping")


if __name__ == "__main__":
    unittest.main()
