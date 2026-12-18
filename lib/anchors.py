"""Provenance for individual quantities and contextual cues in verified text."""

import re

VALUE = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
NUMBER = re.compile(
    rf"(?<![\w./])(?:(?:[<>≤≥=]|[+−-])\s*)?{VALUE}"
    r"(?:\s*(?:%|mmHg|mg/dL|mmol/L|µg|mg|kg|mL|g|hours?|days?|weeks?|months?|years?)\b|%)?(?!\w)",
    re.IGNORECASE,
)
GROUP = re.compile(
    r"\s+(?:(?:healthy|adult|older|male|female|randomized)\s+){0,2}"
    r"(?:participants|subjects|patients|volunteers|men|women|adults|children|mice|rats|rabbits)\b",
    re.IGNORECASE,
)
SCOPE = re.compile(
    r"\b(?:in vitro|cell lines?|mice|rats|murine|rabbits|participants|patients|volunteers|adults|children)\b",
    re.IGNORECASE,
)
LIMIT = re.compile(
    r"\b(?:subgroup|overall|heterogeneity|uncertain\w*|bias|limitations?|no significant|not significant|no difference)\b",
    re.IGNORECASE,
)
UNIT = re.compile(r"\b(?:hours?|days?|weeks?|months?|years?)$", re.IGNORECASE)
DOSE = re.compile(r"\b(?:mg|µg|kg|mL|g)$", re.IGNORECASE)


PREPARATION = re.compile(
    r"\b(?:extracts?|formulation|capsules?|oil|powder|infusion|tablets?|eye drops|nanoparticles?|juice|supplementation)\b",
    re.IGNORECASE,
)
ARMS = re.compile(
    r"\b(?:combination of|combined with|co-administered with|plus|compared (?:with|to)|versus|alone|placebo|control group)\b|(?<=\s)\+(?=\s)",
    re.IGNORECASE,
)


def anchors(span):
    """Offsets address the normalized packet, never the PDF byte stream."""
    quote = span["quote"]
    rows = []

    def add(m, kind):
        rows.append(
            dict(
                kind=kind,
                value=m[0],
                start=span["start"] + m.start(),
                end=span["start"] + m.end(),
            )
        )

    for m in NUMBER.finditer(quote):
        prefix = quote[: m.start()]
        suffix = quote[m.end() :]
        if re.search(r"[A-Za-z][-‐‑]$", prefix):
            continue
        if prefix.rfind("[") > prefix.rfind("]") or re.match(r"\s*\]", suffix):
            continue
        if re.fullmatch(r"(?:19|20)\d\d", m[0]) and re.search(
            r"\)\s*[.,]?", suffix[:2]
        ):
            continue
        if (
            re.search(r"\bn\s*=\s*$", prefix, re.IGNORECASE)
            or (re.search(r"\bn\s*$", prefix, re.IGNORECASE) and m[0].startswith("="))
            or GROUP.match(suffix)
        ) and re.fullmatch(r"=?\s*[0-9,]+", m[0]):
            kind = "sample"
        elif UNIT.search(m[0]):
            kind = "time"
        elif DOSE.search(m[0]) and not suffix.startswith("/"):
            kind = "dose"
        elif m[0].endswith("%"):
            kind = "percent"
        else:
            kind = "number"
        add(m, kind)
    for kind, pattern in (
        ("population", SCOPE),
        ("context", LIMIT),
        ("preparation", PREPARATION),
        ("arm", ARMS),
    ):
        for m in pattern.finditer(quote):
            add(m, kind)
    return sorted(rows, key=lambda a: a["start"])


def previous_overall(body, source):
    """Pair an explicit subgroup exception only with its immediately preceding null."""
    if not re.match(
        r"(?:however,?\s+)?(?:in (?:a |the )?|the |a )?subgroup\b",
        source["quote"],
        re.IGNORECASE,
    ):
        return
    prefix = body[: source["start"]].rstrip()
    start = max([m.end() for m in re.finditer(r"(?<=[.!?])\s+", prefix)] or [0])
    before = prefix[start:]
    if (
        not re.search(
            r"\b(?:overall|pooled|whole (?:group|cohort))\b", before, re.IGNORECASE
        )
        or not re.search(
            r"\b(?:no (?:significant |overall )?(?:difference|effect|change)|not significant)",
            before,
            re.IGNORECASE,
        )
        or re.search(r"#{1,6}|\bReferences\b", before, re.IGNORECASE)
    ):
        return
    return dict(source, start=start, quote=body[start : source["end"]])


def details(record, coverage):
    source = record["source"]
    qualifier = record["qualifier"]
    return dict(
        basis="abstract" if coverage == "abstract" else "article",
        evidence=anchors(source),
        limitations=anchors(qualifier) if qualifier else [],
        # A candidate phrase can be paraphrased. Record literal support only.
        phrases={
            k: dict(
                start=source["start"] + m.start(),
                end=source["start"] + m.end(),
                value=m[0],
            )
            for k in ("intervention", "population", "comparator", "outcome", "time")
            if record[k].strip()
            and (
                m := re.search(
                    r"(?<!\w)" + re.escape(record[k]) + r"(?!\w)",
                    source["quote"],
                    re.IGNORECASE,
                )
            )
        },
    )


def observed_sample(title, body):
    """Give a scope classifier one bounded view of measured, including preclinical, results."""
    body = re.split(
        r"(?:#{1,6}\s+|[.!?]\s+)(?:References|Bibliography)\b",
        body,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    signals = re.compile(
        r"\b(?:in vitro|in vivo|cell lines?|cultured cells|[a-z-]+ cells|mice|rats|murine|"
        r"rabbits|patients|adults|participants|animal models?|placebo|controls?)\b",
        re.IGNORECASE,
    )
    effect = re.compile(
        r"\b(?:inhibited|lowered|reduced|increased|improved|decreased|attenuated|"
        r"prevented|no difference|no significant|not significant|failed to|suppressed)\b",
        re.IGNORECASE,
    )
    selected = []
    end = 0
    for m in signals.finditer(body):
        start = max(0, m.start() - 180)
        if start < end:
            continue
        part = body[start : m.end() + 240]
        if effect.search(part):
            selected.append(part)
            end = start + len(part)
            if len(selected) == 4:
                break
    return "\n".join([title[:400], *selected]) if selected else ""


def response_rate_preserved(quote, claim):
    """A responder fraction does not quantify the magnitude of the average change."""
    pattern = (
        r"\b\d+(?:\.\d+)?\s*%\s+of\s+(?:the\s+)?(?:participants|patients|subjects|adults|volunteers)"
        r"[^.!?]{0,100}?\b(?:experienced|achieved|had|reported|reached|showed|met)\b"
        r"[^.!?]{0,32}?(\d+(?:\.\d+)?)\s*%\s+(?:reduction|improvement|decrease|increase|decline|change)\b"
    )
    cutoffs = re.findall(pattern, quote, re.IGNORECASE)
    if not cutoffs:
        return True
    fraction = re.search(
        r"\b(?:proportion|percentage|fraction|share|responders?|response rates?|more (?:participants|patients|subjects)|"
        r"fewer (?:participants|patients|subjects))\b|\d\s*%\s+of\b",
        claim,
        re.IGNORECASE,
    )
    return bool(fraction) and all(
        re.search(
            r"(?<![\d.])"
            + re.escape(value)
            + r"\s*%\s+(?:reduction|improvement|decrease|increase|decline|change)\b",
            claim,
            re.IGNORECASE,
        )
        for value in cutoffs
    )
