"""Taxonomy, destination resolution, editorial mappings, and optional biomedical embedding reranking.

Distinguishes:
- subject: exact natural substance investigated (always preserved in evidence)
- destination: encyclopedia article path in the current content catalog
- heading path: parent headings + specific topic

Catalog-only matching is always the default. Optional EmbeddingGemma Biomed reranking
runs offline on CPU without introducing any vector database or daemon.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict

_COMBINATION_SPLIT_RE = re.compile(
    r"\s+(?:and|plus|\+|with|combined with|co[- ]?administered with|co[- ]?supplemented with)\s+",
    re.IGNORECASE,
)
_MODIFIER_STRIP_RE = re.compile(
    r"\b(?:phytosomal|liposomal|nano[- ]?|standardized|aqueous|ethanolic|methanolic|hydroalcoholic|"
    r"ozonated|fermented|dietary|oral|topical|supplementation|supplements?|root|leaf|seed)\b",
    re.IGNORECASE,
)
_FORMULATION_STRIP_RE = re.compile(
    r"\b(?:extracts?|supplementation|supplements?|oil|oils|gel|powder|capsules?|tablets?|"
    r"juice|tea|phytosomal|liposomal|nano[- ]?|standardized|aqueous|ethanolic|methanolic|hydroalcoholic|"
    r"ozonated|fermented|dietary|oral|topical|nanoparticles?|formulations?|root)\b",
    re.IGNORECASE,
)
_VITAMIN_VARIANT_RE = re.compile(r"\b(vitamin\s+[a-z])\d+\b", re.IGNORECASE)
_STOP_TOKENS = {
    "with",
    "from",
    "treatment",
    "extract",
    "supplementation",
    "acid",
    "acids",
    "group",
    "seed",
    "powder",
    "combined",
    "plus",
    "high",
    "dose",
    "dietary",
    "natural",
    "compound",
    "compounds",
    "therapy",
    "active",
}


def norm_key(value: str) -> str:
    name = unicodedata.normalize("NFC", (value or "").casefold())
    name = re.sub(r"[\s‐‑–-]+", " ", name).strip()
    return re.sub(r"^what (?:are|is) ", "", name).rstrip("?")


def _singular(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith("es") and not token.endswith(("ses", "ces")):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _strip_parenthetical(subject: str) -> tuple[str, str | None]:
    m = re.fullmatch(r"(.+?)\s*\(([A-Za-z][A-Za-z0-9/‐‑–-]{1,12})\)", subject.strip())
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return subject.strip(), None


def detect_combination(subject: str) -> list[str]:
    """Split a combination intervention into component names when explicitly joined."""
    parts = [p.strip(" ,;:") for p in _COMBINATION_SPLIT_RE.split(subject or "") if p.strip()]
    # Ignore chemical names like "vitamin B and C" only? No, keep >=2 distinct meaningful parts
    return parts if len(parts) >= 2 else []


def resolve_destination(
    pages: dict[str, list[str]],
    subject: str,
    *,
    explicit_destination: str = "",
    confirmed_mappings: dict[str, str] | None = None,
    encode=None,
) -> dict:
    """Resolve subject against the catalog, confirmed editorial mappings, and optional embeddings.

    Never auto-routes ambiguous names, constituents, mixtures, or stale destinations.
    Returns structured rationale (`match_reason`), candidate suggestions (`candidates`),
    combination breakdown (`combination_parts`), and stale warnings.
    """
    all_pages = {p for paths in pages.values() for p in paths}
    base_raw, paren_code = _strip_parenthetical(subject)
    k_full = norm_key(subject)
    k_base = norm_key(base_raw)
    k_code = norm_key(paren_code) if paren_code else ""
    candidates: list[dict] = []
    seen_cand: set[str] = set()

    def add_candidate(path: str, reason: str, score: float, relationship: str = "lead"):
        if path not in all_pages or path in seen_cand:
            return
        seen_cand.add(path)
        candidates.append(
            {
                "page": path,
                "reason": reason,
                "relationship": relationship,
                "score": round(float(score), 4),
            }
        )

    # 1. Explicit manual destination override (highest priority; detects stale/removed pages!)
    if explicit_destination:
        if explicit_destination in all_pages:
            return {
                "page": explicit_destination,
                "match_reason": "explicit_override",
                "ambiguous": [],
                "candidates": [
                    {
                        "page": explicit_destination,
                        "reason": "Explicit editor override",
                        "relationship": "override",
                        "score": 1.0,
                    }
                ],
                "combination_parts": detect_combination(subject),
                "stale_destination": False,
                "warning": "",
            }
        return {
            "page": None,
            "match_reason": "stale_override",
            "ambiguous": [],
            "candidates": [],
            "combination_parts": detect_combination(subject),
            "stale_destination": True,
            "warning": f"Saved destination '{explicit_destination}' is no longer in the catalog. Re-select manually.",
        }

    # 2. Confirmed editorial mapping layer (from prior human decisions, checked against live catalog)
    if confirmed_mappings:
        mapped = confirmed_mappings.get(k_full) or confirmed_mappings.get(k_base)
        if mapped:
            if mapped in all_pages:
                return {
                    "page": mapped,
                    "match_reason": "confirmed_editorial_mapping",
                    "ambiguous": [],
                    "candidates": [
                        {
                            "page": mapped,
                            "reason": "Previously confirmed editorial mapping",
                            "relationship": "confirmed_mapping",
                            "score": 1.0,
                        }
                    ],
                    "combination_parts": detect_combination(subject),
                    "stale_destination": False,
                    "warning": "",
                }
            # Stale confirmed mapping: surface warning, do NOT silently redirect!
            stale_warn = (
                f"Previously confirmed mapping '{mapped}' no longer exists in catalog."
            )
        else:
            stale_warn = ""
    else:
        stale_warn = ""

    # 3. Combination intervention detection (never auto-route a multi-ingredient mixture to one page silently!)
    combo_parts = detect_combination(base_raw)
    if combo_parts:
        for part in combo_parts:
            pk = norm_key(part)
            for p in pages.get(pk, []):
                add_candidate(
                    p,
                    f"Component of combination intervention ({part})",
                    0.85,
                    relationship="combination_component",
                )
            stripped = norm_key(_FORMULATION_STRIP_RE.sub(" ", part))
            if stripped and stripped != pk:
                for p in pages.get(stripped, []):
                    add_candidate(
                        p,
                        f"Base substance of component ({part})",
                        0.75,
                        relationship="combination_component",
                    )
        # Check if the exact combination itself has its own dedicated page
        exact_combo = pages.get(k_full, []) or pages.get(k_base, [])
        if len(exact_combo) == 1:
            return {
                "page": exact_combo[0],
                "match_reason": "exact_title_or_alias",
                "ambiguous": [],
                "candidates": candidates,
                "combination_parts": combo_parts,
                "stale_destination": bool(stale_warn),
                "warning": stale_warn,
            }
        return {
            "page": None,
            "match_reason": "combination_needs_review",
            "ambiguous": [],
            "candidates": candidates[:5],
            "combination_parts": combo_parts,
            "stale_destination": bool(stale_warn),
            "warning": (
                stale_warn + " " if stale_warn else ""
            )
            + "Combination intervention detected. Keep all ingredients in the statement and choose destination explicitly.",
        }

    # 4. Exact title / filename / alias / acronym match
    for lookup_key, reason in (
        (k_full, "exact_title_or_alias"),
        (k_base, "exact_title_without_acronym"),
        (k_code, "exact_abbreviation"),
    ):
        if not lookup_key:
            continue
        matches = pages.get(lookup_key, [])
        if len(matches) == 1:
            return {
                "page": matches[0],
                "match_reason": reason,
                "ambiguous": [],
                "candidates": [
                    {
                        "page": matches[0],
                        "reason": reason.replace("_", " "),
                        "relationship": "exact",
                        "score": 1.0,
                    }
                ],
                "combination_parts": [],
                "stale_destination": bool(stale_warn),
                "warning": stale_warn,
            }
        if len(matches) > 1:
            for p in matches:
                add_candidate(p, "Ambiguous exact match", 0.95, relationship="ambiguous")
            return {
                "page": None,
                "match_reason": "ambiguous_exact_match",
                "ambiguous": matches,
                "candidates": candidates,
                "combination_parts": [],
                "stale_destination": bool(stale_warn),
                "warning": (stale_warn + " " if stale_warn else "")
                + "Multiple catalog pages match this name. Choose explicitly.",
            }

    # 5. Singular / plural exact normalization (e.g. "Flavonoid" <-> "Flavonoids")
    k_sing = " ".join(_singular(w) for w in k_base.split())
    plural_matches = set()
    for name, paths in pages.items():
        if " ".join(_singular(w) for w in name.split()) == k_sing and k_sing:
            plural_matches.update(paths)
    if len(plural_matches) == 1:
        p = next(iter(plural_matches))
        return {
            "page": p,
            "match_reason": "singular_plural_match",
            "ambiguous": [],
            "candidates": [
                {
                    "page": p,
                    "reason": "Singular/plural catalog match",
                    "relationship": "inflection",
                    "score": 0.95,
                }
            ],
            "combination_parts": [],
            "stale_destination": bool(stale_warn),
            "warning": stale_warn,
        }
    for p in sorted(plural_matches):
        add_candidate(p, "Singular/plural match", 0.9, relationship="ambiguous")

    # 6. Formulation / extract / constituent relationship (SUGGESTION ONLY — never silent auto-route!)
    vit_norm = norm_key(_VITAMIN_VARIANT_RE.sub(r"\1", base_raw))
    mod_stripped = norm_key(_MODIFIER_STRIP_RE.sub(" ", vit_norm))
    form_stripped = norm_key(_FORMULATION_STRIP_RE.sub(" ", vit_norm))
    for candidate_key, score, label in (
        (mod_stripped, 0.88, "Modified/supplemented form"),
        (form_stripped, 0.82, "Formulation/extract match"),
    ):
        if candidate_key and candidate_key != k_base:
            cand_sing = " ".join(_singular(w) for w in candidate_key.split())
            for name, paths in pages.items():
                if name == candidate_key or " ".join(_singular(w) for w in name.split()) == cand_sing:
                    for p in paths:
                        add_candidate(
                            p,
                            f"{label} for '{candidate_key}' (keep exact formulation in text)",
                            score,
                            relationship="formulation_or_extract",
                        )

    # 7. Token overlap lexical leads (duplicate page prevention & constituent leads)
    subj_tokens = {
        _singular(w)
        for w in k_base.split()
        if len(w) >= 4 and w not in _STOP_TOKENS
    }
    scored_lexical: dict[str, tuple[float, str]] = {}
    if subj_tokens:
        for name, paths in pages.items():
            name_tokens = {
                _singular(w)
                for w in name.split()
                if len(w) >= 3 and w not in _STOP_TOKENS
            }
            common = subj_tokens & name_tokens
            if not common:
                continue
            jaccard = len(common) / len(subj_tokens | name_tokens)
            cov = len(common) / max(1, len(name_tokens))
            score = 0.5 * jaccard + 0.3 * cov
            for p in paths:
                prev = scored_lexical.get(p)
                if prev is None or score > prev[0]:
                    scored_lexical[p] = (score, f"Shared terms: {', '.join(sorted(common))}")
    for p, (sc, reason) in sorted(
        scored_lexical.items(), key=lambda kv: (-kv[1][0], kv[0])
    )[:5]:
        add_candidate(p, reason, sc, relationship="lexical_lead")

    # 8. Optional biomedical embedding reranking/candidate retrieval (only when encode is explicitly supplied)
    if encode is not None and all_pages:
        page_titles = defaultdict(list)
        for name, paths in pages.items():
            for p in paths:
                if len(name) >= 3:
                    page_titles[p].append(name)
        pool_paths = sorted(page_titles)
        labels = [
            "title: " + sorted(page_titles[p], key=len, reverse=True)[0] + " | text: " + ", ".join(sorted(page_titles[p])[:4])
            for p in pool_paths
        ]
        vecs = encode(["title: none | text: " + subject, *labels])
        q_vec = [float(x) for x in vecs[0]]
        q_norm = math.hypot(*q_vec) or 1.0
        q_unit = [x / q_norm for x in q_vec]
        emb_scores = []
        for p, v in zip(pool_paths, vecs[1:], strict=True):
            fv = [float(x) for x in v]
            n = math.hypot(*fv) or 1.0
            cos = sum(a * (b / n) for a, b in zip(q_unit, fv, strict=True))
            emb_scores.append((cos, p))
        emb_scores.sort(reverse=True)
        for cos, p in emb_scores[:3]:
            if cos >= 0.45:
                add_candidate(
                    p,
                    f"Biomedical embedding similarity ({cos:.2f})",
                    cos,
                    relationship="semantic_lead",
                )

    candidates.sort(key=lambda c: (-c["score"], c["page"]))
    return {
        "page": None,
        "match_reason": "unresolved_with_leads" if candidates else "unresolved",
        "ambiguous": [],
        "candidates": candidates[:5],
        "combination_parts": [],
        "stale_destination": bool(stale_warn),
        "warning": stale_warn,
    }
