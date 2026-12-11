#!/usr/bin/env bash
set -euo pipefail

BROWSE_REPO="${BROWSE_REPO:-https://github.com/anthonyrussano/browse.git}"
BROWSE_UPSTREAM="${BROWSE_UPSTREAM:-https://github.com/anomalyco/browse.git}"
BROWSE_BRANCH="${BROWSE_BRANCH:-anthony/local-customizations}"
BROWSE_DIR="${BROWSE_DIR:-$HOME/Projects/browse}"
INSTALL_BIN="${INSTALL_BIN:-$HOME/.local/bin/browse}"

usage() {
  cat <<EOF
Usage: $(basename "$0") [--dir PATH] [--branch NAME] [--no-build]

Clone or update the browse fork ($BROWSE_REPO), build the Rust release binary,
and symlink it to $INSTALL_BIN.

Environment overrides:
  BROWSE_REPO      Git URL of fork (default: $BROWSE_REPO)
  BROWSE_UPSTREAM  Upstream git URL (default: $BROWSE_UPSTREAM)
  BROWSE_BRANCH    Branch to check out (default: $BROWSE_BRANCH)
  BROWSE_DIR       Local checkout directory (default: $BROWSE_DIR)
EOF
}

DO_BUILD=1
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dir) BROWSE_DIR="$2"; shift 2 ;;
    --branch) BROWSE_BRANCH="$2"; shift 2 ;;
    --no-build) DO_BUILD=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -d "$BROWSE_DIR/.git" ]]; then
  echo "Existing browse checkout at $BROWSE_DIR"
  git -C "$BROWSE_DIR" fetch origin
else
  echo "Cloning $BROWSE_REPO ($BROWSE_BRANCH) -> $BROWSE_DIR"
  git clone --branch "$BROWSE_BRANCH" "$BROWSE_REPO" "$BROWSE_DIR"
fi

if ! git -C "$BROWSE_DIR" remote get-url upstream >/dev/null 2>&1; then
  git -C "$BROWSE_DIR" remote add upstream "$BROWSE_UPSTREAM"
fi

if [[ "$DO_BUILD" -eq 1 ]]; then
  echo "Building Rust release binary..."
  if command -v cargo >/dev/null 2>&1; then
    cargo build --release --manifest-path "$BROWSE_DIR/rust/Cargo.toml"
  elif command -v mise >/dev/null 2>&1; then
    mise x rust@latest -- cargo build --release --manifest-path "$BROWSE_DIR/rust/Cargo.toml"
  else
    echo "Neither cargo nor mise found on PATH. Install Rust or mise first." >&2
    exit 1
  fi
fi

RELEASE_BIN="$BROWSE_DIR/rust/target/release/browse"
if [[ ! -x "$RELEASE_BIN" ]]; then
  echo "Release binary not found at $RELEASE_BIN" >&2
  exit 1
fi

mkdir -p "$(dirname "$INSTALL_BIN")"
ln -sfn "$RELEASE_BIN" "$INSTALL_BIN"
echo "Linked $INSTALL_BIN -> $RELEASE_BIN"
"$INSTALL_BIN" --version

cat <<EOF

Next steps:
  1. Add to your shell profile so upstream releases do not overwrite the symlink:
       export OPENCODE_BROWSER_AUTO_UPDATE=off
  2. Restart the relay with that variable exported:
       OPENCODE_BROWSER_AUTO_UPDATE=off browse restart
  3. Pair the Chrome/Brave extension if not already paired, then check:
       browse status
       scholar-scraper backends
EOF
