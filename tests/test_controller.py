import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import controller as c


class Review(unittest.TestCase):
    def test_source_flags(self):
        for article, code in [
            ({"title": "RETRACTED: trial"}, "retraction"),
            ({"publication_types": ["Retracted Publication"]}, "retraction"),
            ({"doi": "10.21203/rs.3.rs-6415061/v1"}, "preprint"),
            ({"external_metadata": {"crossref": {"published_versions": ["10.1111/example"]}}},
             "published_version_available"),
        ]:
            with self.assertRaisesRegex(c.Hold, code):
                c.check_source(article)

    def test_evidence(self):
        body = "Introduction. The treatment effect did not reach significance. Results."
        packet = dict(body_markdown=body)
        b = dict(source_quote=body[14:-9], text="Ginger did not improve the outcome (p > 0.05).",
                 heading="## Healing Properties", subsection="Pain")
        plan = dict(action="update_existing", target_path="a.md", target_entity="Ginger", tags=[], bullets=[b])
        matches = [dict(path="a.md", title="Ginger")]
        loc = c.evidence(plan, packet, matches)[0]
        self.assertEqual(body[loc["start"]:loc["end"]], b["source_quote"])
        for key, value, reason in [("action", "create_new", "new_page"), ("target_path", "b.md", "target_mismatch")]:
            with self.assertRaisesRegex(c.Hold, reason):
                c.evidence(dict(plan, **{key: value}), packet, matches)
        b["source_quote"] = "This is not a quote."
        with self.assertRaisesRegex(c.Hold, "quote_missing"):
            c.evidence(plan, packet, matches)

    def test_strict_audit(self):
        audit = dict(balanced=True, relevant=True, checks=[dict.fromkeys(c.CHECKS, True)])
        self.assertTrue(c.approved(audit, 1))
        self.assertFalse(c.approved(audit, 2))
        for v in ("yes", False, 1, None):
            audit["checks"][0]["endpoint"] = v
            self.assertFalse(c.approved(audit, 1))

    def test_interrupted_publisher_cannot_be_recorded_as_skip(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, dict(
                RESEARCH_ARTICLE_DIR=tmp, RESEARCH_WIKI_REPO=".", RESEARCH_WIKI_DOMAIN="Natural Healing")):
            job = c.Job("publish", "https://example.org")
            job.started_publish = True
            with patch.object(job, "run", side_effect=TimeoutError), self.assertRaises(TimeoutError):
                job.execute()
            self.assertFalse(job.receipt.exists())

    def test_clef_outage_modes(self):
        with patch("controller.decision", side_effect=ConnectionError), patch.dict(os.environ, dict(
                RESEARCH_ARTICLE_DIR=".", RESEARCH_WIKI_REPO=".", RESEARCH_WIKI_DOMAIN="Natural Healing")):
            job = c.Job("draft", "https://example.org")
            job.clef = "required"
            with self.assertRaisesRegex(c.Hold, "clef_unavailable"):
                job.fit("title", "Study")
            job.clef = "auto"
            self.assertIsNone(job.fit("title", "Study"))
            self.assertEqual(job.clef, "off")

    def test_publish_conflict_is_a_known_deferral(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, dict(
                RESEARCH_ARTICLE_DIR=tmp, RESEARCH_WIKI_REPO=".", RESEARCH_WIKI_DOMAIN="Natural Healing")):
            job = c.Job("publish", "https://example.org")
            job.started_publish = True
            failure = json.dumps({"ok": False, "details": {"duplicate_pr": {"number": 45}}})
            with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, "", failure)):
                with self.assertRaisesRegex(c.Hold, "deferred"):
                    job.call("publish", "wiki-research-publisher")
            self.assertFalse(job.started_publish)

    def test_replay_must_be_read_only(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, dict(
                RESEARCH_ARTICLE_DIR=tmp, RESEARCH_WIKI_REPO=".", RESEARCH_WIKI_DOMAIN="Natural Healing")):
            job = c.Job("publish", "https://example.org")
            with self.assertRaisesRegex(ValueError, "dry-run only"):
                job.run("paper.json")

    def test_interval_and_quote_offsets(self):
        body = "A ﬁnding. Ginger’s effects were −2.0 in the trial."
        packet = dict(body_markdown=c.normalized(body))
        bullet = dict(source_quote="Ginger's effects were −2.0 in the trial.",
                      text="Ginger reduced pain (95% CI [−3.0, −1.0]).",
                      heading="## Healing Properties", subsection="Pain")
        plan = dict(action="update_existing", target_path="a.md", target_entity="Ginger", tags=[], bullets=[bullet])
        matches = [dict(path="a.md", title="Ginger")]
        loc = c.evidence(plan, packet, matches)[0]
        self.assertEqual(packet["body_markdown"][loc["start"]:loc["end"]], loc["quote"])
        self.assertIn("Ginger’s", loc["quote"])
        for text in ["[1, 2](bad)", "[1, 2][ref]", "[1,\n2]", "## [1,2]", "[danger]"]:
            with self.assertRaisesRegex(c.Hold, "markup_review"):
                c.evidence(dict(plan, bullets=[dict(bullet, text=text)]), packet, matches)
        with self.assertRaisesRegex(c.Hold, "quote_missing"):
            c.locate(packet["body_markdown"], bullet["source_quote"].replace("−", ""), "quote_missing")

    def test_bad_revision_is_reviewable(self):
        with patch("controller.local_json", return_value={"bullets": [{}]}), self.assertRaisesRegex(c.Hold, "revision_format_review"):
            c.revise({"bullets": [{"source_quote": "sample"}]}, {"body_markdown": "sample"}, [])
        self.assertFalse(c.approved([], 1))

    def test_constrained_revision_preserves_target_and_can_decline(self):
        item = dict.fromkeys(c._REVISION_FIELDS, "")
        item.update(source_quote="Quoted intervention outcome.", text="Grounded finding.")
        packet = {"body_markdown": "Quoted intervention outcome."}
        plan = {"target_path": "unchanged.md", "bullets": [item]}
        with patch("controller.local_json", return_value={"target_path": "altered", "bullets": [item]}) as model:
            result = c.revise(plan, packet, [])
            self.assertEqual(result["target_path"], "unchanged.md")
            self.assertEqual(model.call_args.kwargs["schema"]["properties"]["bullets"]["maxItems"], 4)
        with patch("controller.local_json", return_value={"bullets": []}), self.assertRaisesRegex(c.Hold, "revision_declined"):
            c.revise(plan, packet, [])
