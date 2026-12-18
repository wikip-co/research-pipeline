import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import controller
import findings
import review
import triage


class Evidence(unittest.TestCase):
    def setUp(self):
        self.body = "No significant difference in mortality was observed (P = 0.42)."
        self.spans = findings.passages(self.body)
        self.page = {"title": "Ginger", "path": "ginger.md"}
        self.packet = dict(study_type="RCT", subject_scope="human", archive_sha256="abc", doi="10.1234/a")
        self.item = dict(
            passage=0,
            limitation=-1,
            intervention="Ginger",
            population="Adults",
            comparator="Control",
            outcome="Mortality",
            time="",
            direction="null",
            importance="primary",
        )
        self.line = dict(
            id=0,
            heading="## Healing Properties",
            subsection="Mortality",
            text="Ginger did not affect mortality in adults (P = 0.42).",
        )

    def bind(self, **changes):
        return findings.bind(
            dict(candidate=0, findings=[dict(self.item, **changes)]), self.spans, [self.page], self.body
        )

    def test_heading_marker_is_removed_from_subsection_only(self):
        page, items = self.bind()
        plan = findings.compose(self.packet, page, items, {"sentences": [dict(self.line, subsection="### Mortality")]})
        self.assertEqual(plan["bullets"][0]["subsection"], "Mortality")

    def test_bind_only_exact_spans(self):
        for changes in [
            dict(passage=-1),
            dict(passage=True),
            dict(passage=1),
            dict(limitation=-2),
            dict(source_quote="made up"),
            dict(doi="10.1234/fake"),
            dict(importance="secondary"),
        ]:
            with self.assertRaises(findings.Review):
                self.bind(**changes)
        self.spans[0]["start"] = 1
        with self.assertRaises(findings.Review):
            self.bind()

    def test_frozen_null_and_no_model_paths_or_citations(self):
        page, records = self.bind()

        def compose(**changes):
            return findings.compose(self.packet, page, records, dict(sentences=[dict(self.line, **changes)]))

        plan = compose(path="attack", doi="fake", source_quote="forged")
        self.assertEqual(plan["target_path"], "ginger.md")
        self.assertEqual(plan["bullets"][0]["source_quote"], self.body)
        self.assertNotIn("doi", plan)
        self.assertEqual(compose(text="### Mortality\n\n- " + self.line["text"]), plan)
        for changes in [
            dict(text="Ginger reduced mortality."),
            dict(id=2),
            dict(text="### Other\n- No effect"),
        ]:
            with self.assertRaises(findings.Review):
                compose(**changes)

    def test_budget_and_late_null(self):
        body = "The control group reported a reduction in pain. " * 700 + self.body
        spans = findings.passages(body, 4000)
        self.assertIn(self.body, [s["quote"] for s in spans])
        self.assertLessEqual(sum(len(s["quote"]) for s in spans), 4000)
        self.assertTrue(all(body[s["start"] : s["end"]] == s["quote"] for s in spans))

    def test_rank_preserves_order_and_rows_and_deduplicates_calls(self):
        rows = [{"title": s} for s in ("a", "b", "a", "c", "d")]
        with patch.object(
            triage, "decision", side_effect=[dict(p=0.04), dict(p=0.4), dict(p=0.002)]
        ) as score:
            result, log = triage.prioritize(rows, "nemotron", limit=4)
            self.assertEqual(result, rows)
            self.assertEqual(score.call_count, 3)
            self.assertNotIn("title", log[0])
        with patch.object(triage, "decision", side_effect=[dict(p=0.04), dict(p=0.4), dict(p=0.002)]):
            result, _ = triage.prioritize(rows, "clef", limit=4)
            self.assertEqual(result, [rows[i] for i in (1, 0, 2, 3, 4)])

    def test_fail_open_and_fallback(self):
        rows = [dict(title="one"), dict(title="two")]
        with patch.object(triage, "decision", side_effect=[dict(p=0), TimeoutError()]):
            self.assertEqual(triage.prioritize(rows, "nemotron")[0], rows)
        with patch.object(triage, "decision", side_effect=[TimeoutError(), dict(p=0.1), dict(p=0.8)]) as call:
            self.assertEqual(triage.prioritize(rows, "nemotron", "clef")[0], rows[::-1])
            self.assertEqual([c.kwargs["port"] for c in call.call_args_list], [8095, 8091, 8091])
        with patch.object(triage, "decision") as call:
            self.assertEqual(triage.prioritize(rows, "off")[0], rows)
            call.assert_not_called()

    def test_archive_approval_and_copy_line(self):
        url = "https://drive.proton.me/urls/example#key"
        before = "@@ -1 +1,2 @@\n+Source\n+Author\n"
        after = "@@ -1 +1,3 @@\n+Source\n+Author<br>\n+**Copy:** [archive](" + url + ")\n"
        self.assertTrue(review.only_copy_changed(before, after, url))
        self.assertFalse(review.only_copy_changed(before, after.replace("Author", "Forgery"), url))
        self.assertFalse(review.only_copy_changed(before, after, "https://example.com"))
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(
                os.environ,
                dict(
                    RESEARCH_ARTICLE_DIR=d,
                    RESEARCH_WIKI_REPO=".",
                    RESEARCH_WIKI_DOMAIN="Wiki",
                    RESEARCH_REVIEW_DIR=d,
                    RESEARCH_APPROVED_PDF="abc",
                ),
            ),
        ):
            root = Path(d)
            meta = root / "meta.json"
            meta.write_text(json.dumps({"archive_filename": "paper.pdf"}))
            job = controller.Job("draft", "https://example.com")
            with patch.object(job, "call") as call:
                with self.assertRaises(controller.Hold):
                    job.attach_copy(self.packet, {}, [])
                job.mode = "publish"
                with self.assertRaises(controller.Hold):
                    job.attach_copy(dict(self.packet, archive_sha256="different"), {}, [])
                call.assert_not_called()
                call.side_effect = [
                    dict(uploaded=True, sha256="abc", public_url=url),
                    dict(plan={}, publish=dict(diff=after)),
                ]
                args = ["--packet", "original"]
                job.attach_copy(
                    dict(self.packet, archive_metadata=str(meta)),
                    dict(plan={}, publish=dict(diff=before)),
                    args,
                )
                self.assertEqual(json.loads(args[1].read_text())["archive_url"], url)

    def test_open_archive_requires_matching_doi(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(
                os.environ,
                dict(
                    RESEARCH_ARTICLE_DIR=d,
                    RESEARCH_WIKI_REPO=".",
                    RESEARCH_WIKI_DOMAIN="Wiki",
                    SOURCE_ARCHIVE_DIR=d,
                ),
            ),
        ):
            job = controller.Job("draft", "https://example.com")
            pubmed = dict(doi="10.1234/b", pmcid="PMC123")
            article = dict(self.packet, title="Test", external_metadata=dict(pubmed=pubmed))
            with patch.object(job, "call", return_value={"metadata_path": "archive"}) as call:
                with self.assertRaisesRegex(controller.Hold, "partial_source"):
                    job.open_archive(article, controller.Hold("partial_source"))
                call.assert_not_called()
                pubmed["doi"] = self.packet["doi"]
                self.assertEqual(job.open_archive(article, controller.Hold("partial_source")), "archive")
                self.assertIn("https://pmc.ncbi.nlm.nih.gov/articles/PMC123/", call.call_args.args)

    def test_same_outcome_in_distinct_arms(self):
        selection = dict(candidate=0, findings=[self.item, dict(self.item, comparator="Other control")])
        page, records = findings.bind(selection, self.spans, [self.page], self.body)
        self.assertEqual(len(records), 2)
        selection["findings"][1] = self.item
        with self.assertRaisesRegex(findings.Review, "duplicate_outcome"):
            findings.bind(selection, self.spans, [page], self.body)

    def test_manifest_includes_content_revision_and_diff(self):
        plan = dict(target_path="ginger.md", bullets=[self.line])
        original = review.manifest(self.packet, plan, "a", "diff")
        for base, diff in [("a", "new"), ("b", "diff")]:
            self.assertNotEqual(review.manifest(self.packet, plan, base, diff), original)
        self.assertNotEqual(original, review.manifest(self.packet, dict(plan, bullets=[]), "a", "diff"))


    def test_repair_category_name_only(self):
        page, records = self.bind()
        packet = dict(self.packet, title="A trial")
        for label in ("Mortality", "Cured disease", "Mortality [1]", "Healing Properties"):
            replies = iter([dict(sentences=[dict(self.line, subsection="Healing Properties")]), dict(label=label)])

            def run(replies=replies):
                return findings.write(packet, page, records, lambda *a, **kw: next(replies),
                                      lambda *a: None, "")["bullets"][0]

            if label == "Mortality":
                bullet = run()
                self.assertEqual(bullet["subsection"], label)
                self.assertEqual(bullet["text"], self.line["text"])
            else:
                with self.assertRaisesRegex(findings.Review, "subsection_review"):
                    run()


class PassageUnits(unittest.TestCase):
    def test_units_do_not_split_statistical_results(self):
        text = "Results showed a change of 3.28 U. L−1 in the first arm (P = 0.42)."
        self.assertEqual(findings.passages(text)[0]["quote"], text)


class PassageTests(unittest.TestCase):
    def test_comparison_is_contiguous_and_references_do_not_count(self):
        result = "The rate was reduced (38.33% vs. 8.33% at follow-up) in Fig. 2."
        body = result + " ## References 1. Another study reported a significant benefit in adults."
        self.assertEqual([p["quote"] for p in findings.passages(body)], [result])

    def test_second_scope_sample_requires_a_review_and_traces_of_study_population(self):
        title = "Diet and health: a systematic review"
        self.assertFalse(findings.review_sample(title, "No studies. References Participants received placebo."))
        self.assertFalse(findings.review_sample("Opinion", "Healthy adults were given placebo."))
        text = "introduction " * 700 + "Clinical trials in volunteers reported null effects. " * 180
        sample = findings.review_sample(title, text)
        self.assertIn("null effects", sample)
        self.assertLess(len(sample), 3500)

    def test_decimal_p_and_se_are_not_links(self):
        quote = "The reported adjusted mean [SE] was 4.5 [2.7] mm (P < .05)."
        packet = dict(body_markdown=quote)
        b = dict(heading="## Healing Properties", subsection="Pain", source_quote=quote)
        for text, valid in [("Mean 4.5 [2.7] mm (P < .05).", True), ("Mean 4.5 [2.7](url)", False),
                            ("Mean 4.5 [2.1] mm.", False), ("Mean 4.5 [1] mm", False)]:
            plan = dict(action="update_existing", target_path="x.md", target_entity="Test", tags=[],
                        bullets=[dict(b, text=text)])
            candidates = [dict(path="x.md", title="Test")]
            if valid:
                self.assertEqual(controller.evidence(plan, packet, candidates)[0]["quote"], quote)
            else:
                with self.assertRaisesRegex(controller.Hold, "markup_review"):
                    controller.evidence(plan, packet, candidates)


class Context(unittest.TestCase):
    def test_scope_requires_unambiguous_local_cues(self):
        self.assertEqual(findings.supported_scope("unknown","cultured cells","in vitro"),"in_vitro")
        self.assertEqual(findings.supported_scope("unknown","in gastric cells","in vitro"),"unknown")
        self.assertEqual(findings.supported_scope("unknown","in gastric cells","in adults"),"unknown")
        self.assertEqual(findings.supported_scope("unknown","in adults and in mice","in adults"),"unknown")
        self.assertEqual(findings.supported_scope("animal","in adults","in adults"),"animal")

    def test_strip_unquoted_counts_without_rewriting_evidence(self):
        record = dict(population="mice (n=4 per group)", time="12 days", source={"quote":"No difference in mice."})
        result = findings.prose_record(record,True)
        self.assertEqual(result["population"],"mice")
        self.assertEqual(result["time"],"")
        self.assertIn("n=4",record["population"])
        record["source"]["quote"]="In mice (n=4 per group) no difference occurred."
        self.assertIn("n=4",findings.prose_record(record,False)["population"])
        self.assertIn("n=4",findings.prose_record(record,True)["population"])
        record["source"]["quote"]="At 4 weeks no difference occurred."
        self.assertNotIn("n=4",findings.prose_record(record,True)["population"])


class Contrast(unittest.TestCase):
    def test_adjacent_positive_subgroup_preserves_exact_quote(self):
        first="There was no significant difference overall."
        second="However, subgroup analyses found that higher intake significantly reduced the endpoint (P = 0.04)."
        body=first+" "+second+" Other analyses used regression."
        spans=findings.passages(body)
        self.assertEqual(findings.adjacent_contrast(body,spans[0]),first+" "+second)
        self.assertIsNone(findings.adjacent_contrast(first+" Further work is needed.", spans[0]))
        self.assertIsNone(findings.adjacent_contrast(first+" References "+second,spans[0]))


class OutcomeComparator(unittest.TestCase):
    def test_endpoint_overrides_study_comparator_without_rewriting_evidence(self):
        for quote in (
            "Decreases were observed in the intervention group and were not significant.",
            "Interactions between compounds were synergistic at 48 hours.",
            "The combination index showed synergy at 48 hours.",
        ):
            src = dict(population="patients",comparator="placebo",source=dict(quote=quote))
            self.assertEqual(findings.prose_record(src, None)["comparator"], "")
            self.assertEqual(src["comparator"], "placebo")

    def test_direct_comparison_retained(self):
        src=dict(population="participants", comparator="control",
                 source=dict(quote="No difference was observed between groups."))
        self.assertEqual(findings.prose_record(src, None)["comparator"], "control")
