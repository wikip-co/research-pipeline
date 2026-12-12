#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_DIR="$HOME/.config/systemd/user"
ENABLE_TIMER=1

usage() {
  cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Install research-autopilot.service and research-autopilot.timer into
~/.config/systemd/user/ and reload systemd.

Options:
  --no-enable    Install units without enabling/starting the timer
  -h, --help     Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --no-enable) ENABLE_TIMER=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

mkdir -p "$UNIT_DIR"
install -m 0644 "$REPO_ROOT/systemd/research-autopilot.service" "$UNIT_DIR/research-autopilot.service"
install -m 0644 "$REPO_ROOT/systemd/research-autopilot.timer" "$UNIT_DIR/research-autopilot.timer"

systemctl --user daemon-reload

if [[ "$ENABLE_TIMER" -eq 1 ]]; then
  systemctl --user enable --now research-autopilot.timer
  echo "Enabled research-autopilot.timer:"
  systemctl --user list-timers research-autopilot.timer --no-pager
else
  echo "Installed units to $UNIT_DIR (timer not enabled)."
  echo "Enable later with: systemctl --user enable --now research-autopilot.timer"
fi
