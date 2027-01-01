#!/usr/bin/env bash
# Builds the PS5 ELF build/WebKitAutoLoader.elf for firmware 14.00-14.42.
#
# It links the C sources and the packed page (build/site_blob.bin and
# src/site_index.h, made by scripts/pack_web.py).
#
# Optional env vars:
#   CLANG       path to Clang 18+ (used with LD_LLD, preferred)
#   LD_LLD      path to ld.lld 18+
#   ZIG         path to zig 0.15.x (fallback if Clang/ld.lld are not found)
#   PS5_SDK     path to the ps5-payload-sdk directory
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

find_tool() {
    local name="$1"; shift
    if [ -n "${!name:-}" ] && [ -x "${!name}" ]; then echo "${!name}"; return 0; fi
    for candidate in "$@"; do
        if [ -n "$candidate" ] && [ -x "$candidate" ]; then echo "$candidate"; return 0; fi
    done
    return 1
}

CC_BIN="$(find_tool CLANG \
    "/c/Users/AC/AppData/Local/kstuff-fr-build/toolchain/llvm/bin/clang.exe" \
    "$(command -v clang 2>/dev/null || true)" || true)"
LD_BIN="$(find_tool LD_LLD \
    "/c/Users/AC/AppData/Local/kstuff-fr-build/toolchain/llvm/bin/ld.lld.exe" \
    "$(command -v ld.lld 2>/dev/null || true)" || true)"
ZIG_BIN="$(find_tool ZIG \
    "$ROOT/.deps/zig/zig.exe" "$ROOT/.deps/zig.exe" \
    "/c/Users/AC/AppData/Local/Temp/zig/zig-x86_64-windows-0.15.2/zig.exe" \
    "$(command -v zig 2>/dev/null || true)" || true)"

if [ -n "$CC_BIN" ] && [ -n "$LD_BIN" ]; then
    TOOLCHAIN_MODE=clang
elif [ -n "$ZIG_BIN" ]; then
    TOOLCHAIN_MODE=zig
else
    echo "Error: need Clang 18+ and ld.lld (set CLANG and LD_LLD), or Zig 0.15.x (set ZIG)." >&2
    exit 1
fi

SDK=""
for candidate in "${PS5_SDK:-}" "${PS5_PAYLOAD_SDK:-}" \
    "$ROOT/.deps/ps5-payload-sdk" \
    "/c/Users/AC/AppData/Local/Temp/kbuild/sdkfull/ps5-payload-sdk" \
    "/c/Users/AC/AppData/Local/Temp/ps5sdk_extract/ps5-payload-sdk" \
    "/c/Users/AC/AppData/Local/Temp/ps5-sdk/ps5-payload-sdk"; do
    if [ -n "$candidate" ] && [ -d "$candidate/target/include" ]; then SDK="$candidate"; break; fi
done
if [ -z "$SDK" ]; then
    echo "Error: PS5 payload SDK not found. Set PS5_SDK=/path/to/ps5-payload-sdk" >&2
    exit 1
fi

if [ ! -f "$ROOT/build/site_blob.bin" ] || [ ! -f "$ROOT/src/site_index.h" ]; then
    echo "Error: the packed page is missing. Run scripts/build_site.sh and scripts/pack_web.py first." >&2
    exit 1
fi
if [ ! -f "$ROOT/tools/crt1-14xx.o" ]; then
    echo "Error: tools/crt1-14xx.o is missing." >&2
    exit 1
fi

BUILD="$ROOT/.build/ps5"
OBJ="$BUILD/obj"
rm -rf "$OBJ"
mkdir -p "$OBJ" "$ROOT/build"

SRCS=(
    main.c net_utils.c log.c http_server.c ps5_launch.c
)

CFLAGS=(
    -target x86_64-linux-musl -nostdlibinc -fno-stack-protector -fno-plt -fPIE
    -I"$SDK/target/include" -I"$ROOT/include" -I"$ROOT/src" -I"$ROOT/build"
    -D__PROSPERO__=1 -std=gnu11 -O2 -Wall -Wextra -ffunction-sections -fdata-sections
    -Wno-unused-parameter
)

if [ "$TOOLCHAIN_MODE" = "clang" ]; then
    echo "Toolchain: $CC_BIN + $LD_BIN"
else
    echo "Toolchain: $ZIG_BIN"
fi

OBJS=()
for src in "${SRCS[@]}"; do
    obj="$OBJ/${src%.c}.o"
    echo "CC $src"
    if [ "$TOOLCHAIN_MODE" = "clang" ]; then
        "$CC_BIN" "${CFLAGS[@]}" -c "$ROOT/src/$src" -o "$obj"
    else
        "$ZIG_BIN" cc "${CFLAGS[@]}" -c "$ROOT/src/$src" -o "$obj"
    fi
    OBJS+=("$obj")
done

echo "AS site_blob.S"
if [ "$TOOLCHAIN_MODE" = "clang" ]; then
    "$CC_BIN" -target x86_64-linux-musl -I"$ROOT/build" -c "$ROOT/src/site_blob.S" -o "$OBJ/site_blob.o"
else
    "$ZIG_BIN" cc -target x86_64-linux-musl -I"$ROOT/build" -c "$ROOT/src/site_blob.S" -o "$OBJ/site_blob.o"
fi
OBJS+=("$OBJ/site_blob.o")

OUT="$ROOT/build/WebKitAutoLoader.elf"
echo "LD $OUT"
LINK_ARGS=(-m elf_x86_64 -pie -T "$SDK/ldscripts/elf_x86_64.x"
    --eh-frame-hdr -z max-page-size=0x4000)
if [ "$TOOLCHAIN_MODE" = "zig" ]; then
    LINK_ARGS+=(-mllvm -emulated-tls)
fi
LINK_ARGS+=(-s -o "$OUT"
    "$ROOT/tools/crt1-14xx.o"
    "$SDK/target/lib/crti.o" "$SDK/target/lib/crtbegin.o"
    "${OBJS[@]}"
    -L "$SDK/target/lib"
    -lSceSystemService -lSceUserService -lSceNet
    -lc -lSceLibcInternal -lkernel_web
    "$SDK/target/lib/crtend.o" "$SDK/target/lib/crtn.o"
    --hash-style=gnu)

if [ "$TOOLCHAIN_MODE" = "clang" ]; then
    "$LD_BIN" "${LINK_ARGS[@]}"
else
    "$ZIG_BIN" ld.lld "${LINK_ARGS[@]}"
fi
ls -l "$OUT"
