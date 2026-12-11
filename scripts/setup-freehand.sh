#!/usr/bin/env bash
set -euo pipefail

FREEHAND_ROOT="${FREEHAND_ROOT:-$HOME/Tools/freehand}"
FREEHAND_VENV="$FREEHAND_ROOT/venv"
FREEHAND_HOME_DIR="$FREEHAND_ROOT/home"
FREEHAND_VERSION="${FREEHAND_VERSION:-freehand-ai}"
API_BASE="${LOCAL_LLM_BASE_URL:-http://127.0.0.1:8080/v1}"
MODEL="${LOCAL_LLM_MODEL:-qwen4-35b-a3b}"
REASONING_EFFORT="${FREEHAND_DEFAULT_EFFORT:-low}"
TRUSTED_DIR="${FREEHAND_TRUSTED_DIR:-$HOME/Work}"
LAUNCHER_PATH="${FREEHAND_LAUNCHER:-$HOME/.local/bin/freehand-local}"
SKILLS_INSTALLER="${SKILLS_INSTALLER:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/research-skills/scripts/install-links.sh}"

usage() {
  cat <<EOF
Usage: $(basename "$0") [--model ALIAS] [--api-base URL] [--force-config]

Install microsoft/FreeHand (freehand-ai) into an isolated virtualenv at
$FREEHAND_VENV with isolated state in $FREEHAND_HOME_DIR, create the
$LAUNCHER_PATH wrapper, and link research-skills.

Options:
  --model ALIAS     Default model alias in config.json (default: $MODEL)
  --api-base URL    OpenAI-compatible endpoint (default: $API_BASE)
  --force-config    Overwrite existing $FREEHAND_HOME_DIR/config.json
  -h, --help        Show this help message
EOF
}

FORCE_CONFIG=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --model) MODEL="$2"; shift 2 ;;
    --api-base) API_BASE="$2"; shift 2 ;;
    --force-config) FORCE_CONFIG=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

command -v uv >/dev/null || { echo "uv is required" >&2; exit 1; }

mkdir -p "$FREEHAND_HOME_DIR/skills" "$(dirname "$LAUNCHER_PATH")"

if [[ ! -x "$FREEHAND_VENV/bin/freehand" ]]; then
  echo "Creating virtualenv at $FREEHAND_VENV and installing $FREEHAND_VERSION..."
  uv venv --python 3.12 "$FREEHAND_VENV"
  uv pip install --python "$FREEHAND_VENV/bin/python" "$FREEHAND_VERSION"
else
  echo "Freehand already installed at $FREEHAND_VENV/bin/freehand"
fi

CONFIG_FILE="$FREEHAND_HOME_DIR/config.json"
if [[ ! -f "$CONFIG_FILE" || "$FORCE_CONFIG" -eq 1 ]]; then
  cat > "$CONFIG_FILE" <<EOF
{
 "provider": "openai-chat",
 "api_base": "$API_BASE",
 "api_key_env": "FREEHAND_LOCAL_KEY",
 "model": "$MODEL",
 "reasoning_effort": "$REASONING_EFFORT",
 "telemetry": false,
 "projects": {
  "$TRUSTED_DIR": "trusted"
 }
}
EOF
  echo "Wrote    $CONFIG_FILE"
else
  echo "Kept     $CONFIG_FILE (pass --force-config to overwrite)"
fi

HEALTH_URL="${API_BASE%/v1}/health"
cat > "$LAUNCHER_PATH" <<EOF
#!/usr/bin/env bash
# Freehand (microsoft/FreeHand) against local inference ($MODEL at $API_BASE).
# Isolated state in $FREEHAND_HOME_DIR - does not touch ~/.freehand.
# Usage: freehand-local                      interactive session in the current directory
#        freehand-local -p "task"            headless (activity on stderr, summary on stdout; add --json for events)
#        freehand-local trace [id]           inspect model requests and KV-cache reuse
# WARNING: Freehand has NO sandbox - the model runs commands as you with no approval prompts.
curl -sf "$HEALTH_URL" >/dev/null || { echo "research-llm is down: systemctl --user start research-llm" >&2; exit 1; }
export FREEHAND_HOME="$FREEHAND_HOME_DIR" FREEHAND_LOCAL_KEY=none
exec "$FREEHAND_VENV/bin/freehand" "\$@"
EOF
chmod +x "$LAUNCHER_PATH"
echo "Installed $LAUNCHER_PATH"

if [[ -x "$SKILLS_INSTALLER" ]]; then
  FREEHAND_HOME="$FREEHAND_HOME_DIR" "$SKILLS_INSTALLER"
fi

echo ""
echo "Verify skills discovery:"
echo "  FREEHAND_HOME=\"$FREEHAND_HOME_DIR\" $FREEHAND_VENV/bin/freehand skills"
