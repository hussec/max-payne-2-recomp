#!/bin/sh
# Build Max Payne 2.app from your own copy of the game, in one command:
#   ./make-app.sh                     asks for the Max Payne 2 folder in a Finder window
#   ./make-app.sh --game DIR          or give it here (MP2_GAME_DIR also works)
# Options: --skip-lift (reuse build-lift/liblifted_game.dylib), --keep-intermediate, -y (no prompts)
# Result: dist/Max Payne 2.app.  It holds a copy of your game, so it is for your own use.
set -e
ROOT=$(cd "$(dirname "$0")" && pwd)
cd "$ROOT"
GAME=${MP2_GAME_DIR:-}
SKIP_LIFT=0 CLEAN=--clean YES=0

say()  { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
fail() { printf '\n\033[31mError:\033[0m %s\n' "$*" >&2; exit 1; }
ask()  { [ $YES = 1 ] && return 0; printf '%s [Y/n] ' "$1"; read -r a; case $a in [nN]*) return 1;; esac; }

while [ $# -gt 0 ]; do
    case $1 in
        --game) GAME=${2:?--game needs a folder}; shift;;
        --skip-lift) SKIP_LIFT=1;;
        --keep-intermediate) CLEAN=;;
        -y|--yes) YES=1;;
        -h|--help) sed -n '2,7p' "$0" | sed 's/^# \{0,1\}//'; exit 0;;
        *) fail "unknown option $1 (see ./make-app.sh --help)";;
    esac
    shift
done

say "Checking this Mac"
[ "$(uname -m)" = arm64 ] || fail "this needs an Apple Silicon Mac (M1 or later)."
MACOS=$(sw_vers -productVersion | cut -d. -f1)
[ "$MACOS" -ge 13 ] || fail "this needs macOS 13 (Ventura) or later; this Mac has $(sw_vers -productVersion)."
if ! xcode-select -p >/dev/null 2>&1 || ! command -v clang >/dev/null 2>&1; then
    xcode-select --install >/dev/null 2>&1 || true
    fail "the Xcode Command Line Tools are needed. Finish the installer, then run ./make-app.sh again."
fi
if ! command -v brew >/dev/null 2>&1; then
    [ -x /opt/homebrew/bin/brew ] && eval "$(/opt/homebrew/bin/brew shellenv)"
fi
command -v brew >/dev/null 2>&1 || fail "Homebrew is needed (https://brew.sh)."
if ! brew list sdl3 >/dev/null 2>&1; then
    ask "SDL3 (window, input and sound library) is missing. Install it with Homebrew?" || fail "SDL3 is needed: brew install sdl3"
    brew install sdl3
fi
PY=
for p in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v $p >/dev/null 2>&1 && $p -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
        PY=$(command -v $p); break
    fi
done
[ -n "$PY" ] || fail "Python 3.10 or later is needed: brew install python@3.13"
echo "OK: $(sw_vers -productName) $(sw_vers -productVersion), $(clang --version | head -n 1), $($PY --version)"

say "Finding your Max Payne 2 folder"
if [ -z "$GAME" ]; then
    if [ -f "$ROOT/Max Payne 2/maxpayne2.exe" ]; then
        GAME="$ROOT/Max Payne 2"
    else
        echo "Pick the folder of your installed Max Payne 2 (the one with maxpayne2.exe in it)."
        GAME=$(osascript -e 'POSIX path of (choose folder with prompt "Choose your Max Payne 2 folder (the one with maxpayne2.exe)")' 2>/dev/null) \
            || fail "no folder chosen. You can also run: ./make-app.sh --game \"/path/to/Max Payne 2\""
    fi
fi
GAME=${GAME%/}
echo "Using: $GAME"

say "Setting up the build tools (Python packages)"
VENV="$ROOT/.venv-build"
[ -x "$VENV/bin/python" ] || "$PY" -m venv "$VENV"
"$VENV/bin/python" -m pip install -q --disable-pip-version-check -r "$ROOT/requirements.txt"

say "Checking the game files"
"$VENV/bin/python" -m mp2recomp check --game "$GAME"

if [ $SKIP_LIFT = 0 ]; then
    say "Recompiling the game (this takes a while)"
    # shellcheck disable=SC2086
    "$VENV/bin/python" -m mp2recomp lift --game "$GAME" --group all $CLEAN
else
    say "Reusing the lifted library"
    [ -f "$ROOT/build-lift/liblifted_game.dylib" ] || fail "no build-lift/liblifted_game.dylib to reuse"
fi

say "Building the native host"
make -C "$ROOT/host"

say "Assembling the app"
"$ROOT/tools/package_app.sh" "$GAME" "$ROOT/build-lift/liblifted_game.dylib" "$ROOT/dist"
say "Done"
echo "Open dist/Max Payne 2.app. Saves and settings live in ~/Library/Application Support/Max Payne 2 Recomp."
