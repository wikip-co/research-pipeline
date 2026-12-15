import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
from replay import attempt


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def run_case(self, mode="focused"):
        return attempt(self.root / "packet.json", self.root / "trial", mode, "required")

    def test_no_plan_never_regenerates(self):
        with patch("subprocess.run") as run:
            self.assertEqual(self.run_case("fixed")["outcome"], "no_saved_plan")
            run.assert_not_called()

    def test_isolation_and_no_article_text_in_results(self):
        result = {"action": "update_existing", "diff": "sensitive text", "validation": {"valid": True}}
        proc = subprocess.CompletedProcess([], 0, json.dumps({"result": result}), "")
        with patch.dict(os.environ, RESEARCH_REPLAY_PLAN="other", RESEARCH_PUBLISH_RECEIPT="other"), \
                patch("subprocess.run", return_value=proc) as run:
            record = self.run_case()
        self.assertEqual(record["outcome"], "candidate")
        self.assertNotIn("sensitive", str(record))
        self.assertEqual(run.call_args.args[0][1], "--replay")
        env = run.call_args.kwargs["env"]
        self.assertNotIn("RESEARCH_REPLAY_PLAN", env)
        self.assertNotIn("RESEARCH_PUBLISH_RECEIPT", env)
        self.assertEqual(env["RESEARCH_FOCUSED_EXCERPTS"], "1")

    def test_unexpected_publish_stops_comparison(self):
        proc = subprocess.CompletedProcess([], 0, '{"result":{"pr_url":"unexpected"}}', "")
        with patch("subprocess.run", return_value=proc), self.assertRaises(RuntimeError):
            self.run_case()

    def test_timeout_cannot_count_as_candidate(self):
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("runner", 1)):
            self.assertEqual(self.run_case()["outcome"], "timeout")
