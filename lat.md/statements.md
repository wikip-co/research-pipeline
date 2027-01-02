# Private statement extraction

The private batch path in [[evals/section_batch.py#measure]] verifies every quote against normalized source text before saving a review packet.

- **Inputs:** Verified paper folder (`article.txt`, `packet.json`, `verify.json`) and local Qwen on loopback port 8080.
- **Outputs:** Private `suggestions.json` containing draft digest, source hash, normalized offsets, citation markers, and optional shortlist highlights.
- **Safety stop:** Never writes to the wiki repo, never submits PRs, and never marks Scholar alerts processed.

## Statement types and non-lossy deduplication

[[evals/statements.py#build]] runs section-budgeted extraction across abstracts, results, discussions, conclusions, and limitations.

- **Explicit `Limitation` prompt:** Instructs extraction of study constraints, caveats, small samples, short duration, missing controls, and generalizability limits (restoring 8% limitation share in EXP-0033).
- **Non-lossy dedup:** Deduplicates strictly on `(subject, topic, kind, text, start, end)` so distinct endpoints, doses, signs, subjects, and evidence spans are never collapsed.
- **Domain awareness:** Reads `RESEARCH_WIKI_DOMAIN` when resolving known natural-item page names.
- **Empty-abstract lead:** When a verified abstract yields zero statements, [[evals/statements.py#abstract_lead]] can offer one closing source sentence naming a catalog item from the title.

## Reading shortlists and recommended defaults

[[evals/shortlists.py#choose]] ranks original candidate ordinals without hiding or deleting the remaining pool.

| Ranking | Behavior | Status |
| --- | --- | --- |
| `clef` | Descending local Clef-2 score (default 3 slots, solo-GPU sequential) | **Recommended** (EXP-0033 / ADR-0020) |
| `current` | Source review order highlights | Deterministic fallback (no Clef needed) |
| `position` | Explicit abstract summaries, then later passages per section | Baseline arm |
| `hybrid` | Clef list plus additional position selections (up to 2× limit) | Experimental comparison |
| `coverage` | Alternates sections by highest priority passage (cap 25) | Experimental comparison |
| `balanced` | Reserves finding, qualification, and background slots | **Retired from defaults** (kept for frozen comparison replay) |

- If Clef is unavailable, interactive shortlists fall back to `position` for the whole paper and log the fallback; pass `strict_clef=True` to fail closed.
- [[evals/shortlists.py#clean]] defaults to `strip_p_values=False` so statistical p-values are preserved unless explicitly requested.

## Source-backed paper glossary

[[evals/glossary.py#build_glossary]] builds a deterministic glossary directly from the verified paper text without LLM invention.

- Extracts paper-defined abbreviations (separating ambiguous codes), treatment/compound group codes, experimental models, populations, units, and comparators with exact source offsets.
- [[evals/glossary.py#contextualize_statement]] produces opt-in contextual notes and rewrite suggestions used by `research-dashboard` without silently mutating saved wording.

## Catalog-first taxonomy resolution

[[evals/taxonomy.py#resolve_destination]] matches each statement's subject to an existing wiki page using the live catalog first.

- Detects multi-ingredient combinations via [[evals/taxonomy.py#detect_combination]], prioritizes editor-confirmed mappings, flags stale destinations, and accepts an optional EmbeddingGemma similarity hook for unresolved leads.
- [[evals/topic_paths.py#normalize]] validates up to three parent headings (`topic_parents`) from broad to narrow; [[evals/wording.py#check_expansions]] flags unfamiliar words before parenthesized abbreviations.

## Unseen 3-method evaluation (EXP-0033)

[[evals/exp0033.py]] evaluates shortlist methods on genuinely unseen papers with strict leakage prevention.

- **Prior-exposure exclusion:** [[evals/exp0033.py#collect_prior_exposures]] and [[evals/exp0033.py#screen_candidates]] strip any DOI, URL, or normalized title seen in prior trials, batches, or desk reviews.
- **Reproducible staging:** [[evals/exp0033.py#freeze_manifest]] pins git revisions and candidate hashes; [[evals/exp0033.py#stage_three_method_schedule]] creates masked tasks for the dashboard's `exp0033` round.
- **Cluster inference:** [[evals/exp0033.py#evaluate_results]] computes paper-level cluster bootstrap confidence intervals across methods.

## Second-look recovery and omission audits

Use `--second-look` or [[evals/audit_empty.py#audit]] only in fresh private directories so baseline runs stay untouched.

- [[evals/reading_checks.py#targets]] and [[evals/reading_checks.py#recover]] inspect unrepresented closing or qualifying passages when fewer than three distinct ranges are covered, returning up to three source-backed sentences.
- [[evals/statements.py#archived_abstract]] (`--recover-abstracts`) locates structured abstract boundaries in full-text archives only when both ends match normalized text cleanly.
- [[evals/audit_reading.py#run]] replays 3- and 4-slot budgets offline without model calls.
