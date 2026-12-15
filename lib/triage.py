"""Soft title triage. Preserve every input row and never operate on queue state."""

import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import sys

from decisions import decision, FIT

# Midpoints from evals/calibrate.py. Only for FIT on short titles.
BACKENDS = {"clef": (8091, 0.1513), "nemotron": (8095, 0.024253)}


def prioritize(rows, backend, fallback="off", limit=24):
    if backend == "off":
        return rows, []
    if backend not in BACKENDS or fallback not in ("off", "clef") or not 1 <= limit <= 100:
        raise ValueError("Invalid triage settings")
    attempts = []
    for selected in dict.fromkeys([backend, fallback]):
        if selected == "off":
            continue
        port, threshold = BACKENDS[selected]
        ranked, later, seen = [], [], {}
        try:
            for row in rows[:limit]:
                title = row.get("title")
                if not isinstance(title, str) or not title.strip() or len(title) > 800:
                    ranked.append(row)
                    continue
                if title not in seen:
                    result = decision(title, FIT, port=port, timeout=6)
                    seen[title] = result["p"] < threshold
                    attempts.append(
                        dict(
                            backend=selected,
                            threshold=threshold,
                            later=seen[title],
                            digest=hashlib.sha256(title.encode()).hexdigest(),
                            **result,
                        )
                    )
                (later if seen[title] else ranked).append(row)
        except (OSError, HTTPException, ValueError, KeyError, TypeError):
            attempts.append(dict(backend=selected, discarded_batch=True))
            continue
        return ranked + later + rows[limit:], attempts
    return rows, attempts


if __name__ == "__main__":
    data = json.load(sys.stdin)
    result = data["result"]
    rows, log = prioritize(
        result["articles"],
        os.getenv("RESEARCH_TRIAGE_BACKEND", "off"),
        os.getenv("RESEARCH_TRIAGE_FALLBACK", "off"),
        int(os.getenv("RESEARCH_TRIAGE_LIMIT", "24")),
    )
    with Path(sys.argv[1]).open("x") as out:
        json.dump(log, out)
    result["articles"] = rows
    print(json.dumps(data))
