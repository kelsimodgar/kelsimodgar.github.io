#!/usr/bin/env bash
# Builds the installable PS5 package from build/WebKitAutoLoader.elf.
# Output: dist/WebKitAutoLoader-v1.0.0-fw14.00-14.42.pkg and its .sha256 file.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

VERSION="1.0.0"

find_dotnet() {
    local candidate
    for candidate in "${DOTNET:-}" \
        "${TEMP:-/tmp}/dotnet10/dotnet.exe" \
        "/c/Users/AC/AppData/Local/Temp/dotnet10/dotnet.exe" \
        "$(command -v dotnet 2>/dev/null || true)"; do
        if [ -n "$candidate" ] && [ -x "$candidate" ]; then
            if "$candidate" --list-sdks 2>/dev/null | grep -q '^10\.'; then
                echo "$candidate"
                return 0
            fi
        fi
    done
    return 1
}

DOTNET_BIN="$(find_dotnet || true)"
if [ -z "$DOTNET_BIN" ]; then
    echo "Error: .NET 10 SDK not found. Set DOTNET=/path/to/dotnet.exe" >&2
    exit 1
fi

if [ ! -f "$ROOT/build/WebKitAutoLoader.elf" ]; then
    echo "Error: build/WebKitAutoLoader.elf is missing. Run scripts/build_elf.sh first." >&2
    exit 1
fi
for f in param.json icon0.png pic0.png pic1.png; do
    if [ ! -f "$ROOT/pkg/sce_sys/$f" ]; then
        echo "Error: pkg/sce_sys/$f is missing." >&2
        exit 1
    fi
done

STAGE="$ROOT/dist/stage"
PKG_NAME="WebKitAutoLoader-v${VERSION}-fw14.00-14.42.pkg"
PKG_PATH="$ROOT/dist/$PKG_NAME"

rm -rf "$STAGE"
mkdir -p "$STAGE/sce_sys"
cp "$ROOT/build/WebKitAutoLoader.elf" "$STAGE/eboot.bin"
cp "$ROOT/pkg/sce_sys/param.json" "$STAGE/sce_sys/param.json"
cp "$ROOT/pkg/sce_sys/icon0.png" "$STAGE/sce_sys/icon0.png"
cp "$ROOT/pkg/sce_sys/pic0.png" "$STAGE/sce_sys/pic0.png"
cp "$ROOT/pkg/sce_sys/pic1.png" "$STAGE/sce_sys/pic1.png"

export DOTNET_CLI_TELEMETRY_OPTOUT=1
export DOTNET_NOLOGO=1
export DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1

echo "== build package builder =="
"$DOTNET_BIN" build "$ROOT/tools/ps5_pkg_builder/WebKitAutoLoaderPkgBuilder.csproj" -c Release -v minimal

echo "== build and verify package =="
rm -f "$PKG_PATH" "$PKG_PATH.sha256"
"$DOTNET_BIN" "$ROOT/tools/ps5_pkg_builder/bin/Release/net10.0/WebKitAutoLoaderPkgBuilder.dll" "$STAGE" "$PKG_PATH"

if [ ! -f "$PKG_PATH" ]; then
    echo "Error: package was not created." >&2
    exit 1
fi

(
    cd "$ROOT/dist"
    sha256sum "$PKG_NAME" > "$PKG_NAME.sha256"
)
rm -rf "$STAGE"
echo "== output =="
ls -l "$PKG_PATH" "$PKG_PATH.sha256"
cat "$PKG_PATH.sha256"
