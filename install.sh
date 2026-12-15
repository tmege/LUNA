#!/bin/bash
# Installs Luna on a Mac, or updates it. Safe to run again: what is already there is kept.
#
#   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/tmege/luna/main/install.sh)"
set -euo pipefail

REPO="https://github.com/tmege/luna.git"
BASE="$HOME/luna"
FROM_WEB=1
if [ -f "${BASH_SOURCE[0]:-}" ]; then  # run from a copy of the project
  BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  FROM_WEB=0
fi
BIN="$HOME/.local/bin"
API="http://127.0.0.1:11434"
VOICE=1
DOCS=1
SERVER=""

step() { printf '\n\033[1;35m⏺ %s\033[0m\n' "$1"; }
info() { printf '  ⎿  %s\n' "$1"; }
fail() { printf '\n\033[31m✗ %s\033[0m\n' "$1" >&2; exit 1; }
answers() { curl -fs --max-time 2 "$API/api/version" >/dev/null 2>&1; }
cleanup() {  # only the server started by this script
  if [ -n "$SERVER" ]; then kill "$SERVER" 2>/dev/null || true; fi
}
trap cleanup EXIT
trap 'printf "\n\033[31m✗ Stopped at line %s. Fix the error above, then run the same command again: it will resume.\033[0m\n" "$LINENO" >&2' ERR

for arg in "$@"; do
  case "$arg" in
    --no-voice) VOICE=0 ;;
    --no-docs) DOCS=0 ;;
    -h|--help) echo "Usage: ./install.sh [--no-voice] [--no-docs]"; exit 0 ;;
    *) fail "Unknown option: $arg (usage: ./install.sh [--no-voice] [--no-docs])" ;;
  esac
done

step "Checking this Mac"
[ "$(uname -s)" = Darwin ] || fail "Luna only works on macOS."
[ "$(uname -m)" = arm64 ] || fail "Luna needs an Apple Silicon Mac (M1 or later)."
[ "$(id -u)" -ne 0 ] || fail "Run this without sudo."
case "$BASE/" in
  "$(cd "$HOME" && pwd -P)"/*|"$HOME"/*) ;;
  *) fail "Put the Luna folder in your home folder: the protections of Luna are designed for that." ;;
esac
TARGET="$BASE/bin/luna"
LINK="$BIN/luna"
if [ -e "$LINK" ] || [ -L "$LINK" ]; then
  [ "$(readlink "$LINK" || true)" = "$TARGET" ] ||
    fail "$LINK already exists and belongs to something else. Move it away, then run the same command again."
fi
RAM=$(( $(sysctl -n hw.memsize) / 1073741824 ))
info "$RAM GB of memory"
[ "$RAM" -ge 16 ] || fail "Luna needs at least 16 GB of memory."

step "Homebrew, Ollama and uv"
[ -x /opt/homebrew/bin/brew ] && eval "$(/opt/homebrew/bin/brew shellenv)"
if ! command -v brew >/dev/null; then
  info "Homebrew is missing: running its official installer (it asks for your Mac password)"
  SCRIPT="$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
  /bin/bash -c "$SCRIPT"
  eval "$(/opt/homebrew/bin/brew shellenv)"
fi
for tool in ollama uv; do
  if command -v "$tool" >/dev/null; then info "$tool: already installed"; else brew install "$tool"; fi
done

if [ "$FROM_WEB" = 1 ]; then
  step "Downloading Luna into $BASE"
  if [ -d "$BASE/.git" ]; then
    git -C "$BASE" pull --ff-only || info "WARNING: no update, this copy was modified. Keeping it as it is."
  elif [ -e "$BASE" ]; then
    fail "$BASE already exists and is not Luna. Rename it, then run the same command again."
  else
    git clone --depth 1 "$REPO" "$BASE"
  fi
fi

step "Python packages"
cd "$BASE"
[ -x .venv/bin/python ] || uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -r requirements.txt
if [ "$RAM" -lt 32 ] && [ ! -e config.local.json ]; then  # settings for this Mac, kept by updates
  echo '{"model": "qwen3.5:9b", "context": 16384}' > config.local.json
  info "Less than 32 GB of memory: using a lighter model. It makes more mistakes: do not rely on it for accounting"
fi
if [ "$VOICE" = 1 ]; then
  uv pip install --python .venv/bin/python -r requirements-voice.txt
  step "Voice models"
  .venv/bin/python main.py --setup-voice
fi

if [ "$DOCS" = 1 ]; then  # useful, but not needed to run: a failure must not stop the installation
  step "Programming documentation"
  .venv/bin/python main.py --setup-docs || info "Incomplete. To try again later: luna --setup-docs"
fi

step "Language model"
MODEL="$(.venv/bin/python -c 'import agent; agent.load_config(); print(agent.CONFIG["model"])')"
if ! answers; then
  LOG="$(mktemp -t luna-ollama)"
  OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 ollama serve >"$LOG" 2>&1 &
  SERVER=$!
  for _ in $(seq 60); do answers && break; sleep 0.5; done
  answers || fail "Ollama does not start. Its log: $LOG"
fi
export OLLAMA_HOST=127.0.0.1:11434
if ollama show "$MODEL" >/dev/null 2>&1; then
  info "$MODEL: already downloaded"
else
  FREE=$(( $(df -k "$HOME" | awk 'NR==2 {print $4}') / 1048576 ))
  case "$MODEL" in qwen3.8:27b) SIZE=18 ;; qwen3.5:9b) SIZE=8 ;; *) SIZE=0 ;; esac
  if [ "$FREE" -lt $((SIZE + 5)) ]; then
    fail "Not enough space on the disk: $FREE GB free, $((SIZE + 5)) GB needed."
  fi
  info "Downloading $MODEL, the longest step. If it is interrupted, run the same command again to resume."
  ollama pull "$MODEL"
fi

step "Checking the installation"
.venv/bin/python -m unittest

step "The Luna command"
mkdir -p "$BIN"
[ -L "$LINK" ] || ln -s "$TARGET" "$LINK"
info "$LINK"
RELOAD=""
case ":$PATH:" in
  *":$BIN:"*) ;;
  *)
    LINE='export PATH="$HOME/.local/bin:$PATH"'
    if [ "$(basename "${SHELL:-zsh}")" = zsh ]; then
      RC="$HOME/.zshrc"
      if ! grep -qsF "$LINE" "$RC"; then
        printf '\n# Added by Luna\n%s\n' "$LINE" >> "$RC"
        info "Added ~/.local/bin to the PATH in ~/.zshrc"
      fi
      RELOAD="Open a new terminal window, then: "
    else
      info "Add this line to your shell settings: $LINE"
    fi ;;
esac

step "Luna is installed"
info "${RELOAD}type  cd  and a space, drag a folder into the window, press Enter, then type  luna"
[ "$VOICE" = 0 ] || info 'To talk to it: luna --voice, then say "Luna"'
