# research-pipeline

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

### 3. Set up `freehand-local` (minimalist local agent harness)

```bash
./scripts/setup-freehand.sh
```

This installs [`microsoft/FreeHand`](https://github.com/microsoft/FreeHand) (`freehand-ai`) into an isolated virtualenv at `~/Tools/freehand/venv`, configures `~/Tools/freehand/home/config.json` against `http://127.0.0.1:8080/v1`, installs `~/.local/bin/freehand-local`, and links `research-skills` into `~/Tools/freehand/home/skills/`.

> **Warning:** `freehand-local` has **no sandbox** and runs shell commands without approval prompts. Always test changes in default dry-run mode before passing `--local-only` or `--publish`.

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

# Compare reasoning effort levels (Qwen4 supports low, high, xhigh)
research-test --effort low "https://example.org/paper"

# Commit to an isolated local branch without pushing or opening a PR
research-test --local-only "https://example.org/paper"

# Open a GitHub draft PR after validating cleanly
research-test --publish "https://example.org/paper"

# Inspect resolved environment + generated prompt without invoking freehand-local
research-test --print-prompt "https://example.org/paper"

# Inspect every model turn and KV-cache reuse after a run
freehand-local trace
```

## Production & Autopilot Batching (`research-autopilot`)

For human-in-the-loop publishing against the `scholar-alerts` backlog, `research-autopilot` runs a bounded, sequential batch (e.g. overnight) on your local LLM (`$0` API cost) with automatic backpressure so PRs never outpace manual review:

- **Sync fresh alerts first:** Runs `scholar-alerts sync` (gracefully falling back to the existing backlog if `gws` fails, or pass `--no-sync`).
- **Open-PR backpressure (`MAX_OPEN_PRS=20`):** Checks open PRs on `wikip-co/content` via `gh` before starting and before every article, stopping early if your review queue is already full.
- **Per-run cap (`MAX_PER_RUN=20`):** Stops once 20 draft PRs are opened (or 2× attempts are exhausted).
- **Fast-path deduplication & host filtering:** Checks `markdown-wiki-tools check-ref` before waking the LLM (marking confirmed duplicates processed automatically) and skips challenge-gated hosts (`sciencedirect.com` by default; override via `--skip-hosts` or `--no-skip-hosts`).
- **Failure cooldown (`14d`):** Records failed/no-PR `article_key`s in `$WORKSPACE_ROOT/logs/failed-keys.tsv` so a broken URL doesn't clog the top of the queue on every run (`--retry-failed` bypasses cooldown).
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
