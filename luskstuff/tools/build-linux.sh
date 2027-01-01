#!/usr/bin/env bash
# Build kstuff-fr.elf on Ubuntu 24.04 (or WSL Ubuntu 24.04).
#
# Run in this folder:  bash tools/build-linux.sh
# The first run downloads the PS5 payload SDK source and SQLite 3.46.1 and
# builds them in $KSTUFF_BUILD_DIR (default: $HOME/kstuff-fr-build).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

export PATH="/usr/lib/llvm-18/bin:$PATH"

missing=()
for tool in make gcc clang llvm-ar llvm-objcopy llvm-strip ar objcopy strip \
            ld.lld nasm yasm python3 unzip curl git sha256sum rev; do
  command -v "$tool" >/dev/null 2>&1 || missing+=("$tool")
done
if ((${#missing[@]})); then
  echo "Missing tools: ${missing[*]}" >&2
  echo "Install them first:" >&2
  echo "  sudo apt-get update" >&2
  echo "  sudo apt-get install -y --no-install-recommends \\" >&2
  echo "    build-essential binutils clang-18 lld-18 llvm-18 nasm yasm unzip curl git python3" >&2
  exit 1
fi

WORK="${KSTUFF_BUILD_DIR:-$HOME/kstuff-fr-build}"
SDK_REPO="https://github.com/ps5-payload-dev/sdk.git"
SDK_COMMIT="dfcd88c5b30c6afd60a8ee771e46fef23e6a6aa0"
SQLITE_URL="https://www.sqlite.org/2024/sqlite-amalgamation-3460100.zip"
SQLITE_SHA256="77823cb110929c2bcb0f5d48e4833b5c59a8a6e40cdea3936b99e199dbbe5784"
mkdir -p "$WORK"

# 1. PS5 payload SDK at the pinned commit (has 14.23, 14.40 and 14.42).
if [[ ! -f "$WORK/ps5-payload-sdk/toolchain/prospero.mk" ]]; then
  echo "[1/3] Building the PS5 payload SDK at ${SDK_COMMIT:0:7}..."
  if [[ ! -d "$WORK/sdk-src/.git" ]]; then
    mkdir -p "$WORK/sdk-src"
    git -C "$WORK/sdk-src" init -q
    git -C "$WORK/sdk-src" remote add origin "$SDK_REPO" 2>/dev/null || true
  fi
  if [[ ! -f "$WORK/sdk-src/Makefile" ]]; then
    git -C "$WORK/sdk-src" fetch --depth 1 origin "$SDK_COMMIT"
    git -C "$WORK/sdk-src" checkout -q FETCH_HEAD
  fi
  make -C "$WORK/sdk-src" DESTDIR="$WORK/ps5-payload-sdk" -j"$(nproc)" install
fi
export PS5_PAYLOAD_SDK="$WORK/ps5-payload-sdk"

# 2. SQLite 3.46.1 compiled for the PS5.
if [[ ! -f "$PS5_PAYLOAD_SDK/target/include/sqlite3.h" || \
      ! -f "$PS5_PAYLOAD_SDK/target/user/homebrew/lib/libsqlite3.a" ]]; then
  echo "[2/3] Building SQLite 3.46.1 for the PS5..."
  if [[ ! -f "$WORK/sqlite.zip" ]]; then
    curl -fL --retry 3 -o "$WORK/sqlite.zip" "$SQLITE_URL"
  fi
  printf '%s  %s\n' "$SQLITE_SHA256" "$WORK/sqlite.zip" | sha256sum --check
  unzip -q -o "$WORK/sqlite.zip" -d "$WORK"
  sqlite_src="$WORK/sqlite-amalgamation-3460100"
  "$PS5_PAYLOAD_SDK/bin/prospero-clang" -O2 -fPIC \
    -DSQLITE_THREADSAFE=1 -DSQLITE_OMIT_LOAD_EXTENSION \
    -c "$sqlite_src/sqlite3.c" -o "$WORK/sqlite3.o"
  mkdir -p "$PS5_PAYLOAD_SDK/target/user/homebrew/lib"
  "$PS5_PAYLOAD_SDK/bin/prospero-ar" rcs \
    "$PS5_PAYLOAD_SDK/target/user/homebrew/lib/libsqlite3.a" "$WORK/sqlite3.o"
  cp "$sqlite_src/sqlite3.h" "$PS5_PAYLOAD_SDK/target/include/sqlite3.h"
fi

# 3. Build kstuff-fr.elf.
echo "[3/3] Building kstuff-fr.elf..."
make -j"$(nproc)"
test -s kstuff-fr.elf
echo "Built: $ROOT/kstuff-fr.elf"
sha256sum kstuff-fr.elf
