import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import statements as st


def packet(raw):
    return dict(body_markdown=st.controller.normalized(raw), coverage="full")


class Statements(unittest.TestCase):
    def test_no_references_or_methods(self):
        raw = """Abstract
The authors describe changes after treatment.
Introduction
Another team observed changes in mice [20].
Materials and Methods
The dummy sample was placed in a container.
Results
The authors observed no difference between groups.
Discussion
Previous studies reported a different pattern [21].
Conclusion
The authors emphasize that the effect is uncertain.
References
1. Other papers should not be extracted."""
        spans = list(st.collect(raw, packet(raw)))
        self.assertEqual(
            [s["section"] for s in spans],
            ["Abstract", "Conclusion", "Introduction", "Discussion", "Results"],
        )
        for s in spans:
            self.assertEqual(
                packet(raw)["body_markdown"][s["start"] : s["end"]], s["quote"]
            )

    def test_two_column_conclusion(self):
        raw = "Conclusion\n\nReferences\nThe rats in this experiment had lower scores.\n1. Author Name (1991) Some study."
        spans = list(st.collect(raw, packet(raw)))
        self.assertEqual(len(spans), 1)
        self.assertEqual(
            spans[0]["quote"], "The rats in this experiment had lower scores."
        )

    def test_structured_abstract_without_heading(self):
        raw = "Background: A brief description.\nMethods: Two groups.\nResults: No significant change was observed in either group.\nKeywords herbal\n1 Introduction\nThe authors cite earlier findings [3]."
        self.assertEqual(
            [s[0] for s in st.sections(raw, packet(raw))], ["Abstract", "Introduction"]
        )

    def test_flat_markdown(self):
        raw = "Menu ## ABSTRACT ### Objective A finding from the abstract. ## METHODS Text to skip. ## DISCUSSION The authors summarize the study. ## REFERENCES Sources"
        self.assertEqual(
            [s[0] for s in st.sections(raw, packet(raw))], ["Abstract", "Discussion"]
        )

    def test_changed_article(self):
        with self.assertRaises(ValueError):
            list(st.collect("Other text", packet("Initial text")))

    def test_binding(self):
        q = "A class of compounds was discussed [5]."
        o = dict(
            first=0,
            last=0,
            subject="Sample",
            topic="Background",
            kind="Background",
            text="The paper describes earlier work.",
        )
        spans = [dict(start=0, end=len(q), quote=q, section="Introduction")]
        row = st.bind(q, spans, {0: q}, o)
        self.assertEqual(row["markers"], ["[5]"])
        self.assertEqual(row["kind"], "Cited background")
        with self.assertRaises(ValueError):
            st.bind(q, spans, {0: q}, dict(o, last=1))
        with self.assertRaises(ValueError):
            st.bind(q, spans, {0: q}, dict(o, first=False))
        two = spans + [dict(spans[0], start=len(q) + 4, end=2 * len(q) + 4)]
        with self.assertRaises(ValueError):
            st.bind(q + "gap " + q, two, {0: q, 1: q}, dict(o, last=1))

    def test_expand_and_prioritize(self):
        sentence = "The authors report a possible change after CABG."
        item = dict(
            text=sentence,
            kind="Authors' interpretation",
            quote=sentence,
            section="Abstract",
            markers=[],
        )
        doc = dict(items=[dict(item, kind="Background"), item])
        st.polish(doc, "Coronary artery bypass grafting (CABG) is discussed.")
        self.assertEqual(doc["items"][0]["kind"], item["kind"])
        self.assertIn("coronary artery bypass grafting (CABG)", item["text"])
        self.assertEqual(item["quote"], sentence)

    def test_truncated_output_split(self):
        def complete(prompt, data, **kwargs):
            if len(data["lines"]) > 1:
                raise st.controller.Hold("verification_incomplete")
            return {"statements": [next(iter(data["lines"]))]}

        self.assertEqual(
            [
                i
                for _, i in st.extract_block(
                    "Introduction", {8: "one", 9: "two"}, "Paper", complete
                )
            ],
            [8, 9],
        )

    def test_shortlist_keeps_limits_available_in_full_list(self):
        rows = [
            dict(subject="Plant", topic="Study", section="Discussion", kind="Finding")
            for _ in range(10)
        ]
        rows[2]["kind"] = "Limitation"
        rows[3]["section"] = "Abstract"
        doc = {"items": rows}
        st.highlight(doc, "Title", lambda *a, **kw: {"ids": [0, 1, -1, False, 12]})
        self.assertEqual(len(rows), 10)
        self.assertEqual([i for i, r in enumerate(rows) if r["highlight"]], [0, 1, 3])
        st.highlight(doc, "Title", lambda *a, **kw: {"ids": []})
        self.assertEqual(
            [r["kind"] for r in rows if not r["highlight"]], ["Limitation"]
        )

    def test_plural_and_ambiguous_abbreviations(self):
        terms = st.definitions(
            "Grape seed proanthocyanidins (GSPs) were studied. Aortic blood (AB) differs from active baseline (AB)."
        )
        self.assertEqual(terms["GSPs"], "grape seed proanthocyanidins")
        self.assertEqual(terms["GSP"], "grape seed proanthocyanidin")
        self.assertNotIn("AB", terms)

    def test_declaration_only_conclusion_never_inverts_offsets(self):
        raw = "Conclusion\nThe authors declare no conflict of interest.\n"
        body = st.controller.normalized(raw)
        packet = dict(body_markdown=body, coverage="full")
        spans = list(st.sections(raw, packet))
        for _sec, left, end in spans:
            self.assertLessEqual(left, end)

    def test_direct_preserves_scope_modality_and_negation(self):
        for rest in (
            "the extract may reduce scores in rats.",
            "p53 did not change in treated cells.",
            "in 20 participants, A and B were associated.",
        ):
            expected = rest if rest.startswith("p53") else rest[0].upper() + rest[1:]
            self.assertEqual(st.direct("The authors reported that " + rest), expected)
        for phrase in (
            "The authors suggested that X helps.",
            "The authors cite a rat study in which X changed.",
            "The researchers hypothesized that X might help.",
        ):
            self.assertEqual(st.direct(phrase), phrase)

    def test_direct_keeps_quote_and_attribution(self):
        quote = "The authors reported that the extract had no effect in mice."
        row = dict(
            text=quote, section="Abstract", quote=quote, kind="Finding", markers=[]
        )
        st.polish(dict(items=[row]), quote)
        self.assertEqual(row["text"], "The extract had no effect in mice.")
        self.assertEqual(row["quote"], quote)
        self.assertEqual(row["kind"], "Finding")

    def test_flat_sections_after_abstract(self):
        raw = (
            "Abstract The tea trial compared two groups of adult participants.\n"
            "     Background Tea contains a mixture of polyphenols [3]. Materials and methods "
            "The tea was dispensed from an opaque container. Results "
            "Tea had no effect on the primary endpoint. Discussion The small trial was inconclusive. "
            "Conclusion A larger trial may be needed. References Some reference with a long title."
        )
        body = packet(raw)
        rows = list(st.collect(raw, body))
        self.assertEqual(
            [r["section"] for r in rows],
            ["Abstract", "Conclusion", "Introduction", "Discussion", "Results"],
        )
        for r in rows:
            self.assertEqual(body["body_markdown"][r["start"] : r["end"]], r["quote"])
            self.assertNotIn("opaque", r["quote"])
            self.assertNotIn("Some reference", r["quote"])

    def test_preserve_prose_and_bound_matching_abstract(self):
        abstract = "Results showed no difference in either arm. " * 8
        raw = (
            "Abstract "
            + abstract
            + "Navigation should stay outside the verified abstract."
        )
        pkt = dict(packet(raw), abstract=abstract)
        parts = list(st.sections(raw, pkt))
        self.assertEqual(len(parts), 1)
        _, left, right = parts[0]
        self.assertEqual(pkt["body_markdown"][left:right], abstract.strip())

    def test_focus_preserves_subjects_and_expanded_list(self):
        rows = [dict(subject="Class", highlight=True) for _ in range(45)]
        rows[-1]["subject"] = "Different"
        st.focus(rows)
        self.assertEqual(len(rows), 45)
        self.assertEqual(sum(x["highlight"] for x in rows), 25)
        self.assertTrue(rows[0]["highlight"] and rows[-1]["highlight"])

    def test_section_search_rejects_mismatched_source(self):
        import tempfile
        import json
        import related

        raw = "Introduction\nGinger is a plant used in earlier studies [3]."
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "article.txt").write_text(raw)
            (root / "packet.json").write_text(
                json.dumps(dict(packet(raw), archive_sha256="a"))
            )
            result = related.related(root, None, "ginger", sections=True)
            self.assertEqual(result["groups"][0]["hits"][0]["section"], "Introduction")
            (root / "article.txt").write_text("Different source")
            with self.assertRaises(ValueError):
                related.related(root, None, "ginger", sections=True)

    def test_numbered_headings_and_figure_boundaries(self):
        raw = (
            "Abstract A short summary of the effects of a plant extract.\n"
            "1 Introduction A compound was found in the plant [2]. "
            "2 Methods 2.1 The samples were tested separately. "
            "3 Results 3.1 The plant did not reduce scores. Full size table "
            "4 Discussion Results in mice remained uncertain. "
            "5 Conclusion More testing is needed before drawing conclusions."
        )
        spans = list(st.collect(raw, packet(raw)))
        self.assertEqual(
            {s["section"] for s in spans},
            {"Abstract", "Introduction", "Results", "Discussion", "Conclusion"},
        )
        for span in spans:
            self.assertNotIn("samples were tested", span["quote"])
            self.assertEqual(
                packet(raw)["body_markdown"][span["start"] : span["end"]], span["quote"]
            )

    def test_structured_abstract_remains_intact_and_excludes_navigation(self):
        raw = (
            "Abstract Background A botanical extract was compared to a control. "
            "Methods Two arms. Results Neither arm changed measurably. Conclusion The result was inconclusive. "
            "Explore related subjects Discover other papers about supplements.\n"
            "Introduction Prior work discussed other sources of the nutrient."
        )
        pkt = packet(raw)
        sections = list(st.sections(raw, pkt))
        self.assertEqual([s[0] for s in sections], ["Abstract", "Introduction"])
        abstract = pkt["body_markdown"][sections[0][1] : sections[0][2]]
        self.assertIn("inconclusive", abstract)
        self.assertNotIn("Discover", abstract)

    def test_focus_recovers_established_compounds_late_in_a_long_review(self):
        import os
        import tempfile
        from unittest.mock import patch

        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(os.environ, RESEARCH_WIKI_REPO=root),
        ):
            pages = Path(root) / "Natural Healing"
            pages.mkdir()
            (pages / "omega-3-fatty-acids.md").touch()
            rows = [
                dict(subject="Trial terminology", highlight=True) for _ in range(50)
            ]
            rows[0]["subject"] = "New compound"
            rows[-2]["subject"] = "Omega‐3 fatty acids and probiotics"
            rows[-1]["subject"] = "Omega-3 fatty acids"
            st.focus(rows)
            self.assertEqual(sum(r["highlight"] for r in rows), 25)
            self.assertTrue(all(rows[i]["highlight"] for i in (0, -1, -2)))

    def test_pdf_end_matter_does_not_extend_a_conclusion(self):
        for heading in ("Abbreviations", "Supplementary information"):
            raw = (
                "Conclusion\nThe extract had no measurable effect in this model.\n"
                + heading
                + "\nMore than twenty-four characters of unrelated metadata."
            )
            rows = list(st.collect(raw, packet(raw)))
            self.assertEqual(len(rows), 1)
            self.assertTrue(rows[0]["quote"].endswith("model."))

    def test_abstract_takeaway_precedes_detail_even_with_same_kind(self):
        for cue in ("Conclusion", "Taken together,", "These findings suggest"):
            detail = dict(
                section="Abstract",
                kind="Authors' interpretation",
                quote="The assay measured a marker.",
            )
            end = dict(detail, quote=cue + " the mechanism remains uncertain.")
            cited = dict(end, kind="Cited background")
            rows = [detail, cited, end]
            self.assertEqual(
                sorted(rows, key=st.reading_priority), [end, detail, cited]
            )

    def test_keep_compound_group_labels_intact(self):
        text = "The MD-Lyc and X-MD groups differed from MD alone."
        row = dict(
            text=text, section="Discussion", quote=text, markers=[], kind="Finding"
        )
        st.polish(dict(items=[row]), "The Mediterranean diet (MD) was studied.")
        self.assertTrue(row["text"].startswith("The MD-Lyc and X-MD groups"))
        self.assertIn("diet (MD) alone.", row["text"])

    def test_repeated_reference_columns_do_not_hide_later_sections(self):
        raw = (
            "Introduction\nThe source describes related compounds.\nMethods\n"
            "Main results\n\nAuthors’ conclusion\n\nReferences\nTable cells here.\n"
            "Discussion\nThe discussion reports mixed outcomes in mice.\n"
            "Possible conﬂict of\ninterest\n\nReferences\nLow\nLow\nUnclear\n"
            "Conclusion\nConﬂict of interest\n\nIn conclusion, the finding remains uncertain.\n"
            "The authors declare no competing interests.\nReferences\n"
            "Discussion\nA cited title must never appear as a new passage."
        )
        rows = list(st.collect(raw, packet(raw)))
        self.assertEqual(
            {r["section"] for r in rows}, {"Introduction", "Discussion", "Conclusion"}
        )
        self.assertEqual(len(rows), 3)
        self.assertEqual(
            next(r["quote"] for r in rows if r["section"] == "Conclusion"),
            "In conclusion, the finding remains uncertain.",
        )

    def test_wrapped_plural_abstracts_is_not_an_abstract_heading(self):
        raw = (
            "Methods\nTwo reviewers independently checked titles and\n"
            "abstracts. They checked eligibility and extracted tables.\n"
            "Discussion\nOne study reported inconsistent effects."
        )
        self.assertEqual([r[0] for r in st.sections(raw, packet(raw))], ["Discussion"])

    def test_unfamiliar_expansions_are_retained_outside_highlights(self):
        body = "Extracts contained green tea polyphenols (GTP) and tannins."
        row = dict(
            text="The extract contained giant tree proteins (GTP) and tannins.",
            quote=body,
            subject="Tea",
            section="Abstract",
            topic="Composition",
            kind="Finding",
            markers=[],
        )
        doc = st.polish(dict(items=[row]), body)
        st.highlight(doc, "Composition", None)
        self.assertEqual(doc["items"][0]["check_expansions"], ["GTP"])
        self.assertEqual(doc["items"][0]["quote"], body)
        self.assertFalse(doc["items"][0]["highlight"])
        self.assertEqual(
            st.check_expansions("Green tea polyphenols (GTP)", st.vocabulary(body)), []
        )
        self.assertEqual(
            st.check_expansions("GTP and tannin.", st.vocabulary(body)), []
        )

    def test_inline_numbered_markdown_breaks_a_flat_abstract(self):
        raw = (
            "Journal header ## ABSTRACT This abstract has a useful final sentence. "
            "## 1 Introduction A previous study reported an effect in cells. "
            "## 2 Materials and Methods Specific details to exclude from this statement list. "
            "## 3 Results ### 3.1 Effects The measured response increased in both groups. "
            "## 4 Discussion Only limited data support the finding. "
            "## 5 Conclusion The authors found a small effect. ## References Examples."
        )
        pkt = packet(raw)
        sections = list(st.sections(raw, pkt))
        self.assertEqual(
            [s for s, _, _ in sections],
            ["Abstract", "Introduction", "Results", "Discussion", "Conclusion"],
        )
        _, a, b = sections[0]
        self.assertEqual(
            pkt["body_markdown"][a:b], "This abstract has a useful final sentence."
        )

    def test_keywords_bound_multiline_structured_abstract(self):
        raw = (
            "Abstract\n\nBackground\nThe study examined tea.\nMethods\nA small trial.\n"
            "Results\nNo change was observed.\nConclusion\nBenefits remain uncertain.\n"
            "Keywords: Tea\n\n1.\nIntroduction\nEarlier studies reported mixed results."
        )
        pkt = packet(raw)
        abstract, intro = st.sections(raw, pkt)
        self.assertEqual((abstract[0], intro[0]), ("Abstract", "Introduction"))
        text = pkt["body_markdown"][abstract[1] : abstract[2]]
        self.assertIn("Benefits remain uncertain.", text)
        self.assertNotIn("Keywords", text)

    def test_empty_abstract_source_lead_retains_scope_and_cannot_promote_enzyme(self):
        import os
        import tempfile
        from unittest.mock import patch

        def lead(title, body):
            pkt = dict(coverage="abstract", title=title, body_markdown=body)
            return st.abstract_lead(pkt, list(st.collect(body, pkt)))

        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(os.environ, RESEARCH_WIKI_REPO=root),
        ):
            d = Path(root) / "Natural Healing"
            d.mkdir()
            for slug in ("probiotics", "curcumin", "piperine", "glutathione"):
                (d / (slug + ".md")).touch()
            text = "Probiotics could have effects in preterm rats."
            row = lead("Probiotics in animals", text)
            self.assertEqual(row["text"], text)
            self.assertEqual(row["quote"], text)
            self.assertTrue(row["source_lead"])
            self.assertIsNone(
                lead(
                    "Glutathione peroxidase activity",
                    "Glutathione peroxidase may play a role in disease.",
                )
            )
            self.assertIsNone(lead("Different treatment", text))
            body = (
                "The treatment was curcumin plus piperine (Curc + Pipe). "
                "Conclusion Curc + Pipe co-supplementation may affect one outcome but did not affect another."
            )
            row = lead("Curcumin and piperine", body)
            self.assertTrue(row["text"].startswith("Curcumin plus piperine"))
            self.assertIn("did not", row["text"])
            self.assertEqual(row["quote"], body[row["start"] : row["end"]])
