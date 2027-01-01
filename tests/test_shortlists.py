import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import replication as rep
import shortlists as sl
import statement_index as index
import statements


def row(text, start=0, section="Abstract", subject="Ginger"):
    return dict(
        text=text,
        quote=text,
        section=section,
        kind="Finding",
        subject=subject,
        topic="Outcome",
        highlight=True,
        start=start,
        end=start + len(text),
    )


class Reading(unittest.TestCase):
    def test_structured_abstract_uses_archive_offsets_and_preserves_following_sections(
        self,
    ):
        raw = (
            "Study title\nAim\n"
            + "Ginger was evaluated in a test population. " * 4
            + "\nMethods\nWe enrolled ten people and recorded outcomes.\nResults\nThe primary outcome was unchanged.\nConclusion\nNo effect was seen under these conditions."
        )
        abstract = statements.controller.normalized(raw.split("\n", 1)[1])
        raw += "\nIntroduction\nA distinct background statement introduces the topic.\nDiscussion\nNo effect was seen under these conditions."
        body = statements.controller.normalized(raw)
        packet = dict(
            body_markdown=body,
            coverage="full",
            abstract="Abstract " + abstract.replace("people", "adults"),
        )
        before = list(statements.collect(raw, packet))
        after = list(statements.collect(raw, packet, recover_abstracts=True))
        self.assertTrue(
            any(r["section"] == "Abstract" and "unchanged" in r["quote"] for r in after)
        )
        self.assertTrue(any(r["section"] == "Introduction" for r in after))
        self.assertTrue(all(body[r["start"] : r["end"]] == r["quote"] for r in after))
        self.assertEqual(before, list(statements.collect(raw, packet)))
        self.assertIsNone(statements.archived_abstract(body + body, abstract))
        self.assertIsNone(statements.archived_abstract(body, "Unrelated " * 40))
        with self.assertRaises(ValueError):
            list(statements.collect(raw + "Changed", packet, recover_abstracts=True))

    def test_default_and_hybrid_keep_evidence_and_ids(self):
        items = [
            row("A finding."),
            row("Conclusions: more work.", 30),
            row("Another finding.", 75),
            row("New ingredient.", 100, "Introduction"),
        ]
        doc = {"items": items}
        old = copy.deepcopy(doc)
        self.assertEqual(sl.apply(doc, ""), old)
        self.assertEqual(sl.choose(items, "position", 2), [1, 2])
        self.assertEqual(sl.choose(items, "hybrid", 2, [0.3, 0.9, 0.1, 0.8]), [1, 3, 2])
        self.assertEqual(sl.choose(items, "coverage", 2), [1, 3])
        sl.apply(
            doc, "", ranking="clef", limit=1, score=lambda q: int(q.startswith("New"))
        )
        self.assertEqual(len(items), 4)
        self.assertEqual(items[-1]["reading_rank"], 1)
        for i, item in enumerate(items):
            self.assertEqual(item["quote"], old["items"][i]["quote"])
            self.assertEqual(item["start"], old["items"][i]["start"])
        items[3]["check_expansions"] = ["ABC"]
        self.assertNotIn(3, sl.choose(items, "clef", 2, [0, 0, 0, 1]))
        self.assertEqual(sl.choose([], "coverage"), [])

    def test_shared_range_reuses_probability_but_retains_both_subjects(self):
        items = [row("Two outcomes."), row("Two outcomes.", subject="Tea")]
        calls = []
        scores = sl.probabilities(items, lambda q: calls.append(q) or 0.8)
        self.assertEqual(len(calls), 1)
        self.assertEqual(sl.choose(items, "hybrid", 3, scores), [0, 1])
        self.assertEqual(rep.count(items, [])["ranges"], 1)

    def test_invalid_response_discards_all_scores(self):
        for bad in (float("nan"), -1, 2, True, None):
            doc = {"items": [row("First"), row("Second", 15)]}
            sl.apply(
                doc,
                "",
                ranking="hybrid",
                limit=1,
                score=lambda q: 1 if q == "First" else bad,
            )
            self.assertEqual(doc["reading"]["used"], "position")
            self.assertFalse(doc["items"][0]["highlight"])
            self.assertTrue(doc["items"][1]["highlight"])

    def test_cleanup_retains_scope_and_provenance(self):
        words = "Additionally, our results show that ginger may have no effect in ten rats versus controls. Trial registration: NCT12345678."
        item = row(words)
        sl.apply({"items": [item]}, words, cleanup=True)
        self.assertEqual(item["quote"], words)
        self.assertEqual(item["before_cleanup"], words)
        self.assertEqual(
            item["text"], "Ginger may have no effect in ten rats versus controls."
        )
        for text in (
            "p53 was unchanged in rats.",
            "Our results suggest that ginger may help.",
            "The treatment did not improve survival. Trial registration was delayed.",
        ):
            r = row(text)
            sl.apply({"items": [r]}, text, cleanup=True)
            self.assertEqual(r["text"], text)

    def test_pronoun_and_code_require_grounding(self):
        r = row("It reduced swelling in rats.")
        sl.apply({"items": [r]}, "Ginger is present.", cleanup=True)
        self.assertIn("context_check", r)
        self.assertEqual(r["text"], r["quote"])
        r = row("It reduced swelling in rats.") | {
            "quote": "Ginger reduced swelling in rats."
        }
        sl.apply({"items": [r]}, r["quote"], cleanup=True)
        self.assertEqual(r["text"], r["quote"])
        for prefix, expected in [
            ("Resveratrol (RSV). ", "Resveratrol (RSV)"),
            ("Resveratrol (RSV). Other (RSV). ", "RSV"),
            ("", "RSV"),
        ]:
            r = row("RSV decreased the score.", subject="Resveratrol")
            sl.apply({"items": [r]}, prefix + r["quote"], cleanup=True)
            self.assertEqual(r["text"], expected + " decreased the score.")

    def test_topic_alias_preserves_original_labels_and_subjects(self):
        rows = [
            dict(row("Finding."), topic=t, doi=str(i), choice="keep")
            for i, t in enumerate(
                [
                    "Sensitivity to chemotherapy",
                    "Chemotherapy sensitivity",
                    "No sensitivity to chemotherapy",
                ]
            )
        ]
        self.assertEqual(len(index.outlines(rows)["by_subject"]["ginger"]), 3)
        views = index.outlines(rows, group=True)
        self.assertEqual(len(views["by_subject"]["ginger"]), 2)
        self.assertEqual(
            views["by_subject"]["ginger"]["chemotherapy sensitivity"], rows[:2]
        )
        self.assertEqual(len(views["by_paper"]), 3)
        pairs = index.nearby(
            views["by_subject"] | {"tea": {"other": []}},
            lambda labels: [[1, 0], [1, 1]],
        )
        self.assertEqual(list(pairs), ["ginger"])
        self.assertEqual(len(views["by_subject"]["ginger"]), 2)

    def test_scores_bind_to_document_and_order(self):
        doc = {"items": [row("One"), row("Two")]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache"
            with self.assertRaises(ValueError):
                rep.cached(path, doc, None)
            self.assertEqual(
                rep.cached(path, doc, lambda q: 0.4), rep.cached(path, doc, None)
            )
            doc["items"].reverse()
            with self.assertRaises(ValueError):
                rep.cached(path, doc, None)

    def test_masked_single_exposure_balanced_by_coverage(self):
        cases = [
            dict(
                case=i,
                doi=str(i),
                sha256="a" * 64,
                coverage="full" if i < 5 else "abstract",
                body="First",
                items=[row("First")],
                lists={m: [0] for m in sl.MODES},
            )
            for i in range(10)
        ]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "tasks"
            rep.stage(cases, folder, 11, 1)
            rows = json.loads((folder / "tasks.json").read_text())
            key = json.loads((folder / "key.json").read_text())
            self.assertEqual(len({r["doi"] for r in rows}), 10)
            self.assertEqual(len({(r["coverage"], key[r["id"]]) for r in rows}), 10)
            self.assertTrue(all("lists" not in r for r in rows))


class TopicPaths(unittest.TestCase):
    def test_suggest_scope_and_keep_signaling_slashes(self):
        from topic_paths import suggest, outline

        item = row("Activity was reported in hypoxic PC12 cells.")
        self.assertEqual(
            suggest("Brain injury model", item), ["Nerve damage", "Oxygen deprivation"]
        )
        self.assertEqual(suggest("Other study", item), ["Oxygen deprivation"])
        self.assertEqual(suggest("Brain injury model", row("Unrelated body.")), [])
        tree = list(
            outline(
                [
                    (["Brain", "Oxygen deprivation", "PI3K/Akt/mTOR"], 1),
                    (["Brain"], 2),
                    (["brain", "Oxygen deprivation", "Autophagy"], 3),
                ]
            )
        )
        self.assertEqual(
            tree,
            [
                (0, "Brain", [2]),
                (1, "Oxygen deprivation", []),
                (2, "PI3K/Akt/mTOR", [1]),
                (2, "Autophagy", [3]),
            ],
        )

    def test_mirror_keeps_two_placements_for_one_leaf(self):
        old = dict(row("A finding."), doi="paper", choice="keep")
        first = index.apply(old, 1, old | {"topic_parents": ["Liver"]})
        second = index.apply(old, 2, old | {"topic_parents": ["Kidney"]})
        self.assertEqual(
            len(index.outlines([first, second])["by_subject"]["ginger"]), 2
        )


class EmptyAudit(unittest.TestCase):
    def test_only_bound_abstract_passages_survive(self):
        from audit_empty import recover

        text = "The effect was not observed in rats after treatment."
        p = dict(title="A test", coverage="abstract", body_markdown=text)
        answer = dict(
            topic="Outcome", subject="Tea", kind="Finding", text=text, first=0, last=0
        )

        def reply(prompt, payload, **kw):
            self.assertEqual(payload["lines"], {0: text})
            return {"statements": [answer, answer, answer | {"last": 1}]}

        audit = recover(text, p, reply)
        self.assertEqual(audit["rejected"], 1)
        self.assertEqual([x["quote"] for x in audit["items"]], [text])
        with self.assertRaises(ValueError):
            recover("Changed", p, reply)
        self.assertFalse(
            recover("Tiny", p | {"body_markdown": "Tiny"}, self.fail)["items"]
        )

    def test_audit_runs_on_empty_rows_only(self):
        from audit_empty import audit
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "blind.json").write_text('[{"doi":"a"},{"doi":"b"}]')
            (root / "scores").write_text(
                '{"case":0,"outcome":"empty"}\n{"case":1,"outcome":"identity_review"}\n'
            )
            folder = root / "batch" / "case000" / "sections"
            folder.mkdir(parents=True)
            raw = "Sample tea result with no difference from the control."
            (folder / "article.txt").write_text(raw)
            packet = {"body_markdown": raw, "coverage": "abstract", "title": "Tea"}
            with patch.object(
                rep,
                "load_case",
                return_value=({"sha256": "hash", "doi": "a"}, packet, []),
            ) as load:
                counts = audit(
                    root, root / "diagnostic", lambda *a, **kw: {"statements": []}
                )
            self.assertEqual(load.call_count, 1)
            self.assertEqual(counts["empty_cases"], 1)
            self.assertEqual(counts["with_abstract"], 1)
            self.assertTrue(
                json.loads((root / "diagnostic" / "0.json").read_text())[
                    "diagnostic_only"
                ]
            )
            self.assertFalse((root / "diagnostic" / "1.json").exists())


class ReviewChecks(unittest.TestCase):
    def test_one_bounded_recovery_keeps_original_and_rejects_bad_spans(self):
        import re, reading_checks as rc

        body = "Ginger did not improve the primary outcome compared with control."
        packet = {"title": "Ginger versus control", "body_markdown": body}
        spans = [dict(section="Abstract", start=0, end=len(body), quote=body)]
        candidate = dict(
            target=0,
            text="Ignored model text",
            subject="Ginger",
            topic="Primary outcome",
            kind="Finding",
        )

        def complete(prompt, data, **opts):
            self.assertEqual(data["targets"], [0])
            return {
                "statements": [
                    candidate,
                    candidate | {"target": 1},
                    candidate | {"subject": "Glass"},
                ]
            }

        doc = {"items": []}
        rc.recover(doc, packet, spans, complete, re.compile("ginger"))
        self.assertEqual(
            doc["recovery"],
            dict(targets=1, attempts=1, invalid=1, outside_scope=1, added=1),
        )
        self.assertEqual(doc["items"][0]["quote"], body)
        self.assertEqual(doc["items"][0]["text"], body)
        self.assertIn("Null result", rc.cues(body))
        rc.recover(doc, packet, spans, self.fail, re.compile("ginger"))
        self.assertEqual(doc["recovery"]["attempts"], 0)
        self.assertEqual(len(doc["items"]), 1)
        self.assertTrue(doc["items"][0]["recovered"])

    def test_controlled_retry_unavailable_or_irrelevant(self):
        import re, reading_checks as rc

        example = row("The study observed no difference in this outcome.")
        for title, attempts in [
            ("Magnesium in ceramic composite materials", 0),
            ("Unrelated topic", 0),
            ("Magnesium intake", 1),
        ]:

            def unavailable(*args, **kwargs):
                raise OSError

            doc = rc.recover(
                {"items": []},
                {"title": title},
                [example],
                unavailable,
                re.compile("magnesium"),
            )
            self.assertEqual(doc["recovery"]["attempts"], attempts)
            self.assertEqual(doc["items"], [])

    def test_balanced_keeps_counterevidence_and_background(self):
        items = [
            row("Conclusions: an important effect.", 5),
            row("An alternative explanation.", 80, "Discussion"),
            row("No difference was observed.", 130, "Results"),
            row("Previous studies describe an effect.", 30, "Introduction")
            | {"kind": "Cited background"},
            row("More studies are needed for this condition.", 120),
        ]
        self.assertEqual(
            sl.choose(items, "balanced", None, [0, 0.99, 0.2, 0.3, 1]), [0, 1, 2, 3]
        )
        self.assertEqual(sl.choose(items, "balanced", 1, [0, 0.99, 0.2, 0.3, 1]), [0])
        self.assertEqual(
            sl.choose(items, "balanced", 3, [0, 0.99, 0.2, 0.3, 1]), [0, 1, 2]
        )
        self.assertNotIn("balanced", sl.MODES)

    def test_cleanup_preserves_attribution_and_comparison(self):
        for text, expected in [
            (
                "Ginger was associated with lower scores [88].",
                "Ginger was associated with lower scores.",
            ),
            (
                "The difference was not statistically significant (p = 0.82).",
                "The difference was not statistically significant (p = 0.82).",
            ),
            (
                "The difference was observed (p = 0.82).",
                "The difference was observed (p = 0.82).",
            ),
            (
                "The estimate was imprecise (95% CI 0.3 to 1.4).",
                "The estimate was imprecise (95% CI 0.3 to 1.4).",
            ),
        ]:
            i = row(text) | {"markers": ["[88]"]}
            sl.apply({"items": [i]}, text, cleanup=True)
            self.assertEqual(i["text"], expected)
            self.assertEqual(i["quote"], text)
            self.assertEqual(i["markers"], ["[88]"])
        # Opt-in p-value stripping still works when explicitly requested.
        p_row = row("The difference was not statistically significant (p = 0.82).")
        sl.apply({"items": [p_row]}, p_row["text"], cleanup=True, strip_p_values=True)
        self.assertEqual(p_row["text"], "The difference was not statistically significant.")

    def test_prompt_defines_all_kinds_including_limitation(self):
        for kind in statements.KINDS:
            self.assertIn(kind, statements.PROMPT)

    def test_strict_clef_raises_on_outage(self):
        doc = {"items": [row("First"), row("Second", 15)]}
        with self.assertRaises(OSError):
            sl.apply(
                doc,
                "",
                ranking="clef",
                limit=1,
                strict_clef=True,
                score=lambda _q: (_ for _ in ()).throw(OSError("down")),
            )

    def test_retry_avoids_aims_advice_and_unsupported_formulations(self):
        import re, reading_checks as rc

        for text, subject in [
            ("In this review we discuss ginger.", "Ginger"),
            ("Ginger was measured in the sample.", "Ginger powder"),
            ("Ginger is recommended to improve outcomes.", "Ginger"),
            ("Studies of ginger were excluded.", "Ginger"),
        ]:
            row = {"text": text, "quote": text, "subject": subject}
            self.assertFalse(rc.eligible(row, "Ginger", re.compile("ginger")))
        self.assertIn(
            "Null result", rc.cues("Neither ginger nor tea changed the outcome.")
        )

    def test_replay_compares_equal_caps_without_overwriting_baseline(self):
        import audit_reading
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "blind.json").write_text('[{"doi":"a"}]')
            (root / "scores").write_text('{"case":0,"outcome":"suggestions"}')
            items = [
                row("Ginger had no effect on the primary outcome.", x)
                | {"highlight": True}
                for x in range(5)
            ]
            packet = {"body_markdown": items[0]["text"]}
            with (
                patch.object(
                    rep, "load_case", return_value=({"items": items}, packet, [])
                ),
                patch.object(rep, "cached", return_value={"probs": [0.5] * 5}),
            ):
                result = audit_reading.run(root, root / "report")
                self.assertEqual(result["totals"]["current_4"]["selected"], 4)
                self.assertEqual(result["totals"]["balanced_4"]["null"], 1)
                with self.assertRaises(FileExistsError):
                    audit_reading.run(root, root / "report")
