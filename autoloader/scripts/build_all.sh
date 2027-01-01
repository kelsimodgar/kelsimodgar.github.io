#!/usr/bin/env bash
# Builds everything: the local jailbreak page (with the WebKit chain overlay),
# the page blob, the PS5 ELF and the package.
#   bash scripts/build_all.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

bash scripts/build_site.sh

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
    for candidate in "$ROOT/.deps/python/python.exe" \
        "${TEMP:-/tmp}/py312/python.exe" \
        "/c/Users/AC/AppData/Local/Temp/py312/python.exe" \
        "$(command -v python3 2>/dev/null || true)" \
        "$(command -v python 2>/dev/null || true)"; do
        case "$candidate" in *WindowsApps*) continue ;; esac
        if [ -n "$candidate" ] && [ -x "$candidate" ]; then PY="$candidate"; break; fi
    done
fi
if [ -z "$PY" ]; then
    echo "Error: Python 3 not found. Set PYTHON=/path/to/python.exe" >&2
    exit 1
fi

echo "== pack page into blob and file table =="
"$PY" scripts/pack_web.py --site build/site --blob build/site_blob.bin --header src/site_index.h

bash scripts/build_elf.sh
bash scripts/build_pkg.sh
