"""Cheap source-vocabulary checks for the private statement desk."""

import re

ACRONYM = re.compile(r"\(([A-Z][A-Z0-9/‐‑–-]{1,9}s?)\)")
WORD = re.compile(r"[a-z]+")


def vocabulary(body):
    return {w.removesuffix("s") for w in WORD.findall(body.casefold())}


def check_expansions(text, words):
    """Find unfamiliar terms directly before parenthetical abbreviations.

    This is a reading cue. The presence of both words elsewhere in a paper
    cannot establish that the two terms belong together.
    """
    result = []
    for match in ACRONYM.finditer(text):
        prefix = text[max(0, match.start() - 120) : match.start()]
        near = WORD.findall(prefix.casefold())[-2:]
        if any(len(w) > 4 and w.removesuffix("s") not in words for w in near):
            result.append(match[1])
    return list(dict.fromkeys(result))
