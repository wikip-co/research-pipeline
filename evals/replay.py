"""Serial, draft-only benchmark on private archive packets. See --help."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time


def attempt(packet, directory, mode, clef, *, timeout=650, background_target=None, recovery=False):
    directory.mkdir(mode=0o700)
    env = dict(os.environ, RESEARCH_ARTICLE_DIR=str(directory),
               RESEARCH_CLEF_MODE=clef, RESEARCH_FOCUSED_EXCERPTS=str(int(mode == "focused")))
    if mode == "evidence":
        env["RESEARCH_DRAFT_MODE"] = "evidence"
    for key in ("RESEARCH_REPLAY_PLAN", "RESEARCH_PUBLISH_RECEIPT", "RESEARCH_INPUT_TITLE", "RESEARCH_INPUT_DOI"):
        env.pop(key, None)
    env.pop("RESEARCH_BACKGROUND_TARGET", None)
    env.pop("RESEARCH_RECOVERY_PROFILE", None)
    if recovery:
        if background_target or mode != "evidence":
            raise ValueError("Retry only primary evidence selection")
        env["RESEARCH_RECOVERY_PROFILE"] = "1"
    if background_target:
        if mode != "evidence":
            raise ValueError("Secondary targets require evidence mode")
        env["RESEARCH_BACKGROUND_TARGET"] = background_target
    if mode == "fixed":
        plan = packet.with_name("plan.json")
        if not plan.is_file():
            return {"outcome": "no_saved_plan"}
        env["RESEARCH_REPLAY_PLAN"] = str(plan)
    runner = Path(__file__).resolve().parents[1] / "bin" / "research-test"
    start = time.monotonic()
    record = {}
    try:
        proc = subprocess.run([str(runner), *(["--background"] if background_target else []), "--replay", str(packet)], capture_output=True, text=True,
                              env=env, timeout=timeout)
        (directory / "stdout.json").write_text(proc.stdout)
        (directory / "stderr.log").write_text(proc.stderr)
        record["exit"] = proc.returncode
        result = json.loads(proc.stdout)["result"]
        if result.get("published") or result.get("pr_url"):
            raise RuntimeError("Unexpected publication during replay. Stop and reconcile.")
        action = result["action"]
        if action == "skip":
            record["outcome"] = result.get("disposition") or "skip"
        elif (proc.returncode == 0 and action == "update_existing" and result.get("diff")
              and result["validation"]["valid"] is True):
            record.update(outcome="candidate", diff_sha256=hashlib.sha256(result["diff"].encode()).hexdigest())
        else:
            record["outcome"] = "unexpected_result"
    except subprocess.TimeoutExpired:
        record["outcome"] = "timeout"
    except (ValueError, KeyError, TypeError, AttributeError):
        record["outcome"] = "invalid_output"
    record["seconds"] = round(time.monotonic() - start, 3)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packets", type=Path, nargs="+", help="Archived packet.json files")
    parser.add_argument("--out", required=True, type=Path, help="New private results directory")
    parser.add_argument("--mode", choices=("fixed", "default", "focused", "paired", "evidence"), default="fixed",
                        help="fixed reads plan.json alongside each packet. paired alternates generation order.")
    parser.add_argument("--clef", choices=("required", "auto", "off"), default="required")
    args = parser.parse_args()
    os.umask(0o077)
    out = args.out.resolve()
    out.mkdir(mode=0o700)
    failed = False
    with (out / "results.jsonl").open("x") as stream:
        for i, packet in enumerate(args.packets):
            before = hashlib.sha256(packet.read_bytes()).hexdigest()
            modes = ["default", "focused"] if args.mode == "paired" else [args.mode]
            if i % 2:
                modes.reverse()
            for mode in modes:
                row = attempt(packet.resolve(), out / f"{i:03d}-{mode}", mode, args.clef)
                if hashlib.sha256(packet.read_bytes()).hexdigest() != before:
                    raise RuntimeError("Packet changed during benchmark")
                row.update(case=i, packet_sha256=before, mode=mode, clef=args.clef,
                           draft_mode="evidence" if mode=="evidence" else os.getenv("RESEARCH_DRAFT_MODE","standard"))
                print(json.dumps(row), file=stream, flush=True)
                print(i, mode, row["outcome"], flush=True)
                failed |= row.get("exit", 1) != 0 or row["outcome"] in {"unexpected_result", "invalid_output"}
    raise SystemExit(int(failed))


if __name__ == "__main__":
    main()
