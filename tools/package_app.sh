#!/bin/sh
# Assemble a self-contained, double-clickable Max Payne 2.app from the built host, a lifted
# library and the user's game folder.  make-app.sh runs this; it also works on its own:
#   tools/package_app.sh GAME_DIR LIB [OUT_DIR]        (OUT_DIR default: dist)
# The game folder is copied into the app (Contents/Resources/game).  Saves and settings stay in
# ~/Library/Application Support/Max Payne 2 Recomp, so rebuilding keeps them.  The app is for
# personal use only: it contains the game.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
GAME=${1:?usage: package_app.sh GAME_DIR LIB [OUT_DIR]}
LIB=${2:?usage: package_app.sh GAME_DIR LIB [OUT_DIR]}
OUT=${3:-"$ROOT/dist"}
BUILD="$ROOT/build"
SDL_PREFIX=${SDL:-$(brew --prefix 2>/dev/null || echo /opt/homebrew)}
SDL_LIB="$SDL_PREFIX/opt/sdl3/lib/libSDL3.0.dylib"
[ -f "$SDL_LIB" ] || SDL_LIB="$SDL_PREFIX/lib/libSDL3.0.dylib"

for f in "$BUILD/mp2host" "$BUILD/libmprender.dylib" "$BUILD/libmpaudio.dylib" "$LIB" "$SDL_LIB"; do
    [ -f "$f" ] || { echo "package_app.sh: missing $f" >&2; exit 2; }
done

APP="$OUT/Max Payne 2.app"
C="$APP/Contents"
echo "Assembling $APP"
rm -rf "$APP"
mkdir -p "$C/MacOS" "$C/Resources"

# Binaries; SDL3 comes along and every reference to it goes through @rpath (= Contents/MacOS).
cp "$BUILD/mp2host" "$BUILD/libmprender.dylib" "$BUILD/libmpaudio.dylib" "$C/MacOS/"
cp "$LIB" "$C/MacOS/liblifted_game.dylib"
cp -L "$SDL_LIB" "$C/MacOS/libSDL3.0.dylib"
chmod u+w "$C/MacOS/"*
install_name_tool -id @rpath/libSDL3.0.dylib "$C/MacOS/libSDL3.0.dylib" 2>/dev/null
install_name_tool -id @rpath/liblifted_game.dylib "$C/MacOS/liblifted_game.dylib"
for bin in "$C/MacOS/mp2host" "$C/MacOS/libmpaudio.dylib"; do
    old=$(otool -L "$bin" | awk '/libSDL3/ {print $1; exit}')
    [ -n "$old" ] && install_name_tool -change "$old" @rpath/libSDL3.0.dylib "$bin"
    for rp in $(otool -l "$bin" | awk '/LC_RPATH/ {getline; getline; print $2}'); do
        [ "$rp" = "@executable_path" ] || install_name_tool -delete_rpath "$rp" "$bin"
    done
done

# Launcher: the bundle's main executable.  Extra host options go in launch-options (one line).
cat > "$C/MacOS/Max Payne 2" <<'EOF'
#!/bin/sh
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=${MAXPAYNE2_DATA:-"$HOME/Library/Application Support/Max Payne 2 Recomp"}
LOG="$HOME/Library/Logs/Max Payne 2 Recomp.log"
mkdir -p "$DATA" "$(dirname "$LOG")"
[ -f "$DATA/launch-options" ] || cat > "$DATA/launch-options" <<'OPT'
# mp2host options for Max Payne 2.app, on one line below (lines starting with # are ignored). Examples:
#   --resolution 1920x1080      --game-mode windowed      --intro skip      --audio off
#   --pad classic (controller layout; modern is the default)      --pad-look 900 (aim speed)      --pad-invert
OPT
OPTS=$(grep -v '^[[:space:]]*#' "$DATA/launch-options" | tr '\n' ' ')
cd "$HERE"
# shellcheck disable=SC2086
"$HERE/mp2host" "$HERE/../Resources/game" --lib "$HERE/liblifted_game.dylib" --window $OPTS "$@" >"$LOG" 2>&1
status=$?
if [ $status -ne 0 ]; then
    msg=$(tail -n 5 "$LOG" | tr '"\\' "'/")
    osascript -e "display alert \"Max Payne 2 stopped with an error (code $status)\" message \"$msg

Full log: ~/Library/Logs/Max Payne 2 Recomp.log\"" >/dev/null 2>&1
fi
exit $status
EOF
chmod +x "$C/MacOS/Max Payne 2"

# The game, without installer leftovers.
echo "Copying the game files (about 1.8 GB)..."
rsync -a --exclude 'unins000.*' --exclude 'DirectX' --exclude '.DS_Store' "$GAME/" "$C/Resources/game/"

# Icon from the exe's resources.
ICON_KEY=""
EXE=$(find "$GAME" -maxdepth 1 -iname 'maxpayne2.exe' | head -n 1)
if [ -n "$EXE" ] && [ -f "$ROOT/tools/extract_icon.py" ]; then
    PY="$ROOT/.venv/bin/python"; [ -x "$PY" ] || PY=python3
    TMP_ICO=$(mktemp -t mp2_icon).ico
    if "$PY" "$ROOT/tools/extract_icon.py" "$EXE" "$TMP_ICO" 2>/dev/null; then
        T=$(mktemp -d)
        mkdir "$T/AppIcon.iconset"
        sips -s format png "$TMP_ICO" --out "$T/icon.png" >/dev/null
        for s in 16 32 128 256 512; do
            sips -z $s $s "$T/icon.png" --out "$T/AppIcon.iconset/icon_${s}x${s}.png" >/dev/null
            d=$((s * 2))
            sips -z $d $d "$T/icon.png" --out "$T/AppIcon.iconset/icon_${s}x${s}@2x.png" >/dev/null
        done
        iconutil -c icns "$T/AppIcon.iconset" -o "$C/Resources/AppIcon.icns" 2>/dev/null && \
            ICON_KEY="<key>CFBundleIconFile</key><string>AppIcon</string>"
        rm -rf "$T"
    fi
    rm -f "$TMP_ICO"
fi

VERSION=$(git -C "$ROOT" describe --always --dirty 2>/dev/null || echo dev)
cat > "$C/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>Max Payne 2</string>
    <key>CFBundleDisplayName</key><string>Max Payne 2</string>
    <key>CFBundleIdentifier</key><string>io.github.maxpayne2recomp</string>
    <key>CFBundleExecutable</key><string>Max Payne 2</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>1.0</string>
    <key>CFBundleVersion</key><string>$VERSION</string>
    $ICON_KEY
    <key>LSMinimumSystemVersion</key><string>13.0</string>
    <key>LSArchitecturePriority</key><array><string>arm64</string></array>
    <key>LSApplicationCategoryType</key><string>public.app-category.action-games</string>
    <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
EOF

echo "Signing..."
codesign --force --deep --sign - "$APP"
echo "Done: $APP"
