"""Offline batch integration tests with fake tools and isolated logs."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest


class Batch(unittest.TestCase):
    def batch(self, mode):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            def tool(name, body):
                script = root / name
                script.write_text("#!/bin/bash\nset -eu\n" + body)
                script.chmod(0o700)

            articles = [{"article_key": str(i), "url": f"https://example.org/{i}"} for i in [1, 2]]
            if mode == "held":
                (root / "logs").mkdir()
                (root / "logs/decisions.tsv").write_text("123\t1\tpaper1\tretraction\t0\n")
            if mode == "doi_mismatch":
                articles[0]["doi"] = "10.9999/source"
            (root / "articles").write_text(json.dumps({"result": {"articles": articles}}))
            (root / "env").write_text('RESEARCH_WIKI_GH_REPO=org/repo\nRESEARCH_WIKI_REPO=.\n')
            tool("git", """
if [[ "$3" == branch ]]; then echo main; fi
if [[ "$3" == rev-parse ]]; then echo abc; fi
""")
            tool("systemctl", """
if [[ $2 == is-active ]]; then
  if [[ "$CASE" == busy && "$3" == research-llm.service ]]; then echo active; else echo inactive; fi
  exit
fi
echo "$2 $3" >> changed
""")
            tool("curl", """
if [[ "$CASE" == idle || "$CASE" == busy ]]; then
  if [[ "$*" == *--noproxy* ]]; then exit 1; fi
  if [[ "$CASE" == idle && ! -f changed ]]; then exit 1; fi
fi
echo '"ok"'""")
            tool("markdown-wiki-tools", """echo '{"result":{"exists":false}}'""")
            tool("scholar-alerts", """
if [[ $1 == articles ]]; then cat articles; else
  echo "$3" >> marked
  if [[ "$CASE" == dbfail ]]; then exit 1; fi
  echo '{"ok":true,"result":{"updated":1}}'
fi""")
            tool("gh", """
if [[ $2 == list ]]; then echo '[]'; exit; fi
draft=true
if [[ "$CASE" == ready ]]; then draft=false; fi
jq -n --argjson draft "$draft" '{isDraft:$draft,state:"OPEN",url:"https://github.com/org/repo/pull/49",headRefOid:("a"*40),files:[{path:"x.md"}]}'
""")
            tool("research-test", r"""
echo "$6" >> attempts
printf '\000https://github.com/org/repo/pull/99\n'
case "$CASE" in
  missing) exit 0 ;;
  skip) jq -n --arg source "$6" '{"url":$source,"action":"skip","skip_reason":"retracted","validation":{"valid":true},"published":false,"pr_url":""}' > "$RESEARCH_PUBLISH_RECEIPT"; exit ;;
esac
source_url="$6"
if [[ "$CASE" == wrong ]]; then source_url="unrelated"; fi
jq -n --arg source "$source_url" '{action:"update_existing",url:$source,published:true,pr_url:"https://github.com/org/repo/pull/49",target_path:"x.md",commit_sha:("a"*40),validation:{valid:true}}' > "$RESEARCH_PUBLISH_RECEIPT"
if [[ "$CASE" == late_error ]]; then exit 2; fi
""")
            runner = Path(__file__).resolve().parents[1] / "bin/research-autopilot"
            env = dict(PATH=f"{root}:/usr/bin:/bin", HOME=path, CASE=mode,
                       RESEARCH_PIPELINE_ENV=str(root/"env"), XDG_RUNTIME_DIR=path,
                       WORKSPACE_ROOT=path)
            if mode == "async":
                env.update(RESEARCH_TRIAGE_BACKEND="clef", RESEARCH_ASYNC_TRIAGE="1")
            if mode in {"busy", "idle"}:
                env.update(RESEARCH_TRIAGE_BACKEND="nemotron", RESEARCH_TRIAGE_START="1")
            proc = subprocess.run([runner, "--no-sync", "--max-per-run", "1"], cwd=root,
                                  env=env, text=True, capture_output=True, timeout=10)
            if mode == "busy":
                self.assertFalse((root/"changed").exists())
            elif mode == "idle":
                self.assertEqual((root/"changed").read_text().splitlines(),
                                 ["start nemotron-decision.service","stop nemotron-decision.service"])
            digest = next((root/"logs").glob("*.md")).read_text()
            marked = (root/"marked").read_text() if (root/"marked").exists() else ""
            return proc.returncode, marked, (root/"attempts").read_text().splitlines(), digest

    def test_binary_log_and_cap(self):
        for mode in ("success", "late_error", "async"):
            code, marked, attempts, digest = self.batch(mode)
            self.assertEqual((code, marked, len(attempts)), (0, "1\n", 1), digest)
            self.assertIn("/pull/49", digest)
            self.assertNotIn("/pull/99", digest)

    def test_unverified_stops(self):
        for mode in ("missing", "ready", "wrong", "doi_mismatch"):
            code, marked, attempts, digest = self.batch(mode)
            self.assertEqual((code, marked, len(attempts)), (1, "", 1), digest)

    def test_skip_is_not_failure(self):
        code, marked, attempts, digest = self.batch("skip")
        self.assertEqual((code, marked, len(attempts)), (0, "", 2))
        self.assertIn("**Intentional skips:** 2", digest)

    def test_database_error_stops(self):
        code, _, attempts, digest = self.batch("dbfail")
        self.assertEqual((code, len(attempts)), (1, 1))
        self.assertIn("mark-processed failed", digest)

    def test_exclusions_are_durable(self):
        code, marked, attempts, digest = self.batch("held")
        self.assertEqual((code, marked, attempts), (0, "2\n", ["https://example.org/2"]), digest)

    def test_triage_only_manages_its_own_service(self):
        for mode in ("busy","idle"):
            self.assertEqual(self.batch(mode)[0],0)
