# research-pipeline

[Published guide](https://wikip-co.github.io/research-pipeline/) · [Component guide](lat.md/lat.md) · [Research handbook](https://wikip-co.github.io/wikip-research-project/)

[Architecture, commands, modules and behavior diagrams](docs/diagrams/README.md)

Workspace bootstrap, single-paper/autopilot controller (`research-test`, `research-autopilot`), and private statement-extraction, glossary, taxonomy, and evaluation toolkit (`evals/`) for the `wikip-co` scholarly research toolchain.

## Two Workflows at a Glance

| Workflow | Entry points | What it does | Safety stop |
| --- | --- | --- | --- |
| **1. Controller & Autopilot** | `bin/research-test`, `bin/research-autopilot`, `lib/controller.py` | Pre-scrape `check-ref`, scrape/archive, verify checksum & identity, classify scope, draft on an existing wiki page, audit quotes, and optionally open a draft PR | Holds retractions permanently (`retraction`), enforces open-PR cap (`MAX_OPEN_PRS`), pins diff SHA-256, never pushes without `--publish` |
| **2. Private Statements & Evals** | `evals/intake.py`, `evals/section_batch.py`, `evals/statements.py`, `evals/exp0033.py` | Extracts section-budgeted statements (including `Limitation` claims), builds a source-backed paper glossary (`glossary.py`), ranks reading shortlists (`shortlists.py`), resolves destinations (`taxonomy.py`), and runs unseen evaluations (`exp0033.py`) | Never submits PRs or marks alerts processed; stores private excerpts outside Git |

## Workspace Layout

Running `./scripts/bootstrap.sh` organizes all project repositories and data under `$WORKSPACE` (default `$HOME/Projects/wikip-research-project`):

```text
$WORKSPACE/
├── research-pipeline/         # Controller, autopilot, bootstrap scripts, evals/ statement & evaluation modules
├── research-dashboard/        # Private editorial desk & multi-paper article composition UI
├── local-inference-setup/     # Local llama.cpp systemd units, model-swap & health scripts
├── research-skills/           # Lean research-pipeline SKILL.md + references/
├── scholar-alerts/            # Google Scholar alert SQLite catalog (data/alerts.db gitignored)
├── scholar-scraper/           # Pluggable scraper (http, browse, firecrawl, agent-browser)
├── study-type-classifier/     # Zero-dep study design & subject-scope classifier
├── source-archiver/           # Immutable PDF/HTML/PNG archival + optional Proton Drive upload
├── markdown-wiki-tools/       # Search, entity matching, frontmatter/footnote lint, check-ref
├── wiki-research-publisher/   # Deterministic --plan validation, rendering & isolated draft PRs
├── cloudinary-uploader/       # Single & batch Cloudinary media uploader
├── content/                   # Target Markdown wiki repository (wikip-co/content)
├── wikip.co/                  # Downstream Hexo site repo (wikip-co/wikip.co)
├── archives/                  # Local immutable paper archives (gitignored)
├── backups/                   # Local SQLite backups
└── logs/                      # Autopilot digests, per-article receipts, decisions.tsv & cooldown state
```

## Prerequisites & One-Time Auth

- Linux with `git`, `uv`, `curl`, `jq`, `poppler`, and `flock` (`util-linux`).
- Python 3.12+ (managed by `uv`).
- A local OpenAI-compatible inference server on loopback port 8080 (`LOCAL_LLM_BASE_URL`) — see [`wikip-co/local-inference-setup`](https://github.com/wikip-co/local-inference-setup).
- Optional Clef-2 decision server on loopback port 8091 (`clef2-llm.service`).
- One-time local credentials stored in the user config directory (`$HOME/.config/`, never commit):
  - **GitHub CLI (`gh auth login`)**: required only for draft PR publishing and open-PR caps.
  - **Google Workspace CLI (`gws auth login`)**: required only for `scholar-alerts sync`.
  - **Browse relay (`browse status`)**: optional real-browser scraper backend (`OPENCODE_BROWSER_AUTO_UPDATE=off` keeps custom fork builds intact).

## Quick Start

```bash
# 1. Bootstrap all standalone CLIs, symlinks, and env template
./scripts/bootstrap.sh

# 2. Review $HOME/.config/research-pipeline.env
#    Set RESEARCH_POLICY_FILE, RESEARCH_WIKI_DOMAIN, and LOCAL_LLM_BASE_URL

# 3. Start local inference (loopback port 8080)
systemctl --user start research-llm

# 4. Run the offline unit test suite
uv run pytest -v
```

Optional workstation helpers:
- `./scripts/setup-browse.sh`: builds the local `browse` fork binary.
- `./scripts/setup-freehand.sh`: installs interactive `freehand-local` (unsandboxed — keep interactive only; the batch controller never exposes a shell to models).

## Workflow 1: Controller & Autopilot

### Single-paper runs (`research-test`)

```bash
# Dry-run on a URL (stops after publisher draft --plan)
research-test "https://example.org/paper"

# Dry-run on the next unprocessed selected alert
research-test --backlog

# Offline replay of a saved packet (set RESEARCH_REPLAY_PLAN to reuse a plan)
research-test --replay /path/to/packet.json

# Isolated local branch commit only (published: false, local_commit: true)
research-test --local-only "https://example.org/paper"

# Open a GitHub draft PR after validation and diff SHA-256 verification
research-test --publish "https://example.org/paper"
```

What `lib/controller.py` checks on every paper:
1. **Pre-scrape duplicate check:** When `RESEARCH_INPUT_DOI` is known, calls `markdown-wiki-tools check-ref` before scraping so already-cited papers exit early (`already_cited`).
2. **Retraction & identity guard:** Flags retracted/withdrawn titles with permanent `retraction` holds, checks Crossref relations/preprints, and verifies archive checksums with case-insensitive DOI and whitespace-normalized title matching.
3. **Model & validation:** Reads `LOCAL_LLM_BASE_URL` (default loopback port 8080) with no shell tools, classifies study design/scope, matches the target domain (`RESEARCH_WIKI_DOMAIN`), validates numeric/quote/animal support with at most one local correction pass, and pins exact zero-based offsets in `evidence.json`.
4. **Publish guard:** Requires clean `main`, fast-forwards from origin, verifies no open PR touches the same page or source, and passes `--expected-diff-sha256` to `wiki-research-publisher`.

### Bounded overnight batches (`research-autopilot`)

```bash
# Preview filtered queue without waking the LLM
research-autopilot --plan-only --no-sync --max-per-run 5

# 2-article dry-run batch (no PRs, no mark-processed)
research-autopilot --dry-run --no-sync --max-per-run 2

# Real bounded batch (defaults: MAX_PER_RUN=20, MAX_OPEN_PRS=20)
research-autopilot

# Optional daily systemd --user timer
./scripts/install-autopilot-timer.sh --no-enable
```

Key autopilot safeguards:
- **Single-instance lock (`flock`):** Prevents overlapping batches and exports `RESEARCH_LOCK_HELD=1` to child runs.
- **Tab-delimited hold ledger (`decisions.tsv`):** Parsed with `awk -F '\t'`; `retraction` holds never expire, editorial holds cool down 14 days, and open-page/base-change deferrals cool down 1 day.
- **Clean early stops:** Exits cleanly (`STOPPED_EARLY=1`) when `MAX_OPEN_PRS`, `MAX_PER_RUN`, or `MAX_ATTEMPTS` is reached.
- **Clef-2 health & GPU conflict checks:** Checks loopback port 8091 (`clef2-llm.service`) and verifies conflicting inference ports are free before auto-starting models.

## Workflow 2: Private Statements, Glossary, Taxonomy & Evaluations

All statement and evaluation artifacts stay in private directories outside Git (`umask 077`).

| Module | Role | Key behavior |
| --- | --- | --- |
| `evals/statements.py` | Section-budgeted statement extractor | Extracts `Finding`, `Authors' interpretation`, `Background`, `Cited background`, and `Limitation` (updated prompt restored 8% limitations in EXP-0033); non-lossy dedup on `(subject, topic, kind, text, start, end)`; respects `RESEARCH_WIKI_DOMAIN` |
| `evals/shortlists.py` | Reading shortlist selector | Sequential solo-GPU `clef` recommended at 3 slots (EXP-0033 / ADR-0020); `current` deterministic fallback; `balanced` retired from defaults; `strip_p_values=False` default; optional `strict_clef` |
| `evals/glossary.py` | Source-backed paper glossary | Deterministically extracts paper-defined abbreviations, compound group codes, experimental models, populations, units, and comparators (`build_glossary`, `contextualize_statement`) |
| `evals/taxonomy.py` | Destination resolver | Catalog-first matching, combination detection (`detect_combination`), confirmed editorial mapping support, and optional EmbeddingGemma similarity hook (`resolve_destination`) |
| `evals/exp0033.py` | 3-method unseen evaluation harness | Excludes all prior exposures (`collect_prior_exposures`, `screen_candidates`), freezes manifest & git revisions, stages 3-method masked comparison, and computes paper-level cluster bootstrap CIs (`evaluate_results`) |
| `evals/reading_checks.py` | Second-look abstract recovery | Recovers up to 3 unrepresented closing/qualifying sentences when fewer than 3 ranges are covered |
| `evals/statement_index.py` | Isolated desk mirror & replay | Read-only desk snapshot (`read_desk` with `only_kept` and per-source error collection) and deterministic double-replay |
| `evals/topic_paths.py` & `evals/wording.py` | Hierarchical headings & expansion checks | Normalizes up to 3 parent headings (`topic_parents`) and flags unfamiliar words before parenthesized abbreviations |

```bash
# Extract statements from a saved draft folder
python3 evals/statements.py "$DRAFT_FOLDER"

# Capture a JSON snapshot directly into private statement review (never submits PRs)
umask 077
python3 evals/intake.py "$SNAPSHOT" "$RUN" --sections --ranking clef --limit 3 --clef required
```

## License

MIT
