#!/bin/bash
# Installs Luna on macOS or Linux, or updates it. Safe to run again: what is already there is kept.
# On Windows, use install.ps1: it prepares WSL, then runs this script inside it.
#
#   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/tmege/luna/main/install.sh)"
#
#   --check      only lists what is there and what is missing; changes nothing
#   --no-voice   without the voice        --no-docs   without the programming manuals
#   --no-browser   without the separate browser
set -euo pipefail

REPO="https://github.com/tmege/luna.git"
BASE="$HOME/luna"
FROM_WEB=1
if [ -f "${BASH_SOURCE[0]:-}" ]; then  # run from a copy of the project
  BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  FROM_WEB=0
fi
BIN="$HOME/.local/bin"
LINK="$BIN/luna"
API="http://127.0.0.1:11434"
USAGE="Usage: ./install.sh [--check] [--no-voice] [--no-docs] [--no-browser]"
VOICE=1 DOCS=1 BROWSER=1 CHECK=0 SERVER="" WSL=0 GPU=0
MISSING=() PROBLEMS=0

step() { printf '\n\033[1;35m⏺ %s\033[0m\n' "$1"; }
info() { printf '  ⎿  %s\n' "$1"; }
good() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
bad()  { printf '  \033[31m✗\033[0m %s\n' "$1"; PROBLEMS=$((PROBLEMS + 1)); }
fail() { printf '\n\033[31m✗ %s\033[0m\n' "$1" >&2; exit 1; }
has()  { command -v "$1" >/dev/null 2>&1; }
answers() { curl -fs --max-time 2 "$API/api/version" >/dev/null 2>&1; }
cleanup() {  # only the server started by this script
  if [ -n "$SERVER" ]; then kill "$SERVER" 2>/dev/null || true; fi
}

# A missing program is noted, and installed later, all at once.
need() {  # name shown, package, test command…
  local label="$1" package="$2"; shift 2
  if "$@" >/dev/null 2>&1; then good "$label"; else printf '  \033[33m•\033[0m %s: missing\n' "$label"; MISSING+=("$package"); fi
}

check_mac() {
  [ "$(uname -m)" = arm64 ] && good "Apple chip" || bad "Luna needs a Mac with an Apple chip (M1 or later)."
  local version; version="$(sw_vers -productVersion)"
  [ "${version%%.*}" -ge 14 ] && good "macOS $version" || bad "macOS $version is too old for Ollama: update to macOS 14 or later."
  RAM=$(( $(sysctl -n hw.memsize) / 1073741824 ))
  [ -x /opt/homebrew/bin/brew ] && eval "$(/opt/homebrew/bin/brew shellenv)"
  need "Homebrew" brew has brew
  need "git" git git --version
  need "uv (Python)" uv has uv
  need "Ollama" ollama has ollama
}

# No `command | grep -q` in this script: with pipefail, it can fail although the text was found.
library_present() { grep -q "$1" <<< "$(ldconfig -p 2>/dev/null || /sbin/ldconfig -p)"; }
fonts_present() {
  local f
  for f in /usr/share/fonts/{,*/,*/*/}{LiberationSans-Regular,DejaVuSans}.ttf; do [ -e "$f" ] && return; done
  return 1
}
isolation_works() { bwrap --ro-bind / / --unshare-user-try --unshare-pid --unshare-net --proc /proc --dev /dev true 2>/dev/null; }

check_linux() {
  case "$(uname -m)" in
    x86_64|aarch64) good "$(uname -m) processor" ;;
    *) bad "Unsupported processor: $(uname -m) (x86_64 or aarch64 needed)." ;;
  esac
  if grep -qi microsoft /proc/version 2>/dev/null; then
    WSL=1
    [ -e /run/WSL ] || [ -e /proc/sys/fs/binfmt_misc/WSLInterop ] && good "Windows, through WSL"
  fi
  if grep -qi musl <<< "$(ldd --version 2>&1 || true)"; then
    bad "This distribution uses musl (Alpine…): the Python packages need glibc. Use Ubuntu, Debian, Fedora, Arch or openSUSE."
  fi
  PACKAGES=""
  for p in apt-get dnf pacman zypper; do has "$p" && { PACKAGES="$p"; break; }; done
  [ -n "$PACKAGES" ] && good "Package manager: $PACKAGES" || info "No known package manager: anything missing will have to be installed by hand"
  RAM=$(( ($(awk '/MemTotal/ {print $2}' /proc/meminfo) + 1048575) / 1048576 ))
  if has nvidia-smi; then
    GPU="$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1 || true)"
    case "$GPU" in ''|*[!0-9]*) GPU=0 ;; esac
    GPU=$(( (GPU + 512) / 1024 ))
  else
    for f in /sys/class/drm/card*/device/mem_info_vram_total; do
      if [ -r "$f" ]; then v=$(( $(cat "$f") / 1073741824 )); if [ "$v" -gt "$GPU" ]; then GPU=$v; fi; fi
    done
  fi
  local audio=portaudio fonts=liberation-sans-fonts ca=ca-certificates python=python3
  case "$PACKAGES" in
    apt-get) audio=libportaudio2; fonts="fonts-liberation" ;;
    pacman) fonts=ttf-liberation; python=python ;;
    zypper) audio=libportaudio2; fonts=liberation-fonts ;;
  esac
  need "curl" curl has curl
  need "git" git has git
  need "Security certificates" "$ca" test -e /etc/ssl/certs
  need "Python (to run your scripts and tests)" "$python" has python3
  need "zstd (to unpack Ollama)" zstd has zstd
  need "tar" tar has tar
  [ "$WSL" = 1 ] || need "lspci (lets Ollama find the graphics card)" pciutils has lspci
  need "bubblewrap (isolates the commands)" bubblewrap has bwrap
  need "Fonts for PDF files" "$fonts" fonts_present
  [ "$VOICE" = 0 ] || need "PortAudio (voice)" "$audio" library_present libportaudio
  need "uv (Python)" uv has uv
  need "Ollama" ollama has ollama
}

as_root() {
  if has sudo; then sudo "$@"; else fail "This needs administrator rights and sudo is missing. Ask an administrator to run: $*"; fi
}

official() {  # runs the installer of a project, once fully downloaded
  local file; file="$(mktemp)"
  curl -fsSL --retry 3 "$1" -o "$file"
  sh "$file"
  rm "$file"
}

start_ollama() {
  if answers; then return; fi
  local log; log="$(mktemp "${TMPDIR:-/tmp}/luna-ollama.XXXXXX")"
  OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 ollama serve >"$log" 2>&1 &
  SERVER=$!
  for _ in $(seq 60); do answers && return; sleep 0.5; done
  fail "Ollama does not start. Its log: $log"
}

# One word from the model: an interrupted installation can leave an Ollama that starts but cannot answer.
ANSWER=""
model_answers() {
  ANSWER="$(curl -sS --max-time 600 "$API/api/generate" -d "{\"model\": \"$1\", \"prompt\": \"Hi\", \"stream\": false, \"think\": false, \"options\": {\"num_predict\": 1, \"num_ctx\": 2048}}" 2>&1 || true)"
  case "$ANSWER" in *'"done":true'*) return 0 ;; *) return 1 ;; esac
}

install_missing() {
  local system=() m
  for m in ${MISSING[@]+"${MISSING[@]}"}; do
    case "$m" in brew|uv|ollama) ;; *) system+=("$m") ;; esac
  done
  if [ "$OS" = Darwin ]; then
    if ! has brew; then
      info "Homebrew is missing: running its official installer (it asks for your Mac password)"
      local script; script="$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
      /bin/bash -c "$script"
      eval "$(/opt/homebrew/bin/brew shellenv)"
    fi
    for m in uv ollama; do has "$m" || brew install "$m"; done
    git --version >/dev/null 2>&1 || brew install git
  else
    if [ "${#system[@]}" -gt 0 ]; then
      info "Installing: ${system[*]} (your password may be asked)"
      case "$PACKAGES" in
        apt-get) as_root apt-get update -qq; as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${system[@]}" ;;
        dnf) as_root dnf install -y -q "${system[@]}" ;;
        pacman) as_root pacman -S --needed --noconfirm "${system[@]}" || fail "Update Arch first (sudo pacman -Syu), then run this again." ;;
        zypper) as_root zypper --non-interactive install "${system[@]}" ;;
        *) fail "Install these with the tools of your system, then run this again: ${system[*]}" ;;
      esac
    fi
    if ! has uv; then UV_NO_MODIFY_PATH=1 official https://astral.sh/uv/install.sh; fi
    if ! has ollama; then
      info "Ollama: running its official installer (it needs administrator rights)"
      official https://ollama.com/install.sh
    fi
  fi
  hash -r
  for m in git uv ollama; do has "$m" || fail "$m is still missing after its installation. Read the messages above, then run the same command again."; done
}

# Ubuntu 23.10 and later forbid isolation to programs without a profile: this one is for bubblewrap only.
repair_isolation() {
  isolation_works && { good "Isolation of the commands works"; return; }
  if [ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null || true)" = 1 ] && has apparmor_parser; then
    info "Ubuntu blocks bubblewrap: adding an AppArmor profile that allows it, /etc/apparmor.d/luna-bwrap"
    printf '%s\n' 'abi <abi/4.0>,' 'include <tunables/global>' 'profile luna-bwrap /usr/bin/bwrap flags=(unconfined) {' '  userns,' '}' |
      as_root tee /etc/apparmor.d/luna-bwrap >/dev/null
    as_root apparmor_parser -r /etc/apparmor.d/luna-bwrap || true
  fi
  if isolation_works; then good "Isolation of the commands works"
  else info "WARNING: this system does not allow isolation. Luna will work, but will refuse to run commands."; fi
}

main() {
  trap cleanup EXIT
  trap 'printf "\n\033[31m✗ Stopped at line %s. Fix the error above, then run the same command again: it will resume.\033[0m\n" "$LINENO" >&2' ERR
  set -E
  local arg
  for arg in "$@"; do
    case "$arg" in
      --check) CHECK=1 ;;
      --no-voice) VOICE=0 ;;
      --no-docs) DOCS=0 ;;
      --no-browser) BROWSER=0 ;;
      -h|--help) echo "$USAGE"; exit 0 ;;
      *) fail "Unknown option: $arg. $USAGE" ;;
    esac
  done

  step "Checking this computer"
  [ "$(id -u)" -ne 0 ] || fail "Run this as a normal user, without sudo."
  export PATH="$BIN:$PATH"
  OS="$(uname -s)"
  case "$OS" in
    Darwin) check_mac ;;
    Linux) check_linux ;;
    *) fail "Unsupported system: $OS. Luna works on macOS, on Linux, and on Windows with install.ps1." ;;
  esac
  case "$BASE/" in
    "$(cd "$HOME" && pwd -P)"/*|"$HOME"/*) ;;
    *) bad "Put the Luna folder in your home folder: the protections of Luna are designed for that." ;;
  esac
  local target="$BASE/bin/luna"
  if [ -e "$LINK" ] || [ -L "$LINK" ]; then
    [ "$(readlink "$LINK" || true)" = "$target" ] || bad "$LINK already exists and belongs to something else: move it away."
  fi

  # The model that this computer can run.
  local model="" context="" size=18 slow=0
  if [ "$OS" = Darwin ]; then
    if [ "$RAM" -lt 32 ]; then model="qwen3.5:9b" context=16384 size=8; fi
    [ "$RAM" -ge 16 ] && good "$RAM GB of memory" || bad "$RAM GB of memory: Luna needs at least 16 GB."
  else
    [ "$GPU" -eq 0 ] && info "No graphics card with its own memory found" || good "Graphics card: $GPU GB"
    if [ "$GPU" -lt 23 ]; then model="qwen3.5:9b" context=16384 size=8; fi
    [ "$GPU" -ge 8 ] || slow=1
    local least=16; if [ "$WSL" = 1 ]; then least=11; fi  # Windows keeps its own share
    if [ "$RAM" -ge "$least" ] || { [ "$GPU" -ge 8 ] && [ "$RAM" -ge 7 ]; }; then good "$RAM GB of memory"
    elif [ "$WSL" = 1 ]; then bad "$RAM GB of memory for Linux: $least GB needed without a graphics card of 8 GB. WSL only gets half of the memory of Windows: see 'memory' in https://learn.microsoft.com/windows/wsl/wsl-config"
    else bad "$RAM GB of memory: Luna needs 16 GB, or a graphics card of 8 GB."; fi
  fi
  if [ -e "$BASE/config.local.json" ]; then model=""; fi
  local free; free=$(( $(df -Pk "$HOME" | awk 'NR==2 {print $4}') / 1048576 ))
  if has ollama && answers && grep -q "\"${model:-qwen3.8:27b}\"" <<< "$(curl -fs "$API/api/tags")"; then size=0; fi
  [ "$free" -ge $((size + 5)) ] && good "$free GB free on the disk" || bad "$free GB free on the disk: $((size + 5)) GB needed."
  if curl -fsI --max-time 15 https://ollama.com >/dev/null 2>&1; then good "Internet connection"
  elif has curl; then bad "No internet connection: it is needed for the installation only."; fi

  if [ "$CHECK" = 1 ]; then
    if [ "$OS" = Linux ] && has bwrap; then isolation_works && good "Isolation of the commands works" || info "Isolation is blocked: the installation will try to repair it"; fi
    step "Result"
    if [ "${#MISSING[@]}" -gt 0 ]; then info "The installation will add: ${MISSING[*]}"; fi
    if [ "$PROBLEMS" -gt 0 ]; then info "$PROBLEMS problem(s) to solve first, marked ✗ above"; exit 1; fi
    info "This computer can run Luna, with the model ${model:-of the settings}"
    exit 0
  fi
  [ "$PROBLEMS" -eq 0 ] || fail "$PROBLEMS problem(s) to solve first, marked ✗ above. Nothing was changed."

  step "Programs"
  if [ "${#MISSING[@]}" -gt 0 ]; then install_missing; fi
  good "Everything needed is there"
  if [ "$OS" = Linux ]; then repair_isolation; fi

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
  if [ -n "$model" ]; then  # settings for this computer, kept by updates
    echo "{\"model\": \"$model\", \"context\": $context}" > config.local.json
    info "Lighter model for this computer. It makes more mistakes: do not rely on it for accounting"
  fi
  if [ "$slow" = 1 ]; then info "Without a graphics card, answers will be slow: several minutes for long ones"; fi
  if [ "$VOICE" = 1 ]; then
    uv pip install --python .venv/bin/python -r requirements-voice.txt
    step "Voice models"
    .venv/bin/python src/main.py --setup-voice
  fi

  if [ "$DOCS" = 1 ]; then  # useful, but not needed to run: a failure must not stop the installation
    step "Programming documentation"
    .venv/bin/python src/main.py --setup-docs || info "Incomplete. To try again later: luna --setup-docs"
  fi

  if [ "$BROWSER" = 1 ]; then  # same
    step "Separate browser"
    .venv/bin/python src/main.py --setup-browser || info "Not installed: Luna works without it. To try again later: luna --setup-browser"
  fi

  step "Language model"
  model="$(.venv/bin/python -c 'import sys; sys.path.insert(0, "src"); import agent; agent.load_config(); print(agent.CONFIG["model"])')"
  start_ollama
  export OLLAMA_HOST=127.0.0.1:11434
  if ollama show "$model" >/dev/null 2>&1; then
    good "$model: already downloaded"
  else
    info "Downloading $model, the longest step. If it is interrupted, run the same command again to resume."
    ollama pull "$model"
  fi

  step "Checking the installation"
  .venv/bin/python src/main.py --help >/dev/null && good "Luna starts"
  info "Waiting for a first word from the model, up to a few minutes"
  if ! model_answers "$model" && [ "$OS" = Linux ]; then
    info "Ollama is damaged: installing it again"
    cleanup; SERVER=""
    official https://ollama.com/install.sh
    sleep 3
    start_ollama
    model_answers "$model" || true
  fi
  case "$ANSWER" in *'"done":true'*) good "The model answers" ;; *) fail "The model does not answer: ${ANSWER:0:400}" ;; esac

  step "The Luna command"
  mkdir -p "$BIN"
  [ -L "$LINK" ] || ln -s "$target" "$LINK"
  good "$LINK"
  local line='export PATH="$HOME/.local/bin:$PATH"' rc=""
  case "$(basename "${SHELL:-bash}")" in
    zsh) rc="$HOME/.zshrc" ;;
    bash) if [ "$OS" = Darwin ]; then rc="$HOME/.bash_profile"; else rc="$HOME/.bashrc"; fi ;;
    *) info "If the luna command is not found, add ~/.local/bin to the PATH in the settings of your shell" ;;
  esac
  if [ -n "$rc" ] && ! grep -qsF '.local/bin' "$rc"; then
    printf '\n# Added by Luna\n%s\n' "$line" >> "$rc"
    info "Added ~/.local/bin to the PATH in $rc"
  fi

  step "Luna is installed"
  info "Open a new terminal window, go to a folder (type  cd  and a space, drag the folder into the window, Enter), then type  luna"
  [ "$VOICE" = 0 ] || info 'To talk to her: luna --voice, then say "Luna"'
}

main "$@"  # at the end: a download cut in the middle runs nothing
