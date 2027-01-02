# research-pipeline

Orchestrate single-paper verification and publishing, plus private statement extraction, glossary building, taxonomy resolution, and blind evaluations.

## What it owns

Coordinates the standalone `wikip-co` CLIs along two separate paths: bounded article drafting and private statement review.

| Path | Key modules | Outputs & safety stops |
| --- | --- | --- |
| **Controller & Autopilot** | [[lib/controller.py#Job]], [[bin/research-test]], [[bin/research-autopilot]] | Pre-scrape `check-ref`, permanent `retraction` holds, diff SHA-256 pinning, `flock`, clean `MAX_OPEN_PRS` stops |
| **Private Statements** | [[evals/statements.py#build]], [[evals/section_batch.py#measure]], [[evals/shortlists.py#choose]] | Section-budgeted claims (with `Limitation`), non-lossy dedup, `clef` 3-slot shortlist / `current` fallback |
| **Glossary & Taxonomy** | [[evals/glossary.py#build_glossary]], [[evals/taxonomy.py#resolve_destination]], [[evals/topic_paths.py#normalize]] | Source-backed abbreviations/models/groups and catalog-first destination resolution |
| **Evaluation & Replay** | [[evals/exp0033.py#evaluate_results]], [[evals/statement_index.py#read_desk]], [[evals/reading_checks.py#recover]] | Prior-exposure screening, paper-level cluster bootstrap CIs, isolated desk replay |

See the [system handbook](https://wikip-co.github.io/wikip-research-project/) for handoffs and [component diagrams](https://github.com/wikip-co/research-pipeline/tree/main/docs/diagrams) for visual flows.

## Operating rule

Bind every claim to a verified archive hash and zero-based offsets in normalized text; keep private artifacts outside Git.

- Rank highlights separately from collecting statements so null results, limitations, and experimental models remain inspectable.
- Never silently substitute a different paper on DOI or title mismatch.

## Verification

Run the offline pytest suite before changing controller, extraction, glossary, taxonomy, or evaluation logic.

- Run `uv run pytest -v` covering [[tests/test_controller.py]], [[tests/test_statements.py]], [[tests/test_shortlists.py]], [[tests/test_glossary.py]], [[tests/test_taxonomy.py]], and [[tests/test_exp0033.py]].
- Compare the same archived packet before and after parser changes; quote matching never proves paraphrase accuracy.

## Source sections

Read the private statement guide for shortlist rankings, glossary context, and evaluation harnesses.

- [[statements]] — Statement extraction, shortlists, glossary, taxonomy, and EXP-0033 evaluation.

## Explore

Trace one paper through the controller or view the architecture and module diagrams.

- [[operation|From verified source to an editorial decision]]
- [[diagrams|Architecture and behavior]]
- [All components](https://wikip-co.github.io/wikip-research-project/repositories/)
