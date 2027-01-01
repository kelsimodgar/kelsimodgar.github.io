#!/usr/bin/env bash
# Builds the jailbreak page for WebKit Auto Loader into build/site.
#
# It unpacks tools/build_site.py from the site repo source parts, fetches the
# pinned ElNino upstream and the pinned payloads, and runs the site build with
# --chain-overlay. That option adds the WebKit chain overlay (fast timing, the
# wider heap range checks, the observer-table walk retry) to boot.fast.js,
# arw.js and fontranges-entry.js. The GitHub Pages site does not have that
# overlay; the Auto Loader page does.
#
# Needs: git, curl, xz, base64, Python 3 and the site repo next to this one
# (../kelsimodgar.github.io by default; set SITE_REPO to change it).
# Optional env vars: PYTHON (path to python.exe).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

ELNINO_COMMIT="d4d069df6a87c93348f87028e94632df291490c2"
if [ -z "${SITE_REPO:-}" ]; then
    if ls "$ROOT"/../tools/site-src.tar.xz.b64.part* >/dev/null 2>&1; then
        SITE_REPO="$ROOT/.."
    else
        SITE_REPO="$ROOT/../kelsimodgar.github.io"
    fi
fi

find_python() {
    local candidate
    for candidate in "${PYTHON:-}" \
        "$ROOT/.deps/python/python.exe" \
        "${TEMP:-/tmp}/py312/python.exe" \
        "/c/Users/AC/AppData/Local/Temp/py312/python.exe" \
        "$(command -v python3 2>/dev/null || true)" \
        "$(command -v python 2>/dev/null || true)"; do
        case "$candidate" in *WindowsApps*) continue ;; esac
        if [ -n "$candidate" ] && [ -x "$candidate" ]; then echo "$candidate"; return 0; fi
    done
    return 1
}

PY="$(find_python || true)"
if [ -z "$PY" ]; then
    echo "Error: Python 3 not found. Set PYTHON=/path/to/python.exe" >&2
    exit 1
fi

WORK="$ROOT/.build/site-src"
rm -rf "$WORK" "$ROOT/build/site"
mkdir -p "$WORK/tools" "$WORK/site" "$ROOT/build"

if [ ! -f "$SITE_REPO/tools/site-src.tar.xz.b64.part00" ] && [ ! -f "$SITE_REPO/tools/site-src.tar.xz.b64.part01" ]; then
    echo "Error: site source parts not found in $SITE_REPO/tools (set SITE_REPO)." >&2
    exit 1
fi
cat "$SITE_REPO"/tools/site-src.tar.xz.b64.part* | base64 -d | xz -dc | tar -C "$WORK" -xf -
test -f "$WORK/tools/build_site.py"

echo "== fetch upstream ElNino $ELNINO_COMMIT =="
# core.autocrlf=false keeps LF line endings, the same as the site CI build.
git -c core.autocrlf=false clone --quiet --no-checkout https://github.com/BreadJS/elnino.git "$WORK/site/elnino"
git -C "$WORK/site/elnino" -c core.autocrlf=false checkout --quiet "$ELNINO_COMMIT"
test "$(git -C "$WORK/site/elnino" rev-parse HEAD)" = "$ELNINO_COMMIT"
mkdir -p "$WORK/payloads"
git -C "$WORK/site/elnino" show "$ELNINO_COMMIT:payloads/pldmgr_v0.6.6.elf" > "$WORK/payloads/pldmgr_v0.6.6.elf"
printf '%s  2026-12-24 20:01:06 +0000 docs: Add 14.42 to the supported firmware table\n' "$ELNINO_COMMIT" > "$WORK/site/elnino/UPSTREAM.txt"
mv "$WORK/site/elnino/README.md" "$WORK/site/elnino/README.upstream.md"
rm -rf "$WORK/site/elnino/.git" "$WORK/site/elnino/docs" "$WORK/site/elnino/payloads" "$WORK/site/elnino/tools" "$WORK/site/elnino/LICENSE"
test -f "$WORK/site/elnino/elfldr.elf"
test -f "$WORK/site/elnino/src/main.js"

echo "== download pinned payloads =="
fetch() { curl -fsSL --retry 3 -o "$WORK/payloads/$1" "$2"; }
fetch ftpsrv-ps5.elf https://github.com/ps5-payload-dev/ftpsrv/releases/download/v0.23/ftpsrv-ps5.elf
fetch nanodns.elf https://github.com/drakmor/nanoDNS/releases/download/0.4a/nanodns.elf
fetch nexHEN-PS5.elf https://github.com/ItsJokerZz/nexHEN/releases/download/v1.10/nexHEN-PS5.elf
cp "$SITE_REPO/luskstuff/luskstuff.elf" "$WORK/payloads/luskstuff.elf"
fetch shadowmountplus.elf https://github.com/drakmor/ShadowMountPlus/releases/download/1.17beta13b/shadowmountplus.elf
fetch savegarage-jb-ps5.elf https://github.com/chewlord76/save-garage-jb-ps5/releases/download/v1.68.0-jb-ps5.2/savegarage-jb-ps5.elf
fetch ViceTuner_v2.4.2.elf https://github.com/HSgod/ViceTuner/releases/download/v2.4.2/ViceTuner_v2.4.2.elf

echo "== verify payload hashes =="
(
    cd "$WORK/payloads"
    sha256sum -c <<'EOF'
a8034055d6f9beaf4dffa4601d6505172579ab0c5f16874966f3bae89efce39f  pldmgr_v0.6.6.elf
93a20d6279e41af4a3d7c5d19edfa7954711a30e6dee921f7a33f3e447ef2ab9  ftpsrv-ps5.elf
9accb9763d126fd012eb75d870791d6ed104036424d63cefd7bbc37713b1f464  nanodns.elf
7ca88ac3bb30e45476188df820c33b652bb245baf06f8c910ea5a714c26e131b  nexHEN-PS5.elf
7f7b7693b853deef29da4b4cd4d4a87da3ddfb117a2b063a929dd1490017b969  luskstuff.elf
ae28a25402ffa3d11edf0de835aab052d2514ac7b1a4b0a50c38ddb853b5986e  shadowmountplus.elf
8a31aecfe3546f8acbc5d7d605e0ffce12023283e235b8752e6c7e324715c459  savegarage-jb-ps5.elf
c5eec71d9b933a2b2374a1bb9a2dcc8d4213f8b62d2d050908d1b45f6d56cbc7  ViceTuner_v2.4.2.elf
EOF
)

echo "== build page with the WebKit chain overlay =="
"$PY" "$WORK/tools/build_site.py" --stage "$ROOT/build/site" --chain-overlay --skip-payload webkitloader
echo "Page ready: $ROOT/build/site"
