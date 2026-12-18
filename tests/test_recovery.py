import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BASE / "lib"), str(BASE / "evals")]
import anchors
import background
import contributions
import desk
import findings
import related
import retrieval


class Recovery(unittest.TestCase):
    def test_exact_offsets_and_roles(self):
        text = "In 12 patients, 2 mg was given for 3 days. CAL-27 and HSC-3 cells showed a 25% change [7]."
        source = dict(start=5, end=5 + len(text), quote=text)
        cues = anchors.anchors(source)
        self.assertEqual(
            [(a["kind"], a["value"]) for a in cues],
            [
                ("sample", "12"),
                ("population", "patients"),
                ("dose", "2 mg"),
                ("time", "3 days"),
                ("percent", "25%"),
            ],
        )
        for a in cues:
            self.assertEqual(("intro" + text)[a["start"] : a["end"]], a["value"])

    def test_qualifier_and_separate_formulation(self):
        text = "Ginger with mint improved pain after 3 weeks in 12 patients."
        q = "Heterogeneity was high."
        row = dict(
            source=dict(start=0, end=len(text), quote=text),
            qualifier=dict(start=len(text) + 1, end=len(text) + 1 + len(q), quote=q),
            population="n=12",
            time="3 weeks",
            intervention="Ginger with mint",
            comparator="placebo",
            outcome="pain",
        )
        proof = anchors.details(row, "abstract")
        self.assertEqual(proof["basis"], "abstract")
        self.assertEqual(proof["phrases"]["intervention"]["value"], "Ginger with mint")
        self.assertNotIn("comparator", proof["phrases"])
        self.assertEqual(proof["limitations"][0]["start"], len(text) + 1)

    def test_prior_null_binding(self):
        result = "Subgroup analyses found a reduction in pain."
        body = "Setup. Overall, there was no significant effect. " + result
        span = dict(start=body.index(result), end=len(body), quote=result)
        self.assertEqual(anchors.previous_overall(body, span)["quote"], body[7:])
        self.assertIsNone(
            anchors.previous_overall(body.replace("Overall", "Unknown"), span)
        )

    def test_repair_drops_unsupported_numerical_hints(self):
        row = dict(
            source=dict(quote="Ginger reduced pain in patients."),
            population="45 participants",
            outcome="pain at 12 weeks",
            intervention="Ginger",
            time="12 weeks",
            comparator="placebo",
        )
        clean = findings.prose_record(row, True)
        self.assertEqual(
            (clean["population"], clean["time"], clean["outcome"]), ("", "", "")
        )
        self.assertEqual(clean["intervention"], "Ginger")

    def test_discussion_and_unique_targets(self):
        pages = [dict(title=x, path=x + ".md") for x in ("Mint", "Ginger", "Honey")]
        q = "Earlier studies found that ginger and mint reduced pain in mice [4]."
        body = (
            "## Discussion "
            + q
            + " Previous studies found that ginger reduced pain [5]."
        )
        packet = dict(body_markdown=body, coverage="full")
        self.assertEqual(
            contributions.targets(packet, pages, {"Mint.md"}), ["Ginger.md"]
        )
        self.assertFalse(
            contributions.targets(dict(packet, coverage="abstract"), pages, set())
        )
        for text in (
            "Our study showed ginger reduced pain in mice [4].",
            q.replace("Earlier studies", "We"),
            q.replace("Earlier studies", "Researchers"),
        ):
            self.assertFalse(background.passages("## Discussion " + text))
        self.assertFalse(background.passages("## References ## Discussion " + q))

    def test_preclinical_scope_requires_observation(self):
        self.assertFalse(
            anchors.observed_sample(
                "Title", "Results pending. References Ginger reduced pain in mice."
            )
        )
        self.assertTrue(
            anchors.observed_sample(
                "Title", "The treated mice showed reduced swelling."
            )
        )

    def test_additional_targets_only_from_original_verified_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "input.json"
            source.write_text("{}")

            def simulate(packet, folder, mode, clef, background_target):
                folder.mkdir()
                if not background_target:
                    body = "## Introduction Prior studies found that ginger reduced pain in mice [4]."
                    for k, v in {
                        "packet": dict(coverage="limited"),
                        "initial-packet": dict(coverage="full", body_markdown=body),
                        "candidates": [dict(title="Ginger", path="ginger.md")],
                    }.items():
                        (folder / (k + ".json")).write_text(json.dumps(v))
                    return dict(outcome="evidence_review")
                self.assertEqual(background_target, "ginger.md")
                return dict(outcome="support_review")

            with patch.object(contributions, "attempt", side_effect=simulate):
                self.assertEqual(len(contributions.run(source, root / "out")), 2)


class Desk(unittest.TestCase):
    def test_no_html_injection(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "desk.html"
            with patch.object(
                desk,
                "card",
                return_value={"digest": "1", "title": "</script><img src=x>"},
            ):
                desk.build([1], None, file)
            self.assertNotIn("</script><img", file.read_text())
            self.assertIn(r"\u003c/script", file.read_text())

    def test_immutable_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "review.json").write_text("{}")
            b = dict(text="original", subsection="label")
            (root / "plan.json").write_text(
                json.dumps(dict(bullets=[dict(b, source_quote="locked")]))
            )
            row = dict(
                digest=desk.digest(root),
                decision="accept",
                seconds=1.0,
                note="",
                factual=False,
                claims=[b],
            )
            self.assertEqual(desk.revision(root, row)[1], 0)
            for change in (
                dict(seconds=-1),
                dict(factual=True),
                dict(claims=[]),
                dict(digest="changed"),
                dict(claims=[dict(b, source_quote="forged")]),
            ):
                with self.assertRaises(ValueError):
                    desk.revision(root, dict(row, **change))

    def test_keywords_and_unselected_passages(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            first = "Ginger reduced pain in a very small group of mice."
            second = "No significant difference in pain was observed overall."
            (folder / "packet.json").write_text(
                json.dumps(dict(archive_sha256="a", body_markdown=first + " " + second))
            )
            source = dict(start=0, end=len(first), quote=first)
            (folder / "records.json").write_text(
                json.dumps(
                    dict(
                        archive_sha256="a",
                        findings=[
                            dict(source=source, outcome="pain", intervention="ginger")
                        ],
                    )
                )
            )
            result = related.related(folder, None)
            self.assertEqual(
                [a["quote"] for a in result["groups"][0]["hits"]], [second]
            )
            self.assertEqual(retrieval.lexical("pain", ["birds", "pain"]), [1, 0])
            self.assertEqual(retrieval.fuse([0, 1], [0, 1]), [0, 1])


class Pairs(unittest.TestCase):
    def test_no_double_counting_or_changing_captures(self):
        from compare_drafts import compare, exact

        old = [
            dict(case=0, outcome="scope_review", digest="original", coverage="full"),
            dict(case=1, outcome="partial_source"),
        ]
        revised = [dict(old[0], outcome="candidate", additional=["candidate"]), old[1]]
        result = compare(old, revised, 2)
        self.assertEqual((result["gained"], result["articles_with_candidate"]), (1, 1))
        self.assertEqual(result["additional"]["candidate"], 1)
        self.assertEqual(exact(5, 0), 0.0625)
        for invalid in (
            [revised[0]],
            [revised[1]] * 2,
            [dict(revised[0], digest="other"), old[1]],
            [dict(revised[0], outcome="timeout"), old[1]],
        ):
            with self.assertRaises(ValueError):
                compare(old, invalid, 2)


class Cache(unittest.TestCase):
    def test_vector_cache_rebuilds_and_separates_sources(self):
        try:
            import torch
        except ImportError:
            self.skipTest("Requires the optional text-encoder environment")
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            encoder = SimpleNamespace(
                torch=torch, encode=lambda prompts: torch.ones(len(prompts), 768)
            )
            initial, hit = related.document_vectors(
                encoder, ["one", "two"], "source", cache
            )
            self.assertFalse(hit)
            warm, hit = related.document_vectors(
                encoder, ["one", "two"], "source", cache
            )
            self.assertTrue(hit)
            self.assertTrue(torch.equal(initial, warm))
            path = next(cache.glob("*.f32"))
            with path.open("r+b") as f:
                f.write(b"damaged")
            for key, docs in (
                ("source", ["one", "two"]),
                ("source", ["two", "one"]),
                ("other", ["one", "two"]),
            ):
                _, hit = related.document_vectors(encoder, docs, key, cache)
                self.assertFalse(hit)


class Rates(unittest.TestCase):
    def test_response_threshold_is_not_mean_change(self):
        quote = "In one arm, 88.9% of participants in the group experienced a 30% reduction in the endpoint."
        self.assertTrue(
            anchors.response_rate_preserved(
                quote, "The proportion reaching a 30% reduction differed across arms."
            )
        )
        for text in (
            "The intervention caused a greater reduction.",
            "Participants had a mean 30% reduction.",
            "A greater proportion improved.",
            "More patients had a 130% reduction.",
        ):
            self.assertFalse(anchors.response_rate_preserved(quote, text))
        self.assertTrue(
            anchors.response_rate_preserved(
                "A reduction of 30% was observed.", "The endpoint fell."
            )
        )


class Hybrid(unittest.TestCase):
    def test_one_candidate_per_passage_and_opt_in(self):
        self.assertEqual(retrieval.fuse([1, 0, 2], [1, 2, 0]), [1, 0, 2])
        with self.assertRaisesRegex(ValueError, "requires embeddings"):
            related.related(Path("missing"), None, hybrid=True)


class Retry(unittest.TestCase):
    def test_eligible_once_and_only_after_held_primary(self):
        for disposition, has_selection, retries in [
            ("candidate", True, 0),
            ("identity_review", True, 0),
            ("evidence_review", False, 0),
            ("scope_review", True, 0),
            ("validation_review", True, 1),
            ("support_review", True, 1),
        ]:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                source = root / "input.json"
                source.write_text("{}")
                calls = []

                def simulate(
                    packet, folder, mode, clef, background_target, recovery=False
                ):
                    calls.append(recovery)
                    folder.mkdir()
                    if has_selection:
                        (folder / "selection.json").write_text("{}")
                    if disposition == "candidate":
                        (folder / "plan.json").write_text(
                            json.dumps(
                                dict(
                                    target_path="ginger.md",
                                    bullets=[dict(claim_kind="source_finding")],
                                )
                            )
                        )
                    return dict(outcome=disposition)

                with patch.object(contributions, "attempt", side_effect=simulate):
                    contributions.run(source, root / "out", extra=0, recover=True)
                self.assertEqual(calls, [False] + [True] * retries)

    def test_retry_profile_does_not_apply_to_publication(self):
        import os
        import controller

        with patch.dict(os.environ, RESEARCH_RECOVERY_PROFILE="1"):
            job = object.__new__(controller.Job)
            job.mode = "publish"
            with self.assertRaisesRegex(controller.Hold, "recovery_requires_replay"):
                job.run()
        with self.assertRaises(ValueError), tempfile.TemporaryDirectory() as d:
            contributions.attempt(
                Path("missing"), Path(d) / "run", "fixed", "off", recovery=True
            )


class ExistingHold(unittest.TestCase):
    def test_reuse_first_result_only_if_bound_to_current_archive(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            source=base/"input.json"
            first=base/"first"
            first.mkdir()
            reason="validation_review"
            packet=dict(doi="10.123/test",title="Test",url="https://example.org",archive_sha256="sample")
            source.write_text(json.dumps(packet))
            for name,value in dict(packet=packet,verify=dict(result=dict(sha256="sample")),
                  stdout=dict(result=dict(action="skip",disposition=reason,published=False)),
                  selection={},trace=[dict(mode="draft"),dict(step="hold",reason=reason)]).items():
                (first/(name+".json")).write_text(json.dumps(value))
            with patch.object(contributions,"attempt",return_value=dict(outcome="evidence_review",exit=0)) as attempt:
                contributions.run(source,base/"retry",recover=True,previous=first,extra=0)
                attempt.assert_called_once()
                self.assertTrue(attempt.call_args.kwargs["recovery"])
                source.write_text(json.dumps(dict(packet,doi="10.123/new")))
                with self.assertRaises(ValueError):
                    contributions.run(source,base/"mismatch",recover=True,previous=first)
                with self.assertRaises(ValueError):
                    contributions.run(source,base/"off",recover=True,previous=first,clef="off")
                attempt.assert_called_once()
