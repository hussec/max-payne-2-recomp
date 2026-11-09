#!/bin/sh
# Run the game from a checkout, without building the .app:
#   ./play.sh [options]
# The game folder is $MP2_GAME_DIR, or "Max Payne 2" in the checkout.  Options go to mp2host
# (--window, --intro skip, --audio off, --resolution WxH, ...).
set -e
ROOT=$(cd "$(dirname "$0")" && pwd)
GAME=${MP2_GAME_DIR:-"$ROOT/Max Payne 2"}
LIB=${MP2_LIB:-"$ROOT/build-lift/liblifted_game.dylib"}
[ -d "$GAME" ] || { echo "play.sh: no game folder at $GAME (set MP2_GAME_DIR)" >&2; exit 2; }
[ -f "$LIB" ] || { echo "play.sh: no lifted library at $LIB (run ./make-app.sh or mp2recomp lift)" >&2; exit 2; }
[ -x "$ROOT/build/mp2host" ] || make -C "$ROOT/host"
mkdir -p "$ROOT/build"
exec "$ROOT/build/mp2host" "$GAME" --lib "$LIB" --window "$@"
