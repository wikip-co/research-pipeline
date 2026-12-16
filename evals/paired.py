"""Measure already-running local services. Never starts, stops or reconfigures them."""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from decisions import FIT, SUPPORT, decision

TITLES = [
    "Randomized trial of probiotic supplementation for digestive symptoms in adults",
    "Association of imaging biomarkers with mortality in hospitalized adults",
    "Effect of dietary fiber intake on cholesterol in adults: systematic review",
    "Prediction of hospitalization using electronic records",
]
EVIDENCE = "In adults, fiber reduced LDL relative to control. No difference was detected in HDL."


def work(name):
    start = time.monotonic()
    if name == "qwen":
        conn = HTTPConnection("127.0.0.1", 8080, timeout=60)
        try:
            conn.request("GET", "/v1/models")
            model = json.loads(conn.getresponse().read())["data"][0]["id"]
            payload = dict(
                model=model,
                temperature=0,
                max_tokens=128,
                chat_template_kwargs={"enable_thinking": False},
                messages=[
                    dict(
                        role="user",
                        content=(
                            "Write a detailed 200 word editorial audit of the evidence. "
                            "Discuss null findings and missing details. " + EVIDENCE
                        ),
                    )
                ],
            )
            conn.request(
                "POST", "/v1/chat/completions", json.dumps(payload), {"Content-Type": "application/json"}
            )
            resp = conn.getresponse()
            if resp.status != 200:
                raise RuntimeError(resp.status)
            result = json.loads(resp.read())
            tokens = result["usage"]["completion_tokens"]
            if not tokens:
                raise ValueError("No output")
            details = dict(tokens=tokens, tps=result.get("timings", {}).get("predicted_per_second"))
        finally:
            conn.close()
    else:
        port = {"clef": 8091, "nemotron": 8095}[name]
        checks = [(t, FIT) for t in TITLES] + [
            (f"Claim: Fiber reduced {item} in adults versus control.\nEvidence: {EVIDENCE}", SUPPORT)
            for item in ("LDL", "HDL")
        ]
        scores = [decision(t, q, port=port) for t, q in checks]
        details = dict(ms=[s["ms"] for s in scores], p=[s["p"] for s in scores])
    return dict(seconds=round(time.monotonic() - start, 3), **details)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="+", choices=["qwen", "clef", "nemotron"])
    args = parser.parse_args()
    names = args.models
    if len(names) > 2 or len(set(names)) != len(names):
        parser.error("select one model or two distinct models")
    with ThreadPoolExecutor(max_workers=2) as pool:
        for mode in ["warmup"] + (
            ["serial", "overlap", "overlap", "serial", "serial", "overlap"]
            if len(names) == 2
            else ["serial"] * 3
        ):
            start = time.monotonic()
            if mode == "overlap":
                rows = dict(zip(names, pool.map(work, names), strict=True))
            else:
                rows = {name: work(name) for name in names}
            print(
                json.dumps(dict(mode=mode, models=rows, wall=round(time.monotonic() - start, 3))), flush=True
            )


if __name__ == "__main__":
    main()
