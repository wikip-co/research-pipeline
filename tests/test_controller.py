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

    def test_reviewed_retraction_stops_before_fetch(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, dict(
                RESEARCH_ARTICLE_DIR=tmp, RESEARCH_REVIEW_DIR=tmp, RESEARCH_INPUT_TITLE="",
                RESEARCH_WIKI_REPO=".", RESEARCH_WIKI_DOMAIN="Natural Healing")):
            c.save(Path(tmp) / "packet.json", {"title": "RETRACTED: a review", "doi": "10.1234/x"})
            job = c.Job("publish", "https://example.org")
            with patch.object(job, "call") as fetch, self.assertRaisesRegex(c.Hold, "retraction"):
                job.collect()
            fetch.assert_not_called()

    def test_input_title_retraction_uses_permanent_retraction_hold(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, dict(
                RESEARCH_ARTICLE_DIR=tmp, RESEARCH_INPUT_TITLE="Retracted: Study of ginger",
                RESEARCH_WIKI_REPO=".", RESEARCH_WIKI_DOMAIN="Natural Healing")):
            job = c.Job("draft", "https://example.org/p")
            with self.assertRaisesRegex(c.Hold, "^retraction$"):
                job.collect()

    def test_early_duplicate_check_skips_scraping(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, dict(
                RESEARCH_ARTICLE_DIR=tmp, RESEARCH_INPUT_DOI="10.1000/already-cited",
                RESEARCH_WIKI_REPO=".", RESEARCH_WIKI_DOMAIN="Natural Healing")):
            job = c.Job("draft", "https://example.org/p")
            with patch.object(job, "call", return_value={"exists": True}) as call, \
                    patch.object(job, "collect") as collect:
                with self.assertRaisesRegex(c.Hold, "already_cited"):
                    job.run()
            call.assert_called_once()
            self.assertEqual(call.call_args.args[0], "duplicate_pre")
            collect.assert_not_called()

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


class Access(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, dict(RESEARCH_WIKI_REPO=tmp.name, RESEARCH_WIKI_DOMAIN="Test",
                         SOURCE_ARCHIVE_DIR=tmp.name, RESEARCH_ARTICLE_DIR=tmp.name))
        env.start()
        self.addCleanup(env.stop)
        self.job = c.Job("draft", "https://example.org/paper")
        self.article = dict(title="Example study", doi="10.1000/test", abstract="Results were mixed. " * 35)

    def test_fallback_stores_only_abstract(self):
        article = dict(self.article, body_markdown="do not include this")
        with patch.object(self.job, "capture", side_effect=c.Hold("capture_failed")), \
                patch.object(self.job, "verify_archive", return_value=("body", {"coverage":"abstract"})):
            meta, _, verification = self.job.acquire(article)
        self.assertEqual(verification["coverage"], "abstract")
        record = json.loads(Path(meta).read_text())
        raw = (self.root / record["archive_filename"]).read_bytes()
        self.assertEqual(c.hashlib.sha256(raw).hexdigest(), record["sha256"])
        self.assertEqual(json.loads(raw)["text"], article["abstract"].strip())

    def test_wrong_identity_does_not_fall_back(self):
        with patch.object(self.job, "capture", side_effect=c.Hold("identity_review")), \
                self.assertRaisesRegex(c.Hold, "identity_review"):
            self.job.acquire(self.article)
        self.assertFalse(list(self.root.glob("*.abstract")))

    def test_no_preview_as_abstract(self):
        for abstract in ("", "short", "Purchase access " * 50):
            with self.assertRaisesRegex(c.Hold,"partial_source"):
                self.job.snapshot(dict(self.article, abstract=abstract), abstract=True)

    def test_cached_doi_title_and_verified_bytes_required(self):
        folder = self.root / "2026/12/capture"
        folder.mkdir(parents=True)
        meta = folder / "metadata.json"
        meta.write_text(json.dumps(dict(self.article, archive_filename="paper.pdf")))
        self.assertIsNone(self.job.cached(dict(self.article, title="Other title")))
        with patch.object(self.job, "verify_archive", return_value=("body", {"coverage":"full"})) as verify, \
                patch.object(self.job, "capture") as capture:
            self.assertEqual(self.job.acquire(self.article)[0], str(meta))
            verify.assert_called_once()
            capture.assert_not_called()

    def test_lookup_only_after_access_failure_with_identity(self):
        self.job.clef = "off"
        os.environ.update(RESEARCH_INPUT_TITLE=self.article["title"], RESEARCH_INPUT_DOI=self.article["doi"])
        with patch.object(self.job, "call", side_effect=[c.Hold("source_challenge"), self.article]) as tool:
            self.assertEqual(self.job.collect()[0]["doi"], self.article["doi"])
            self.assertEqual(tool.call_args.args[0], "registry")
        with patch.object(self.job, "call", side_effect=c.Hold("identity_review")) as tool:
            with self.assertRaisesRegex(c.Hold, "identity_review"):
                self.job.collect()
            tool.assert_called_once()
        os.environ.pop("RESEARCH_INPUT_TITLE")
        with patch.object(self.job, "call", side_effect=c.Hold("source_challenge")) as tool:
            with self.assertRaisesRegex(c.Hold, "source_challenge"):
                self.job.collect()
            tool.assert_called_once()

    def test_registry_capture_skips_challenged_page(self):
        with patch.object(self.job, "capture") as fetch, patch.object(
                self.job, "verify_archive", return_value=("body", {"coverage": "abstract"})):
            self.job.acquire(dict(self.article, retrieval_backend="crossref"))
            fetch.assert_not_called()
        self.assertTrue((self.root / "source.abstract").exists())

    def test_identity_conflict_precedes_recovery(self):
        reply = json.dumps(dict(code="extraction_error", ok=False,
                                details=dict(issues=["doi_url_mismatch", "challenge_page"])))
        with patch("controller.subprocess.run", return_value=c.subprocess.CompletedProcess([], 1, "", reply)):
            with self.assertRaisesRegex(c.Hold, "identity_review"):
                self.job.call("scrape", "scraper")

    def test_publication_has_no_automatic_second_chance(self):
        self.job.mode = "publish"
        with patch.dict(os.environ, RESEARCH_DRAFT_MODE="evidence"), \
                patch.object(self.job, "call", return_value=self.article), \
                patch.object(self.job, "fit", return_value=0.01), self.assertRaisesRegex(c.Hold, "scope_review"):
            self.job.collect()

    def test_failed_scope_recheck_still_holds(self):
        self.job.scope_pending = True
        article = dict(self.article, title="Systematic review", archive_metadata="test")
        body = self.root / "body"
        body.write_text("Clinical trials in volunteers showed mixed results.")
        with patch.dict(os.environ, RESEARCH_DRAFT_MODE="evidence"), \
                patch.object(self.job, "collect", return_value=(article, "test")), \
                patch.object(self.job, "verify_archive", return_value=(body, {"coverage":"full"})), \
                patch.object(self.job, "fit", return_value=0.3) as fit, self.assertRaisesRegex(c.Hold,"scope_review"):
            self.job.run()
        self.assertEqual(fit.call_args.args[0], "review_scope")


class AbstractRecovery(unittest.TestCase):
    def test_only_partial_abstract_with_an_independent_alert(self):
        for reason in ("ok", "identity_review", "retraction", "conflict", "no_title"):
            with self.subTest(reason=reason),tempfile.TemporaryDirectory() as root:
                a = dict(title="Trial of ingredient",doi="10.1234/test",abstract="Preview",body_markdown="Partial")
                result = dict(title=a["title"],doi=a["doi"],abstract="Registered outcome. "*24,retrieval_backend="europe_pmc")
                if reason=="retraction":
                    result["publication_types"]=["Retracted Publication"]
                elif reason=="conflict":
                    result["doi"]="10.1234/other"
                with patch.dict(os.environ,dict(RESEARCH_WIKI_REPO=root,RESEARCH_WIKI_DOMAIN="Demo",
                        RESEARCH_ARTICLE_DIR=root,SOURCE_ARCHIVE_DIR=root,RESEARCH_INPUT_DOI=a["doi"],
                        RESEARCH_INPUT_TITLE="" if reason=="no_title" else a["title"])):
                    j=c.Job("draft","https://example.org/article")
                    with patch.object(j,"call",return_value=result) as registry, \
                         patch.object(j,"fit",return_value=.04), \
                         patch.object(j,"capture",side_effect=c.Hold("identity_review" if reason=="identity_review" else "capture_failed")), \
                         patch.object(j,"verify_archive",return_value=("body",{"coverage":"abstract"})):
                        if reason=="ok":
                            self.assertEqual(j.acquire(a)[2]["coverage"],"abstract")
                            self.assertNotIn("body_markdown",a)
                            self.assertTrue(j.scope_pending)
                        else:
                            with self.assertRaisesRegex(c.Hold,{"no_title":"partial_source","conflict":"identity_review"}.get(reason,reason)):
                                j.acquire(a)
                        if reason in {"identity_review","no_title"}:
                            registry.assert_not_called()
