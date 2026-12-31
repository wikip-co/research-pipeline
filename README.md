# research-pipeline

[Published guide](https://wikip-co.github.io/research-pipeline/) · [Component guide](lat.md/lat.md) · [Research handbook](https://wikip-co.github.io/wikip-research-project/)

[Architecture, commands, modules and behavior diagrams](docs/diagrams/README.md)

Reproducible workspace bootstrap, configuration templates, and local agent runners (`research-test`, `research-autopilot`) for the standalone `wikip-co` scholarly research toolchain.

This repository does **not** duplicate any tool logic. It glues together the standalone `wikip-co` CLIs, agent skills, `browse` browser relay, and local `FreeHand` agent harness so a clean Linux workstation can reproduce the entire research workflow in minutes.

## Workspace Layout

Running `./scripts/bootstrap.sh` organizes all project repositories and data under a single workspace directory (default `~/Projects/wikip-research-project`):

```text
~/Projects/wikip-research-project/
├── research-pipeline/         # This repo (bootstrap scripts, env template, research-test)
├── local-inference-setup/     # Local llama.cpp systemd units, model-swap & health scripts
├── research-skills/           # Single lean `research-pipeline` SKILL.md + references/
├── scholar-alerts/            # Google Scholar alert SQLite catalog (data/alerts.db gitignored)
├── scholar-scraper/           # Pluggable scraper (http, browse, firecrawl, agent-browser, ...)
├── study-type-classifier/     # Zero-dep study design & subject-scope classifier
├── source-archiver/           # Immutable PDF/HTML/PNG archival + optional Proton Drive upload
├── markdown-wiki-tools/       # Search, entity matching, frontmatter/footnote lint, tag audit
├── wiki-research-publisher/   # Deterministic --plan validation, rendering & isolated draft PRs
├── cloudinary-uploader/       # Single & batch Cloudinary media uploader
├── content/                   # Target Markdown wiki repository (wikip-co/content)
├── wikip.co/                  # Downstream Hexo site repo (wikip-co/wikip.co)
├── archives/                  # Local immutable paper archives (gitignored / not a repo)
├── backups/                   # Local SQLite backups
└── logs/                      # Autopilot morning digests, per-article logs & cooldown state
```

## Prerequisites & One-Time Auth

- Linux (tested on Arch/Omarchy) with `git`, `uv`, `curl`, `jq`, and `flock` (`util-linux`)
- Python 3.12+ (managed automatically by `uv`)
- Rust toolchain (or `mise` with `rust@latest`) if building the `browse` fork from source
- A local OpenAI-compatible inference server on `http://127.0.0.1:8080/v1` — see [`wikip-co/local-inference-setup`](https://github.com/wikip-co/local-inference-setup)

One-time workstation credentials stored under `~/.config/` (**never commit these**):
- **GitHub CLI (`~/.config/gh/`)**: Run `gh auth login` so `wiki-research-publisher publish` can open draft PRs and `research-autopilot` can enforce the open-PR cap.
- **Google Workspace CLI (`~/.config/gws/`)**: Run `gws auth login` (with Gmail read access) so `scholar-alerts sync` can ingest incoming Google Scholar alert emails.
- **Browse agent registry (`~/.config/browse/settings.json`)**: Generated automatically by `browse install` when wiring your `browse` fork across local coding agents. Export `OPENCODE_BROWSER_AUTO_UPDATE=off` before `browse restart` to keep your custom fork binary from being overwritten by upstream releases.

## Quick Start

### 1. Clone and bootstrap the research workspace

```bash
mkdir -p ~/Projects/wikip-research-project
git clone https://github.com/wikip-co/research-pipeline.git \
  ~/Projects/wikip-research-project/research-pipeline
cd ~/Projects/wikip-research-project/research-pipeline

./scripts/bootstrap.sh
```

What `bootstrap.sh` does:
1. Clones all 7 standalone Python CLI repos, `research-skills`, `local-inference-setup`, `content`, and `wikip.co` into `~/Projects/wikip-research-project/` (skipping existing clones; pass `--pull` to fast-forward existing repos).
2. Installs all 7 CLIs in editable mode on `PATH` via `uv tool install --force -e` (with `[fast]` / `curl-cffi` on `scholar-scraper`).
3. Runs `research-skills/scripts/install-links.sh` to symlink `research-pipeline` across every detected agent profile (`~/.agents`, `~/.claude`, `~/.codex`, `~/.config/opencode`, `~/.copilot`, `~/.cursor`, `~/.gemini`, `~/.freehand`, `~/Tools/freehand/home`).
4. Symlinks `bin/research-test` and `bin/research-autopilot` to `~/.local/bin/`.
5. Copies `config/research-pipeline.env.example` to `~/.config/research-pipeline.env` (if not already present) with your resolved workspace path.

Review and adjust `~/.config/research-pipeline.env` (especially `RESEARCH_POLICY_FILE`, `RESEARCH_WIKI_DOMAIN`, and optional `UNPAYWALL_EMAIL` / `PROTON_DRIVE_ROOT`).

### 2. Set up the `browse` fork (real-browser scraping backend)

```bash
./scripts/setup-browse.sh
```

This clones [`anthonyrussano/browse`](https://github.com/anthonyrussano/browse) (`anthony/local-customizations` branch) into `~/Projects/browse`, builds the Rust release binary, and symlinks `~/.local/bin/browse`.

Important fork notes:
- Add `export OPENCODE_BROWSER_AUTO_UPDATE=off` (or `notify`) to your shell profile before running `browse restart`, because `browse` treats `~/.local/bin/browse` as a standalone binary install with automatic upstream updates.
- Load and pair the browse extension in your browser, then verify with `browse status` and `scholar-scraper backends`.

### 3. Optional interactive FreeHand setup

```bash
./scripts/setup-freehand.sh
```

This installs [`microsoft/FreeHand`](https://github.com/microsoft/FreeHand) (`freehand-ai`) into an isolated virtualenv at `~/Tools/freehand/venv`, configures `~/Tools/freehand/home/config.json` against `http://127.0.0.1:8080/v1`, installs `~/.local/bin/freehand-local`, and links `research-skills` into `~/Tools/freehand/home/skills/`.

> **Warning:** `freehand-local` has **no sandbox** and runs shell commands without approval prompts. Keep this interactive. The batch controller uses direct local model requests with no agent shell.

### 4. Set up local inference (`llama.cpp` + systemd)

Clone and follow [`wikip-co/local-inference-setup`](https://github.com/wikip-co/local-inference-setup) (already cloned by `bootstrap.sh` under `~/Projects/wikip-research-project/local-inference-setup`), then start the local model:

```bash
systemctl --user start research-llm
curl -sf http://127.0.0.1:8080/health
```

## Running Tests with `research-test`

```bash
# Dry-run on any ad-hoc article URL (default: stops after 'wiki-research-publisher draft --plan')
research-test "https://www.frontiersin.org/journals/cell-and-developmental-biology/articles/10.3389/fcell.2026.2037628/abstract"

# Dry-run on the next unprocessed 'selected' article from scholar-alerts
research-test --backlog

# Replay a previously captured source with local models, without GitHub access
research-test --replay /path/to/packet.json

# Commit to an isolated local branch without pushing or opening a PR
research-test --local-only "https://example.org/paper"

# Open a GitHub draft PR after validating cleanly
research-test --publish "https://example.org/paper"

# Inspect the workflow without displaying environment values
research-test --print-prompt "https://example.org/paper"
```

## How the controller works

See the [evidence-first workflow](evals/evidence-phase.md) for reviewed drafts, public PDF copies, optional title triage and evaluation commands.

The controller runs the CLIs directly. It hashes the reviewed diff and the publisher verifies that hash before making a commit. It sends article content to Qwen on loopback port 8080 with no shell tools. Install Poppler for PDF extraction. Run the matching editable versions of the tools. The old effort flag is accepted for launcher compatibility and has no effect. Output is JSON. The path in `artifacts` points to a private directory. A successful command can return an intentional skip. Inspect `result.action` and `result.disposition`.

1. Check withdrawal flags, Crossref publication relations and preprint identifiers. Review preprints separately. A registry link is a lead for a fresh capture. The runner never silently substitutes another paper.
2. Verify archive checksum, article identity and content. A usable abstract can support a labeled draft after full-text attempts fail. Review new pages and any identity conflicts separately. Coverage is a text heuristic. Verify figures and tables manually.
3. Match the current domain, classify study design and scope, and draft on an existing page. The validator checks numeric support, quotation presence and animal scope. A bullet validation failure permits one local correction and full revalidation.
4. Locate each quote by zero-based Unicode offsets in the whitespace-normalized packet body. Store the hash, context, and separate GRADE evidence in `evidence.json`. The Qwen review is a separate request to the same model. A failed or incomplete check holds the article. See `trace.json`, `audit.json` and `support.json`. Preserve the packet and archive together for replay. Set `RESEARCH_REPLAY_PLAN=/path/to/plan.json` with `--replay` to re-evaluate a cached plan without regenerating it.
5. Publish mode requires clean main, fetches and fast-forwards from origin, and checks for base changes before writing. Open PRs on that page block another draft. Retry after the first one resolves so footnotes are recomputed. Use only draft PRs and review every diff manually.

### Optional Clef-2

`RESEARCH_CLEF_MODE=auto` uses the local service when available. Use `off` to omit it, or `required` to stop on a failed initial decision. The batch launcher can start the installed services on demand with `RESEARCH_CLEF_START=1`. It checks for Inkling and MedGemma conflicts. Use `--no-start-llm` to prevent startup. Nothing enables services at boot. Calls run sequentially. Required mode holds on an unavailable support check. Auto mode records the outage and continues to the separate audit.

The diagnostic evaluation scores titles separately. In the controller, abstract or archive scores and claim support below 0.5 send the item for review. Probabilities are uncalibrated. The small recorded evaluations in [evals](evals/) exercise this workstation's archived batch and synthetic counterexamples. No decision alone authorizes publication.

### Queue and recovery

The batch writes holds to `logs/decisions.tsv` in publish mode. Columns are Unix time, article key, paper key, disposition, and retry time. Retractions have no expiry. Other editorial holds last 14 days and open-page or base-change deferrals last one day. `--retry-failed` bypasses temporary holds only. Known tool failures use `failed-keys.tsv`. An ambiguous publish stops the batch. Check GitHub and the article receipt before marking any alert or retrying. Dry runs can sync Gmail and create local archives. Use `--no-sync` or offline replay to avoid Gmail writes to the local DB.

## Production & Autopilot Batching (`research-autopilot`)

For human-in-the-loop publishing against the `scholar-alerts` backlog, `research-autopilot` runs a bounded, sequential batch (e.g. overnight) on your local LLM (`$0` API cost) with automatic backpressure so PRs never outpace manual review:

- **Sync fresh alerts first:** Runs `scholar-alerts sync` (gracefully falling back to the existing backlog if `gws` fails, or pass `--no-sync`).
- **Open-PR backpressure (`MAX_OPEN_PRS=20`):** Checks open PRs on `wikip-co/content` via `gh` before starting and before every article, stopping early if your review queue is already full.
- **Per-run cap (`MAX_PER_RUN=20`):** Stops once 20 draft PRs are opened (or 2× attempts are exhausted).
- **Fast-path deduplication & host filtering:** Checks `markdown-wiki-tools check-ref` before waking the LLM (marking confirmed duplicates processed automatically) and skips challenge-gated hosts (`sciencedirect.com` by default; override via `--skip-hosts` or `--no-skip-hosts`).
- **Publication checks** require the matching publisher with RESEARCH_PUBLISH_RECEIPT support. The runner verifies the article URL and any supplied DOI, GitHub repository, draft status, commit and changed file. An unknown outcome stops the batch for reconciliation. Check the open PRs before retrying. Existing cooldown entries still apply. See the queue and recovery section.
- **Private evidence** lives under the per-batch logs directory. Each article has a receipt path and a directory for verified source text, decisions, plans and traces. Treat these as private and apply a retention policy.
- **Single-instance lock & LLM auto-start:** Uses `flock` to prevent overlapping runs and starts `research-llm.service` automatically if `127.0.0.1:8080/health` is down.
- **Morning digest:** Writes a Markdown summary of opened draft PRs, skipped duplicates, and failures to `~/Projects/wikip-research-project/logs/autopilot-YYYY-MM-DD.md` (with full per-article logs in `logs/runs/YYYY-MM-DD/`).

```bash
# Preview the next filtered queue without waking the LLM
research-autopilot --plan-only --no-sync --max-per-run 5

# Run a 2-article dry-run batch (drafts only, no PRs, no mark-processed)
research-autopilot --dry-run --no-sync --max-per-run 2

# Run the real autopilot batch manually (up to 20 draft PRs, capped at 20 open PRs)
research-autopilot

# Optionally install and enable the daily 01:00 systemd --user timer
./scripts/install-autopilot-timer.sh

# Or install the systemd unit/timer without enabling it yet
./scripts/install-autopilot-timer.sh --no-enable
```

## License

MIT

### Extract statements from a saved review

Use `python3 evals/statements.py "$DRAFT_FOLDER"` with the local Qwen service ready. The dashboard runs this command under its queue lock. Keep stdout private. It contains excerpts of the archived paper. The folder needs the original verified article text, packet, verification receipt and review artifacts.

The extractor reads structured and unstructured abstracts, conclusions, introductions, discussions, limitations and selected results. Each section has a separate character budget. Plain text is the fallback for an unrecognized layout. Separate section passes allow multiple subjects in one paper. A ranking pass can suggest highlights. It cannot approve a statement or drop the remaining suggestions. The output contains the draft digest, source hash and normalized character offsets. Citation markers are evidence from the paper, never fabricated bibliography entries.

Statement suggestions are separate from the original, bounded publisher plan. The editor must check interpretation, context and destination. A matching span establishes where the quote came from. It does not establish that the model's interpretation is correct. Source text can be incomplete or out of order, especially in multi-column PDFs.

### Capture directly into private statement review

From a configured local research environment with Qwen running, supply a JSON array of one to 200 distinct records with `title`, `doi` and a public HTTPS `url`. Use a fresh private output directory.

```bash
umask 077
python3 evals/intake.py "$SNAPSHOT" "$RUN" --sections --clef off
```

One worker may retrieve the next paper during extraction. The serial worker verifies the archived packet, preserves evidence spans, and records per-case metrics under `caseNNN/sections/`. Optional `--triage` uses an already running Clef for title ordering. Section mode skips article drafting and claim approval. Review selected `suggestions.json` files through the sibling dashboard's `samples.py`. Capture holds and empty cases remain visible in `results.jsonl`. This mode never submits a PR or marks an alert processed.

When a verified abstract produced no suggestions, the desk can offer a single source sentence for private review. The sentence must occur near the end, start with a known item also named in the title and use an explicit outcome or uncertainty phrase. A paired short name can be expanded when both full names and both corresponding prefixes are explicitly defined in the abstract. The exact source sentence and offsets remain available. Check study scope and edit for independent readability before reuse. The recovery path does not create a publication plan.
