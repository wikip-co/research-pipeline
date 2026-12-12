#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORKSPACE_ROOT="${WORKSPACE_ROOT:-$(dirname "$REPO_ROOT")}"
ORG="${WIKIP_ORG:-wikip-co}"
CLONE_PROTOCOL="${CLONE_PROTOCOL:-https}"
DO_PULL=0
FORCE_ENV=0
SKIP_CONTENT=0

CLI_REPOS=(
  "cloudinary-uploader"
  "source-archiver"
  "study-type-classifier"
  "scholar-scraper"
  "scholar-alerts"
  "markdown-wiki-tools"
  "wiki-research-publisher"
)

SUPPORT_REPOS=(
  "research-skills"
  "local-inference-setup"
)

CONTENT_REPOS=(
  "content"
  "wikip.co"
)

usage() {
  cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Clone the wikip-co research workspace repositories, install all 7 CLIs in editable
mode with uv, link agent skills, install ~/.local/bin/research-test, and scaffold
~/.config/research-pipeline.env.

Options:
  --workspace DIR   Workspace root directory (default: $WORKSPACE_ROOT)
  --ssh             Clone via git@github.com: instead of https://github.com/
  --pull            Fast-forward existing repositories with 'git pull --ff-only'
  --skip-content    Skip cloning content and wikip.co repositories
  --force-env       Overwrite existing ~/.config/research-pipeline.env
  -h, --help        Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --workspace) WORKSPACE_ROOT="$2"; shift 2 ;;
    --ssh) CLONE_PROTOCOL="ssh"; shift ;;
    --pull) DO_PULL=1; shift ;;
    --skip-content) SKIP_CONTENT=1; shift ;;
    --force-env) FORCE_ENV=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

command -v git >/dev/null || { echo "git is required" >&2; exit 1; }
command -v uv >/dev/null || { echo "uv is required (https://docs.astral.sh/uv/)" >&2; exit 1; }

mkdir -p "$WORKSPACE_ROOT/archives" "$WORKSPACE_ROOT/backups" "$WORKSPACE_ROOT/logs" "$HOME/.local/bin" "$HOME/.config"

clone_or_update() {
  local name="$1"
  local dest="$WORKSPACE_ROOT/$name"
  local url
  if [[ "$CLONE_PROTOCOL" == "ssh" ]]; then
    url="git@github.com:${ORG}/${name}.git"
  else
    url="https://github.com/${ORG}/${name}.git"
  fi

  if [[ -d "$dest/.git" ]]; then
    if [[ "$DO_PULL" -eq 1 ]]; then
      echo "Updating $name..."
      git -C "$dest" pull --ff-only
    else
      echo "Exists   $dest"
    fi
  else
    echo "Cloning  $url -> $dest"
    git clone "$url" "$dest"
  fi
}

echo "=== 1. Repositories under $WORKSPACE_ROOT ==="
for name in "${CLI_REPOS[@]}" "${SUPPORT_REPOS[@]}"; do
  clone_or_update "$name"
done
if [[ "$SKIP_CONTENT" -eq 0 ]]; then
  for name in "${CONTENT_REPOS[@]}"; do
    clone_or_update "$name"
  done
fi

echo "=== 2. Installing all 7 standalone CLIs via uv tool install -e ==="
for name in "${CLI_REPOS[@]}"; do
  if [[ "$name" == "scholar-scraper" ]]; then
    uv tool install --force -e "$WORKSPACE_ROOT/${name}[fast]"
  else
    uv tool install --force -e "$WORKSPACE_ROOT/$name"
  fi
done

echo "=== 3. Wiring scholar-alerts/.env ==="
ALERTS_ENV="$WORKSPACE_ROOT/scholar-alerts/.env"
if [[ ! -f "$ALERTS_ENV" || "$FORCE_ENV" -eq 1 ]]; then
  mkdir -p "$WORKSPACE_ROOT/scholar-alerts/data"
  cat > "$ALERTS_ENV" <<EOF
SCHOLAR_ALERTS_DB=$WORKSPACE_ROOT/scholar-alerts/data/alerts.db
SCHOLAR_ALERTS_RULES=$WORKSPACE_ROOT/scholar-alerts/examples/biomedical_rules.json
EOF
  echo "Wrote    $ALERTS_ENV"
else
  echo "Kept     $ALERTS_ENV"
fi

echo "=== 4. Linking research-skills across agent profiles ==="
"$WORKSPACE_ROOT/research-skills/scripts/install-links.sh"

echo "=== 5. Installing ~/.local/bin/research-test and research-autopilot ==="
chmod +x "$REPO_ROOT/bin/research-test" "$REPO_ROOT/bin/research-autopilot" "$REPO_ROOT/scripts/install-autopilot-timer.sh"
ln -sfn "$REPO_ROOT/bin/research-test" "$HOME/.local/bin/research-test"
ln -sfn "$REPO_ROOT/bin/research-autopilot" "$HOME/.local/bin/research-autopilot"
echo "Linked   $HOME/.local/bin/research-test -> $REPO_ROOT/bin/research-test"
echo "Linked   $HOME/.local/bin/research-autopilot -> $REPO_ROOT/bin/research-autopilot"

echo "=== 6. Scaffolding ~/.config/research-pipeline.env ==="
USER_ENV="$HOME/.config/research-pipeline.env"
if [[ ! -f "$USER_ENV" || "$FORCE_ENV" -eq 1 ]]; then
  sed "s|^WORKSPACE_ROOT=.*|WORKSPACE_ROOT=\"$WORKSPACE_ROOT\"|" \
    "$REPO_ROOT/config/research-pipeline.env.example" > "$USER_ENV"
  echo "Wrote    $USER_ENV"
else
  echo "Kept     $USER_ENV (pass --force-env to overwrite)"
fi

echo ""
echo "Bootstrap complete. Next optional steps:"
echo "  1. Set up browse fork:       $REPO_ROOT/scripts/setup-browse.sh"
echo "  2. Set up freehand-local:    $REPO_ROOT/scripts/setup-freehand.sh"
echo "  3. Set up local LLM:         see $WORKSPACE_ROOT/local-inference-setup/README.md"
echo "  4. Enable autopilot timer:   $REPO_ROOT/scripts/install-autopilot-timer.sh"
