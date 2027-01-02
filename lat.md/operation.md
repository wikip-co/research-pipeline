# From verified source to an editorial decision

Choose the entry point by side effect: single-paper dry runs, bounded autopilot batches, or private statement intake.

- [[bin/research-test]] drives one URL, backlog item, or offline replay packet (`--replay`, `--local-only`, `--publish`).
- [[bin/research-autopilot]] runs a `flock`-locked sequential queue with `RESEARCH_LOCK_HELD=1`, tab-delimited hold tracking (`-F '\t'`), Clef health checks on loopback port 8091, and clean early stops at `MAX_OPEN_PRS` or `MAX_PER_RUN`.
- [[scripts/bootstrap.sh]] installs the standalone CLIs and environment template without modifying content articles.

## Controller stages and safety stops

[[lib/controller.py#Job]] connects pre-scrape duplicate checks, archival, classification, drafting, and audit.

1. **Pre-scrape duplicate check:** Calls `markdown-wiki-tools check-ref` on known `RESEARCH_INPUT_DOI` before scraping (`already_cited`).
2. **Retraction & identity verification:** Holds retracted/withdrawn titles permanently (`retraction`), checks Crossref relations, and compares archive checksums with case-insensitive DOI and normalized title matching.
3. **Local drafting & audit:** Uses `LOCAL_LLM_BASE_URL` (default loopback port 8080) with no shell tools, validates findings via [[lib/findings.py]] and [[lib/review.py]], and pins zero-based offsets in `evidence.json`.
4. **Publish boundary:** Checks clean `main`, open-PR duplicates, and `--expected-diff-sha256`; read `result.action` and `result.disposition` even on exit 0.

## Troubleshooting and verification

Follow [[evals/intake.py#capture]] for private intake and [[evals/section_batch.py#measure]] for statement batches.

- Verify DOI, archive hash, coverage, normalized quote, and character offsets before judging wording.
- Inspect [[evals/glossary.py#build_glossary]] for source-backed abbreviations/groups and [[evals/taxonomy.py#resolve_destination]] for destination resolution.
- Re-run validation whenever a quote, source archive, or target page changes; see [[statements]] for ranking and evaluation rules.

## Run a private comparison

Use [[evals/exp0033.py]] for unseen 3-method comparisons or [[evals/paired_statements.py#prepare]] for paired abstract trials.

- **Unseen 3-method harness (EXP-0033):** [[evals/exp0033.py#collect_prior_exposures]] and [[evals/exp0033.py#screen_candidates]] exclude every previously seen paper before freezing manifests (`freeze_manifest`), staging masked tasks (`stage_three_method_schedule`), and scoring paper-level cluster bootstrap CIs (`evaluate_results`).
- **Desk replay:** [[evals/statement_index.py#read_desk]] reads a read-only desk snapshot (supporting `only_kept=True` and per-source error collection) and replays edits twice into an isolated private directory.

## Heading and taxonomy review

Combine [[evals/taxonomy.py#resolve_destination]] with [[evals/topic_paths.py#normalize]] to keep pages and nested headings consistent.

- [[evals/taxonomy.py#resolve_destination]] resolves destinations catalog-first, detects combinations via [[evals/taxonomy.py#detect_combination]], respects confirmed mappings, and supports an optional EmbeddingGemma similarity hook.
- [[evals/statement_index.py#heading]] normalizes heading variants on a mirror without altering source records; `--suggest-topics` surfaces up to five nearby heading pairs per subject for human review.

See [[statements|private statement extraction and evaluation]], [[diagrams|the system views]], and [[lat|the component overview]].
