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
        self.assertEqual(
            [i for i, r in enumerate(rows) if r["highlight"]], [0, 1, 3]
        )
        st.highlight(doc, "Title", lambda *a, **kw: {"ids": []})
        self.assertEqual([r["kind"] for r in rows if not r["highlight"]], ["Limitation"])

    def test_plural_and_ambiguous_abbreviations(self):
        terms = st.definitions(
            "Grape seed proanthocyanidins (GSPs) were studied. Aortic blood (AB) differs from active baseline (AB)."
        )
        self.assertEqual(terms["GSPs"], "grape seed proanthocyanidins")
        self.assertEqual(terms["GSP"], terms["GSPs"])
        self.assertNotIn("AB", terms)

    def test_direct_preserves_scope_modality_and_negation(self):
        for rest in ("the extract may reduce scores in rats.",
                     "p53 did not change in treated cells.",
                     "in 20 participants, A and B were associated."):
            expected = rest if rest.startswith('p53') else rest[0].upper() + rest[1:]
            self.assertEqual(st.direct("The authors reported that " + rest), expected)
        for phrase in ("The authors suggested that X helps.",
                       "The authors cite a rat study in which X changed.",
                       "The researchers hypothesized that X might help."):
            self.assertEqual(st.direct(phrase), phrase)

    def test_direct_keeps_quote_and_attribution(self):
        quote = "The authors reported that the extract had no effect in mice."
        row = dict(text=quote, section="Abstract", quote=quote, kind="Finding", markers=[])
        st.polish(dict(items=[row]), quote)
        self.assertEqual(row["text"], "The extract had no effect in mice.")
        self.assertEqual(row["quote"], quote)
        self.assertEqual(row["kind"], "Finding")
