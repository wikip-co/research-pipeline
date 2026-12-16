"""Bounded, local-only decisions. No answer grants publication rights."""
import json
import math
import time
from http.client import HTTPConnection

FIT = ("Is the primary research evaluating health outcomes of an administered natural "
       "substance, food, plant, nutrient or probiotic? Prognosis, diagnostic tests, "
       "microbiome sampling, vaccines and engineered cell therapies alone do not qualify.")
SUPPORT = ("Does the supplied evidence directly support the entire claim, with the same "
           "population, treatment, comparator, time, direction and statistics? Answer no "
           "for overstated certainty, dosage advice or benefit inferred from a null result.")


def decision(text, question, *, port=8091, timeout=20):
    payload = {"model": "nemotron-3.5-decision-8b-bf16" if port == 8095 else "clef-2", "state": {"message": text[:3500]},
               "questions": {"check": {"type": "noul", "instructions": question}}}
    conn = HTTPConnection("127.0.0.1", port, timeout=timeout)
    start = time.monotonic()
    try:
        conn.request("POST", "/v1/systemone", json.dumps(payload),
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("decision service unavailable")
        value = json.loads(response.read(65536))["answers"]["check"]["noul"]
        if type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError("invalid decision probability")
        return {"p": value, "ms": round(1000 * (time.monotonic() - start))}
    finally:
        conn.close()


def support(claim, quote):
    if not quote or len(claim) + len(quote) > 3400:
        raise ValueError("claim or evidence cannot be evaluated in full")
    return decision(f"Claim: {claim}\nEvidence: {quote}", SUPPORT)
