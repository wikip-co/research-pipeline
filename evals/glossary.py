"""Deterministic, source-backed paper-specific glossary and conservative contextualization.

Extracts abbreviations, experimental group codes, populations, animal/cell models,
formulations, comparators, outcomes, and measurement units directly from the verified
source text with exact character offsets and supporting passages. Never guesses or
fabricates expansions outside the source.
"""

from __future__ import annotations

import html
import re
from collections import defaultdict

_STOP_WORDS = {"and", "of", "in", "for", "the", "to", "with", "on", "by", "a", "an", "as", "at", "or"}
_ABBR_PAREN_RE = re.compile(r"\(([A-Za-z][A-Za-z0-9/‐‑–-]{1,11})\)")
_ABBR_LIST_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9/‐‑–-]{1,10})\s*[:=,]\s*([A-Za-z][A-Za-z0-9\s‐‑–-]{3,80}?)(?=[;.\n]|$)"
)
_GROUP_DEF_RE = re.compile(
    r"\b([A-Za-z][A-Za-z0-9\s+/‐‑–-]{2,70}?(?:group|control|sham|treated|exposed|intervention|model|diet|supplemented))\s*\(([A-Za-z][A-Za-z0-9+/‐‑–-]{1,14})\)",
    re.IGNORECASE,
)
_COMPOUND_CODE_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9]{1,8})[-‐‑–]([A-Za-z][A-Za-z0-9]{1,8})\b")
_UNIT_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mg/kg/day|mg/kg|g/kg|µg/kg|ug/kg|mg/day|mg/d|g/day|g/d|µg/day|ug/day|"
    r"ng/mL|ng/ml|nmol/L|mmol/L|µmol/L|umol/L|pg/mL|pg/ml|U/mL|U/ml|IU/day|IU/L|IU|µM|uM|mM|nM|mg|µg|ug|mcg)\b"
)
_POPULATION_RE = re.compile(
    r"\b(?:(?:\d{1,5}\s+)?(?:adult\s+|elderly\s+|pregnant\s+|healthy\s+|active[- ]duty\s+)?"
    r"(?:patients?|participants?|subjects?|volunteers?|adults?|children|infants?|women|men|personnel)"
    r"(?:\s+(?:with|undergoing|having|diagnosed with|aged)\s+[A-Za-z0-9\s‐‑–-]{3,60}?)?)(?=[,.;:()]|\s+(?:were|was|had|who|received|and\b))",
    re.IGNORECASE,
)
_MODEL_RE = re.compile(
    r"\b(?:(?:adult\s+|male\s+|female\s+|albino\s+|aged\s+|young\s+|hypoxic\s+|human\s+|murine\s+|rat\s+|mouse\s+)*"
    r"(?:Wistar\s+rats?|Sprague[- ]Dawley\s+rats?|albino\s+rats?|C57BL/6[A-Za-z]*\s+mice|BALB/c\s+mice|"
    r"rats?|mice|zebrafish|rabbits?|PC12\s+cells?|HepG2\s+cells?|HeLa\s+cells?|SH-SY5Y\s+cells?|"
    r"mesenchymal\s+stromal\s+cells?|neural\s+stem\s+cells?|microglia|macrophages?|"
    r"[A-Za-z0-9-]+\s+cell\s+lines?|cultured\s+[a-z]+\s+cells?|in\s+vitro\s+[a-z]+\s+models?))\b",
    re.IGNORECASE,
)
_COMPARATOR_RE = re.compile(
    r"\b(?:compared\s+(?:with|to)|versus|vs\.?|relative\s+to)\s+(?:the\s+)?([A-Za-z0-9\s+/‐‑–-]{2,60}?)(?=[,.;:()]|\s+(?:group|and\s+the|at\s+\d))",
    re.IGNORECASE,
)
_FORMULATION_RE = re.compile(
    r"\b((?:phytosomal|liposomal|nano[- ]?|standardized|aqueous|ethanolic|methanolic|hydroalcoholic|ozonated|fermented)\s+[A-Za-z][A-Za-z0-9\s‐‑–-]{2,40}|"
    r"[A-Za-z][A-Za-z0-9‐‑–-]{3,30}\s+(?:extract|oil|gel|powder|capsule|tablet|juice|supplementation|co[- ]supplementation|plus\s+[A-Za-z][A-Za-z0-9‐‑–-]{2,30}|and\s+probiotics?))\b",
    re.IGNORECASE,
)
_OUTCOME_RE = re.compile(
    r"\b((?:[A-Za-z0-9/‐‑–-]+\s+){0,3}(?:scores?|levels?|concentrations?|activity|expression|incidence|recurrence|prevalence|mortality|survival|differentiation|apoptosis|proliferation|inflammation|oxidative stress|blood pressure|blood glucose|insulin sensitivity|cognitive performance|attention span))\b",
    re.IGNORECASE,
)

# Common non-abbreviation parenthetical tokens to ignore
_IGNORE_CODES = {
    "CI",
    "OR",
    "RR",
    "HR",
    "SD",
    "SE",
    "SEM",
    "IQR",
    "NS",
    "ND",
    "NA",
    "UK",
    "US",
    "USA",
    "EU",
    "DNA",
    "RNA",
    "PCR",
    "FIG",
    "TABLE",
    "REF",
    "ET",
    "AL",
    "VS",
    "IV",
    "II",
    "III",
    "VI",
    "VII",
    "VIII",
    "IX",
    "XI",
    "XII",
}


def _excerpt(body: str, start: int, end: int, pad: int = 80) -> str:
    left = max(0, start - pad)
    right = min(len(body), end + pad)
    return " ".join(body[left:right].split())


def _is_valid_code(code: str) -> bool:
    if len(code) < 2 or len(code) > 11:
        return False
    if code.upper() in _IGNORE_CODES:
        return False
    if re.fullmatch(r"\d+(?:\.\d+)?", code):
        return False
    # Reject all-lowercase normal words (like "(see)" or "(fig)")
    if code.islower():
        return False
    # Require at least one uppercase letter and not a simple capitalized common word > 4 chars
    if not any(ch.isupper() for ch in code):
        return False
    if len(code) >= 5 and code[0].isupper() and code[1:].islower():
        return False
    return True


def _subsequence_match(code_letters: str, words: list[str]) -> bool:
    """Check whether code_letters conservatively matches the candidate words in order.

    Rules:
    - First letter of code MUST match the first letter of words[0].
    - Every letter of code must match in order across words, preferring word initials,
      while allowing internal letters in biomedical terms (e.g. Neuropeptide Y -> NPY,
      eicosapentaenoic acid -> EPA, astaxanthin -> ATX, resveratrol -> RSV, Melatonin -> Mel).
    - Every content word (non-stopword) must contribute at least one matched letter.
    - No single-letter garbage prefix words.
    """
    if not words or not code_letters:
        return False
    # Reject phrases starting with stopwords or punctuation-like tokens
    if words[0].casefold() in _STOP_WORDS:
        return False
    cl = code_letters.casefold()
    if words[0][0].casefold() != cl[0]:
        return False
    # Exact initialism (with optional skipped stopwords)
    content = [w for w in words if w.casefold() not in _STOP_WORDS]
    all_initials = "".join(w[0].casefold() for w in words)
    content_initials = "".join(w[0].casefold() for w in content)
    if cl == all_initials or cl == content_initials:
        return True
    # Single-word abbreviation (e.g. Melatonin -> Mel, Control -> Cont, Astaxanthin -> ATX, Resveratrol -> RSV)
    if len(words) == 1:
        w = words[0].casefold()
        if len(w) <= len(cl) + 1:
            return False
        pos = 1
        for ch in cl[1:]:
            found = w.find(ch, pos)
            if found < 0:
                return False
            pos = found + 1
        return True
    # Multi-word ordered match where each content word contributes >= 1 letter and
    # each word's first matched letter is its initial (or follows immediately in hyphen/compound word).
    # Backtracking search over tiny (<= 8 word) windows is instant and exact.
    if len(words) > len(cl) + 2 or len(content) > len(cl):
        return False

    def match_from(ci: int, wi: int, used_words: int) -> bool:
        if ci == len(cl):
            # All remaining words must be stopwords? No, must have reached end of phrase!
            return wi == len(words)
        if wi == len(words):
            return False
        w = words[wi].casefold()
        # Option 1: skip a stopword if not at word 0
        if wi > 0 and w in _STOP_WORDS and match_from(ci, wi + 1, used_words):
            return True
        # Option 2: match >=1 letters in words[wi], starting with w[0]
        if w[0] != cl[ci]:
            return False
        # Try consuming k letters (1..min(3, remaining)) from w in order
        pos = 0
        for take in range(1, min(4, len(cl) - ci) + 1):
            ch = cl[ci + take - 1]
            if take == 1:
                pos = 1
            else:
                found = w.find(ch, pos)
                if found < 0:
                    break
                pos = found + 1
            if match_from(ci + take, wi + 1, used_words + 1):
                return True
        return False

    return match_from(0, 0, 0)


def _extract_long_form(before: str, code: str) -> tuple[str, int] | None:
    """Find the shortest valid long form immediately preceding `(CODE)`."""
    if code == "PARP" and before.lower().endswith("poly(adp-ribose) polymerase "):
        start = before.lower().rfind("poly(adp-ribose) polymerase")
        return "poly(ADP-ribose) polymerase", start

    # Strip trailing whitespace before '('
    stripped = before.rstrip()
    if not stripped:
        return None
    # Restrict search to the same sentence/clause boundary
    clause_cut = max(
        stripped.rfind("."),
        stripped.rfind(";"),
        stripped.rfind("\n"),
        stripped.rfind(":"),
    )
    window_start = max(0, len(stripped) - 140, clause_cut + 1)
    window = stripped[window_start:]

    # Tokenize words with positions
    tokens = list(re.finditer(r"[A-Za-z0-9]+(?:[-‐‑–][A-Za-z0-9]+)*", window))
    if not tokens:
        return None

    # Normalize code letters (strip trailing plural 's' if code is uppercase + trailing 's', e.g. GSPs, VDRAs)
    base_code = code[:-1] if len(code) >= 3 and code.endswith("s") and code[:-1].isupper() else code
    code_letters = re.sub(r"[^A-Za-z0-9]", "", base_code)
    if len(code_letters) < 2:
        return None

    # Search from shortest phrase (1 word) up to max(len(code_letters)+2, 7) words
    max_words = min(len(tokens), max(len(code_letters) + 2, 7))
    # First check split-hyphen subtokens as well as intact tokens
    for n in range(1, max_words + 1):
        span_tokens = tokens[-n:]
        raw_phrase = window[span_tokens[0].start() : span_tokens[-1].end()]
        # Reject phrases containing punctuation breaks or parentheses
        if any(ch in raw_phrase for ch in "()[]{}<>"):
            continue
        # Split hyphenated words into pieces for matching (e.g. "omega-3 fatty acids" or "transfusion-dependent thalassemia")
        words = re.findall(r"[A-Za-z0-9]+", raw_phrase)
        if not words or any(len(w) == 1 and w.casefold() not in {"y", "a", "b", "c", "d", "e", "k", "3", "6"} for w in words):
            continue
        # Prevent trivial match where phrase IS the code
        if raw_phrase.casefold() == code.casefold():
            continue
        if _subsequence_match(code_letters, words):
            abs_start = window_start + span_tokens[0].start()
            return raw_phrase.strip(), abs_start
    return None


def _normalize_phrase_case(phrase: str) -> str:
    if not phrase:
        return phrase
    if len(phrase) >= 2 and phrase[0].isupper() and phrase[1].islower():
        # Preserve proper scale/trial names like "Positive and Negative Syndrome Scale"
        # when multiple words are capitalized; otherwise lowercase sentence-start capitalization.
        caps = sum(1 for w in phrase.split() if w and w[0].isupper())
        if caps <= 1:
            return phrase[0].lower() + phrase[1:]
    return phrase


def _section_at(body: str, pos: int) -> str:
    """Estimate rough section label preceding character offset pos."""
    head = body[:pos]
    matches = list(
        re.finditer(
            r"(?im)^[ \t#*]*(?:\d+\.?\s+)?(abstract|introduction|background|methods?|materials and methods|results?|discussion|conclusions?|limitations?|abbreviations)\b",
            head,
        )
    )
    if matches:
        return matches[-1].group(1).strip().title()
    if pos < 2500:
        return "Abstract/Opening"
    return "Body"


def build_glossary(body: str, title: str = "") -> dict:
    """Build an evidence-backed paper-specific glossary with exact offsets and conflict tracking."""
    text = html.unescape(body or "")
    combined_title = html.unescape(title or "")
    raw_abbrs: dict[str, list[dict]] = defaultdict(list)

    # 1. Parenthetical definitions in title + body: "long form (CODE)"
    def scan_source(src_text: str, is_title: bool = False):
        for m in _ABBR_PAREN_RE.finditer(src_text):
            code = m.group(1)
            if not _is_valid_code(code):
                continue
            found = _extract_long_form(src_text[: m.start()], code)
            if not found:
                continue
            phrase, abs_start = found
            phrase = _normalize_phrase_case(phrase)
            entry = {
                "code": code,
                "expansion": phrase,
                "start": abs_start if not is_title else -1,
                "end": m.end() if not is_title else -1,
                "section": "Title" if is_title else _section_at(src_text, abs_start),
                "quote": (
                    src_text.strip()
                    if is_title
                    else _excerpt(src_text, abs_start, m.end())
                ),
            }
            raw_abbrs[code].append(entry)

    if combined_title:
        scan_source(combined_title, is_title=True)
    scan_source(text, is_title=False)

    # 2. Explicit Abbreviations section (e.g. "Abbreviations: EMF, electromagnetic field; Mel, melatonin")
    abbr_sec = re.search(r"(?im)^[ \t#*]*abbreviations?\b[:\s]*([^\n]{10,2000})", text)
    if abbr_sec:
        sec_offset = abbr_sec.start(1)
        for m in _ABBR_LIST_RE.finditer(abbr_sec.group(1)):
            code, phrase = m.group(1).strip(), m.group(2).strip()
            if not _is_valid_code(code) or len(phrase) < 4:
                continue
            words = re.findall(r"[A-Za-z0-9]+", phrase)
            base_code = code[:-1] if len(code) >= 3 and code.endswith("s") and code[:-1].isupper() else code
            code_letters = re.sub(r"[^A-Za-z0-9]", "", base_code)
            if words and _subsequence_match(code_letters, words):
                s_pos = sec_offset + m.start()
                e_pos = sec_offset + m.end()
                raw_abbrs[code].append(
                    {
                        "code": code,
                        "expansion": _normalize_phrase_case(phrase),
                        "start": s_pos,
                        "end": e_pos,
                        "section": "Abbreviations",
                        "quote": _excerpt(text, s_pos, e_pos),
                    }
                )

    abbreviations: dict[str, dict] = {}
    ambiguous: dict[str, list[dict]] = {}
    for code, entries in raw_abbrs.items():
        by_exp: dict[str, dict] = {}
        for e in entries:
            key = re.sub(r"[\s‐‑–-]+", " ", e["expansion"].casefold()).strip()
            # Collapse simple singular/plural variants of the exact same term
            # (e.g. "electromagnetic field" vs "electromagnetic fields").
            canon_key = key[:-1] if len(key) > 4 and key.endswith("s") and not key.endswith("ss") else key
            if canon_key not in by_exp:
                by_exp[canon_key] = e
            elif len(e["expansion"]) < len(by_exp[canon_key]["expansion"]):
                by_exp[canon_key] = e
        distinct = list(by_exp.values())
        if len(distinct) == 1:
            abbreviations[code] = {
                **distinct[0],
                "ambiguous": False,
                "occurrences": len(entries),
            }
            # Singular fallback for plural acronyms (e.g. GSPs -> GSP, VDRAs -> VDRA)
            if (
                code.endswith("s")
                and len(code) >= 3
                and code[:-1].isupper()
                and code[:-1] not in raw_abbrs
                and distinct[0]["expansion"].endswith("s")
            ):
                sing = (
                    distinct[0]["expansion"][:-1]
                    if not distinct[0]["expansion"].endswith("ss")
                    else distinct[0]["expansion"]
                )
                abbreviations[code[:-1]] = {
                    **distinct[0],
                    "code": code[:-1],
                    "expansion": sing,
                    "ambiguous": False,
                    "occurrences": len(entries),
                }
        else:
            ambiguous[code] = distinct

    # 3. Experimental group labels
    groups: dict[str, dict] = {}
    for m in _GROUP_DEF_RE.finditer(text):
        label = " ".join(m.group(1).split()).strip()
        code = m.group(2).strip()
        if len(code) < 2 or code.casefold() in {"n", "p", "sd", "se"}:
            continue
        if code not in groups:
            groups[code] = {
                "code": code,
                "label": label,
                "start": m.start(),
                "end": m.end(),
                "section": _section_at(text, m.start()),
                "quote": _excerpt(text, m.start(), m.end()),
            }

    # 4. Compound/hyphenated group codes built from defined terms (e.g. EMF-Mel, EMF-omega3)
    compound_groups: dict[str, dict] = {}
    # Prefer concise canonical abbreviation expansions over verbose group-clause labels.
    known_parts = {k.casefold(): v["label"] for k, v in groups.items()}
    known_parts.update({k.casefold(): v["expansion"] for k, v in abbreviations.items()})
    for m in _COMPOUND_CODE_RE.finditer(text):
        full_code = m.group(0)
        left_p, right_p = m.group(1), m.group(2)
        if full_code in abbreviations or full_code in groups or full_code in compound_groups:
            continue
        exp_l = known_parts.get(left_p.casefold())
        exp_r = known_parts.get(right_p.casefold())
        if exp_l and exp_r:
            compound_groups[full_code] = {
                "code": full_code,
                "parts": [
                    {"code": left_p, "expansion": exp_l},
                    {"code": right_p, "expansion": exp_r},
                ],
                "expansion": f"{exp_l} ({left_p})-{exp_r} ({right_p})",
                "start": m.start(),
                "end": m.end(),
                "quote": _excerpt(text, m.start(), m.end()),
            }
        elif exp_l and right_p.casefold().startswith(("omega", "vit")):
            compound_groups[full_code] = {
                "code": full_code,
                "parts": [{"code": left_p, "expansion": exp_l}],
                "expansion": f"{exp_l} ({left_p})-{right_p}",
                "start": m.start(),
                "end": m.end(),
                "quote": _excerpt(text, m.start(), m.end()),
            }

    # 5. Study context entities (populations, models, formulations, comparators, outcomes, units)
    def collect_matches(pattern, limit=12):
        found = []
        seen = set()
        for m in pattern.finditer(text):
            val = " ".join((m.group(1) if m.lastindex else m.group(0)).split()).strip(" ,.;:")
            if len(val) < 3:
                continue
            k = val.casefold()
            if k in seen:
                continue
            seen.add(k)
            found.append(
                {
                    "value": val,
                    "start": m.start(),
                    "end": m.end(),
                    "quote": _excerpt(text, m.start(), m.end(), pad=50),
                }
            )
            if len(found) >= limit:
                break
        return found

    return {
        "abbreviations": abbreviations,
        "ambiguous_abbreviations": ambiguous,
        "groups": groups,
        "compound_groups": compound_groups,
        "populations": collect_matches(_POPULATION_RE, 10),
        "models": collect_matches(_MODEL_RE, 10),
        "formulations": collect_matches(_FORMULATION_RE, 10),
        "comparators": collect_matches(_COMPARATOR_RE, 10),
        "outcomes": collect_matches(_OUTCOME_RE, 12),
        "units": collect_matches(_UNIT_RE, 15),
    }


def _relevant_glossary_entries(text: str, glossary: dict) -> dict:
    """Return only glossary items actually referenced in a given statement."""
    matched_abbrs = {}
    matched_ambig = {}
    matched_groups = {}
    matched_compounds = {}

    for code, info in glossary["abbreviations"].items():
        if re.search(r"(?<![A-Za-z0-9/‐‑–-])" + re.escape(code) + r"(?![A-Za-z0-9/‐‑–-])", text):
            matched_abbrs[code] = info
        elif info["expansion"].casefold() in text.casefold() and f"({code})" not in text:
            matched_abbrs[code] = info

    for code, defs in glossary["ambiguous_abbreviations"].items():
        if re.search(r"(?<![A-Za-z0-9/‐‑–-])" + re.escape(code) + r"(?![A-Za-z0-9/‐‑–-])", text):
            matched_ambig[code] = defs

    for code, info in glossary["groups"].items():
        if re.search(r"(?<![A-Za-z0-9/‐‑–-])" + re.escape(code) + r"(?![A-Za-z0-9/‐‑–-])", text):
            matched_groups[code] = info

    for code, info in glossary["compound_groups"].items():
        if re.search(r"(?<![A-Za-z0-9/‐‑–-])" + re.escape(code) + r"(?![A-Za-z0-9/‐‑–-])", text):
            matched_compounds[code] = info

    return {
        "abbreviations": matched_abbrs,
        "ambiguous_abbreviations": matched_ambig,
        "groups": matched_groups,
        "compound_groups": matched_compounds,
    }


def contextualize_statement(
    row: dict,
    glossary: dict,
    body: str,
    *,
    expand_abbreviations: bool = True,
    expand_compound_groups: bool = True,
    annotate_known_abbreviations: bool = False,
) -> dict:
    """Conservatively improve a standalone statement using verified paper-specific glossary entries.

    Returns a dict with:
      - text: updated wording (unchanged if already satisfactory)
      - changed: bool
      - additions: list of evidence-backed edits applied ({term, replacement, kind, start, end, quote})
      - notes: list of editorial warnings (ambiguous abbreviations, unresolved group codes, missing subject)
      - relevant_glossary: subset of glossary entries matched by this statement
    """
    original = html.unescape(row.get("text", ""))
    text = original
    additions: list[dict] = []
    notes: list[dict] = []
    relevant = _relevant_glossary_entries(text, glossary)

    # 1. Surface ambiguous abbreviations without modifying text
    for code, defs in relevant["ambiguous_abbreviations"].items():
        notes.append(
            {
                "kind": "ambiguous_abbreviation",
                "term": code,
                "message": f"'{code}' has multiple definitions in this paper ("
                + "; ".join(f"{d['expansion']} [{d['section']}]" for d in defs)
                + "). Verify meaning manually.",
                "evidence": defs,
            }
        )

    # 2. Expand compound/hyphenated group labels (e.g. EMF-Mel -> electromagnetic field (EMF)-melatonin (Mel))
    if expand_compound_groups:
        for code, info in relevant["compound_groups"].items():
            if info["expansion"].casefold() in text.casefold():
                continue
            pat = re.compile(
                r"(?<![A-Za-z0-9/‐‑–-])" + re.escape(code) + r"(?![A-Za-z0-9/‐‑–-])"
            )
            m = pat.search(text)
            if m:
                rep = info["expansion"]
                if m.start() == 0 and rep and rep[0].islower():
                    rep = rep[0].upper() + rep[1:]
                text = text[: m.start()] + rep + text[m.end() :]
                additions.append(
                    {
                        "kind": "compound_group",
                        "term": code,
                        "replacement": rep,
                        "start": info["start"],
                        "end": info["end"],
                        "quote": info["quote"],
                    }
                )

    # 3. Expand unambiguous abbreviations defined in the paper
    if expand_abbreviations:
        for code, info in relevant["abbreviations"].items():
            exp = info["expansion"]
            # Already expanded or parenthesized
            if exp.casefold() in text.casefold() or f"({code})" in text:
                if (
                    annotate_known_abbreviations
                    and exp.casefold() in text.casefold()
                    and f"({code})" not in text
                    and len(code) >= 2
                ):
                    m = re.search(
                        r"(?i)(?<![A-Za-z0-9-])" + re.escape(exp) + r"(?![A-Za-z0-9-])",
                        text,
                    )
                    if m:
                        rep = f"{m.group(0)} ({code})"
                        text = text[: m.start()] + rep + text[m.end() :]
                        additions.append(
                            {
                                "kind": "abbreviation_tag",
                                "term": exp,
                                "replacement": rep,
                                "start": info["start"],
                                "end": info["end"],
                                "quote": info["quote"],
                            }
                        )
                continue
            pat = re.compile(
                r"(?<![A-Za-z0-9/‐‑–-])" + re.escape(code) + r"(?![A-Za-z0-9/‐‑–-])"
            )
            m = pat.search(text)
            if m:
                lead = (
                    exp[0].upper() + exp[1:]
                    if m.start() == 0 and exp and exp[0].islower()
                    else exp
                )
                rep = f"{lead} ({code})"
                text = text[: m.start()] + rep + text[m.end() :]
                additions.append(
                    {
                        "kind": "abbreviation",
                        "term": code,
                        "replacement": rep,
                        "start": info["start"],
                        "end": info["end"],
                        "quote": info["quote"],
                    }
                )

    # 4. Surface experimental group codes defined in Methods so editors can inspect them
    for code, info in relevant["groups"].items():
        if info["label"].casefold() not in text.casefold():
            notes.append(
                {
                    "kind": "group_code",
                    "term": code,
                    "message": f"Experimental group code '{code}' refers to '{info['label']}'.",
                    "start": info["start"],
                    "end": info["end"],
                    "quote": info["quote"],
                }
            )

    # 5. Flag dangling opening reference ("These findings...", "This study...") when subject is missing
    subject = (row.get("subject") or "").strip()
    if (
        subject
        and re.match(r"^(?:These (?:findings|results)|This study|They|It)\b", text, re.IGNORECASE)
        and subject.casefold() not in text.casefold()
    ):
        notes.append(
            {
                "kind": "missing_subject",
                "term": subject,
                "message": f"Statement opens with a generic reference without naming '{subject}'.",
            }
        )

    # 6. Strip verified trailing citation markers like [88] or (45) copied from source
    quote = row.get("quote", "")
    markers = row.get("markers") or []
    if cm := re.search(r" (\[\d{1,3}(?:[,– -]+\d{1,3})*\]|\(\d{1,3}\))(?=[.!?]?$)", text):
        if cm.group(1) in markers or cm.group(1) in quote:
            removed = cm.group(1)
            text = text[: cm.start()] + text[cm.end() :]
            additions.append(
                {
                    "kind": "citation_marker_cleanup",
                    "term": removed,
                    "replacement": "",
                    "start": row.get("start", 0),
                    "end": row.get("end", 0),
                    "quote": quote[:200],
                }
            )

    # Keep length bounds sane; never silently corrupt text
    if not (10 <= len(text) <= 1200):
        text = original
        additions = []

    return {
        "text": text,
        "changed": text != original,
        "additions": additions,
        "notes": notes,
        "relevant_glossary": relevant,
    }
