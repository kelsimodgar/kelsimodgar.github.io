#!/usr/bin/env python3
"""Build luskstuff.elf on Windows without GitHub or a Linux VM.

This script uses the local toolchain in
    %LOCALAPPDATA%\\kstuff-fr-build\\toolchain
and writes the new payload directly into this project folder and dist/.
It also copies the ELF and its SHA-256 file to Desktop and Downloads.
It calls clang.exe, nasm.exe and the PS5 linker wrapper directly; no bash or
make is needed.

Exit codes: 0 = build and copies OK, 1 = build failed,
2 = build OK but a Desktop/Downloads copy failed.
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD_ROOT = Path(os.environ.get("KSTUFF_BUILD_ROOT", Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "kstuff-fr-build"))
TOOLCHAIN = Path(os.environ.get("KSTUFF_TOOLCHAIN", BUILD_ROOT / "toolchain"))
STAGE = BUILD_ROOT / "stage"
WORK = BUILD_ROOT / "work"

LLVM_BIN = TOOLCHAIN / "llvm" / "bin"
CLANG_RESOURCE_INC = TOOLCHAIN / "llvm" / "lib" / "clang" / "18" / "include"
SDK = TOOLCHAIN / "sdk" / "ps5-payload-sdk"
NASM = TOOLCHAIN / "nasm" / "nasm.exe"
SQLITE_SRC = TOOLCHAIN / "sqlite" / "sqlite3.c"
SQLITE_HDR = TOOLCHAIN / "sqlite" / "sqlite3.h"
MODULE = ROOT / "module"
BEARSSL = MODULE / "BearSSL"
ISA_L = MODULE / "isa-l_crypto"

CLANG = LLVM_BIN / "clang.exe"
LLD = LLVM_BIN / "ld.lld.exe"
LLVM_AR = LLVM_BIN / "llvm-ar.exe"
LLVM_OBJCOPY = LLVM_BIN / "llvm-objcopy.exe"
LLVM_STRIP = LLVM_BIN / "llvm-strip.exe"
LLVM_NM = LLVM_BIN / "llvm-nm.exe"
PROSPERO_LLD = SDK / "win" / "prospero-lld.exe"

DEFINES = [
    "-DKSTUFF_OBS=0",
    "-DFPKG_RESUME_TIMEOUT_US=60000000",
    "-DKSTUFF_RIK_PROBE=0",
    "-DKSTUFF_DIAG_SLOW=0",
    "-DKSTUFF_KELF_NO_TF=1",
    "-DKSTUFF_FPKG_P2=1",
    "-DKSTUFF_FSELF_P3=1",
    "-DKSTUFF_FSELF_P3_DENY=0",
    "-DKSTUFF_FSELF_P3_NOXO=1",
    "-DKSTUFF_KLOGK=1",
    "-DKSTUFF_P3_FILE_LOG=0",
    "-DKSTUFF_DIAG_SKIP_SHELLCORE=0",
    "-DKSTUFF_DIAG_TEXTDUMP=0",
    "-DKSTUFF_DIAG_MARKERS=0",
    "-DKSTUFF_DIAG_RETAIL_PROBE=0",
    "-Dklog_printf=fpkglog_printf",
]


def log(message: str) -> None:
    print(f"[local_build] {message}", flush=True)


def copy_file(src: Path, dest: Path, label: str) -> bool:
    try:
        if dest.exists() and dest.resolve() == src.resolve():
            log(f"Already in place: {dest}")
            return True
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        return True
    except OSError as exc:
        print(
            f"[local_build] ERROR: {label} copy failed: {src} -> {dest}: {exc}",
            flush=True,
        )
        return False


def make_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(SDK / "win"), str(LLVM_BIN), env.get("PATH", "")])
    env["PS5_PAYLOAD_SDK"] = str(SDK)
    return env


ENV = make_env()


def run(cmd: list[object], cwd: Path | None = None, label: str | None = None) -> str:
    args = [str(c) for c in cmd]
    res = subprocess.run(
        args,
        cwd=str(cwd) if cwd is not None else None,
        env=ENV,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    if res.returncode != 0:
        print(f"[local_build] FAILED: {label or Path(args[0]).name} (exit {res.returncode})", flush=True)
        print("[local_build] command: " + subprocess.list2cmdline(args), flush=True)
        if res.stdout:
            print(res.stdout, flush=True)
        raise SystemExit(1)
    return res.stdout


def check_toolchain() -> None:
    missing = [
        p for p in (CLANG, LLD, LLVM_AR, LLVM_NM, LLVM_OBJCOPY, LLVM_STRIP, PROSPERO_LLD, NASM, SQLITE_SRC, SQLITE_HDR)
        if not p.exists()
    ]
    if not (SDK / "target" / "lib" / "crt1.o").exists():
        missing.append(SDK / "target" / "lib" / "crt1.o")
    if not (CLANG_RESOURCE_INC / "stdarg.h").exists():
        missing.append(CLANG_RESOURCE_INC)
    if missing:
        for p in missing:
            print(f"[local_build] missing toolchain file: {p}", flush=True)
        print("[local_build] reinstall the local toolchain under " + str(TOOLCHAIN), flush=True)
        raise SystemExit(1)


def sync_sources() -> None:
    if STAGE.exists():
        for name in ("src", "include", "build"):
            p = STAGE / name
            if p.exists():
                shutil.rmtree(p)
    STAGE.mkdir(parents=True, exist_ok=True)
    generated = {"structs.inc", "kelf", "uelf", "uelf.bin", "fpkg_mount.bin", "fpkg_resume.bin"}

    def ignore(directory: str, names: list[str]) -> set[str]:
        skip: set[str] = set()
        for name in names:
            full = os.path.join(directory, name)
            if name.endswith((".o", ".d")):
                skip.add(name)
            elif name in generated and not os.path.isdir(full):
                skip.add(name)
        return skip

    shutil.copytree(ROOT / "src", STAGE / "src", ignore=ignore)
    shutil.copytree(ROOT / "include", STAGE / "include", ignore=ignore)
    (STAGE / "build" / "fpkg").mkdir(parents=True, exist_ok=True)


def ps5_flags() -> list[str]:
    return [
        "--target=x86_64-sie-ps5",
        "-fvisibility-nodllstorageclass=default",
        "-isysroot", str(SDK),
        "-isystem", str(SDK / "target" / "include"),
        "-fno-stack-protector",
        "-fno-plt",
        "-femulated-tls",
    ]


def host_inc_flags() -> list[str]:
    return [
        "-nostdinc",
        "-isystem", str(SDK / "target" / "include"),
        "-isystem", str(CLANG_RESOURCE_INC),
    ]


def cpp_flags() -> list[str]:
    return [
        f"-I{STAGE / 'include'}",
        f"-I{STAGE / 'src' / 'core'}",
        f"-I{STAGE / 'src' / 'uelf'}",
        f"-I{STAGE / 'src' / 'ldr'}",
        f"-I{STAGE / 'src' / 'fpkg'}",
        "-iquote", str(MODULE),
        *DEFINES,
    ]


def up_to_date(archive: Path, inputs: list[Path]) -> bool:
    if not archive.exists() or archive.stat().st_size == 0:
        return False
    archive_mtime = archive.stat().st_mtime
    for p in inputs:
        if p.stat().st_mtime > archive_mtime:
            return False
    return True


def ensure_sqlite() -> None:
    lib = SDK / "target" / "user" / "homebrew" / "lib" / "libsqlite3.a"
    hdr = SDK / "target" / "include" / "sqlite3.h"
    if lib.exists() and lib.stat().st_size > 0 and hdr.exists():
        log("SQLite 3.46.1 for PS5: already installed in toolchain")
        return
    log("SQLite 3.46.1 for PS5: building once into toolchain")
    WORK.mkdir(parents=True, exist_ok=True)
    obj = WORK / "sqlite3.o"
    run(
        [CLANG, *ps5_flags(), "-O2", "-fPIC", "-DSQLITE_THREADSAFE=1", "-DSQLITE_OMIT_LOAD_EXTENSION", "-c", SQLITE_SRC, "-o", obj],
        cwd=WORK,
        label="sqlite3.c",
    )
    lib.parent.mkdir(parents=True, exist_ok=True)
    if lib.exists():
        lib.unlink()
    run([LLVM_AR, "rcs", lib, obj], cwd=WORK, label="libsqlite3.a")
    shutil.copy2(SQLITE_HDR, hdr)


def compile_c_batch(sources: list[Path], flags: list[str], outdir: Path) -> list[Path]:
    if not sources:
        return []
    outdir.mkdir(parents=True, exist_ok=True)
    names = [s.name for s in sources]
    if len(set(names)) == len(names):
        run([CLANG, *flags, "-c", *sources], cwd=outdir, label=f"compile {outdir.name} ({len(sources)} files)")
        return [outdir / f"{s.stem}.o" for s in sources]
    objects: list[Path] = []
    for i, src in enumerate(sources):
        obj = outdir / f"{i:03d}_{src.stem}.o"
        run([CLANG, *flags, "-c", src, "-o", obj], cwd=outdir, label=src.name)
        objects.append(obj)
    return objects


def build_blobs() -> None:
    log("Building kernel blobs (NASM)")
    stage_src = STAGE / "src"
    shutil.copy2(stage_src / "structs-ps5.inc", stage_src / "structs.inc")
    run(
        [NASM, "-f", "elf64", "-g", "-F", "dwarf", "-DKELF_NO_TF", "kelf.asm", "-o", "kelf.o"],
        cwd=stage_src,
        label="kelf.asm",
    )
    run(
        [LLD, "-m", "elf_x86_64", "-z", "notext", "-shared", "-o", "kelf", "kelf.o"],
        cwd=stage_src,
        label="link kelf",
    )

    objdir = STAGE / "obj" / "core"
    objdir.mkdir(parents=True, exist_ok=True)
    run(
        [NASM, "-f", "elf64", str(stage_src / "r0run.asm"), "-o", str(objdir / "r0run.o")],
        cwd=objdir,
        label="r0run.asm",
    )
    run(
        [NASM, "-f", "elf64", str(stage_src / "uelf" / "crt.asm"), "-o", str(stage_src / "uelf" / "crt.o")],
        cwd=STAGE / "src" / "uelf",
        label="uelf/crt.asm",
    )

    hookdir = stage_src / "core" / "shellcore_hooks"
    run([NASM, "-f", "bin", "-DKSTUFF_OBS=0", "fpkg_mount.asm", "-o", "fpkg_mount.bin"], cwd=hookdir, label="fpkg_mount.bin")
    mount_size = (hookdir / "fpkg_mount.bin").stat().st_size
    if mount_size > 0x4000:
        print(f"[local_build] fpkg_mount.bin is too big: {mount_size} bytes", flush=True)
        raise SystemExit(1)
    run([NASM, "-f", "elf64", "fpkg_mount_blob.asm", "-o", "fpkg_mount_blob.o"], cwd=hookdir, label="fpkg_mount_blob.asm")

    run([NASM, "-f", "bin", "-DFPKG_RESUME_TIMEOUT_US=60000000", "fpkg_resume.asm", "-o", "fpkg_resume.bin"], cwd=hookdir, label="fpkg_resume.bin")
    resume_size = (hookdir / "fpkg_resume.bin").stat().st_size
    if resume_size > 0x4000:
        print(f"[local_build] fpkg_resume.bin is too big: {resume_size} bytes", flush=True)
        raise SystemExit(1)
    run([NASM, "-f", "elf64", "fpkg_resume_blob.asm", "-o", "fpkg_resume_blob.o"], cwd=hookdir, label="fpkg_resume_blob.asm")
    log(f"Blobs ready: fpkg_mount.bin={mount_size} bytes, fpkg_resume.bin={resume_size} bytes")


def build_worker() -> None:
    log("Building AArch64 FPKG alias worker")
    fpkg_dir = STAGE / "build" / "fpkg"
    fpkg_dir.mkdir(parents=True, exist_ok=True)
    worker = STAGE / "src" / "fpkg" / "fpkg_alias_worker.S"
    obj = fpkg_dir / "fpkg_alias_worker.o"
    elf = fpkg_dir / "fpkg_alias_worker.elf"
    binf = fpkg_dir / "fpkg_alias_worker.bin"
    run(
        [CLANG, "--target=aarch64-none-elf", "-x", "assembler-with-cpp", f"-I{STAGE / 'src' / 'fpkg'}", "-c", worker, "-o", obj],
        cwd=STAGE,
        label="fpkg_alias_worker.S",
    )
    run(
        [
            LLD, "-m", "aarch64linux", "-e", "fpkg_write_blob_start",
            "-Ttext=0", "--image-base=0", "-o", elf, obj,
        ],
        cwd=STAGE,
        label="link fpkg_alias_worker",
    )
    run([LLVM_OBJCOPY, "-O", "binary", "--only-section=.text", elf, binf], cwd=STAGE, label="objcopy fpkg_alias_worker")
    size = binf.stat().st_size
    if size != 952:
        print(f"[local_build] fpkg_alias_worker.bin must be 952 bytes, got {size}", flush=True)
        raise SystemExit(1)
    log(f"FPKG alias worker ready: {size} bytes")


def build_bearssl() -> None:
    archive = STAGE / "obj" / "bearssl" / "libbearssl.a"
    sources = sorted((BEARSSL / "src").rglob("*.c"))
    if not sources:
        print("[local_build] module/BearSSL is missing; cannot build UELF", flush=True)
        raise SystemExit(1)
    inputs = [Path(__file__), MODULE / "overrides.h"]
    inputs += list((BEARSSL / "src").rglob("*.[ch]"))
    inputs += list((BEARSSL / "inc").rglob("*.h"))
    if up_to_date(archive, inputs):
        log("BearSSL: cached archive is up to date")
        return
    log(f"BearSSL: compiling {len(sources)} files with clang (one-time, cached)")
    objdir = archive.parent
    if objdir.exists():
        shutil.rmtree(objdir)
    objdir.mkdir(parents=True, exist_ok=True)
    flags = [
        "--target=x86_64-unknown-linux-gnu",
        "-nostdlib",
        *host_inc_flags(),
        "-O3", "-march=znver2", "-g",
        "-ffreestanding", "-fno-stack-protector", "-ffunction-sections", "-fdata-sections", "-fvisibility=hidden",
        "-include", str(MODULE / "overrides.h"),
        "-W", "-Wall", "-Os", "-fPIC",
        f"-I{BEARSSL / 'src'}",
        f"-I{BEARSSL / 'inc'}",
    ]
    names = [s.name for s in sources]
    if len(set(names)) != len(names):
        print("[local_build] BearSSL has duplicate C file names; cannot flatten objects", flush=True)
        raise SystemExit(1)
    chunk: list[Path] = []
    chunk_len = 0
    chunks: list[list[Path]] = []
    for src in sources:
        length = len(str(src)) + 3
        if chunk and chunk_len + length > 18000:
            chunks.append(chunk)
            chunk = []
            chunk_len = 0
        chunk.append(src)
        chunk_len += length
    if chunk:
        chunks.append(chunk)
    for i, chunk in enumerate(chunks, 1):
        t0 = time.time()
        run([CLANG, *flags, "-c", *chunk], cwd=objdir, label=f"BearSSL chunk {i}/{len(chunks)}")
        log(f"BearSSL chunk {i}/{len(chunks)} ({len(chunk)} files) done in {time.time() - t0:.0f}s")
    objs = [f"{s.stem}.o" for s in sources]
    if archive.exists():
        archive.unlink()
    run([LLVM_AR, "crs", "libbearssl.a", *objs], cwd=objdir, label="archive libbearssl.a")
    log("BearSSL archive ready")


def build_isal() -> None:
    archive = STAGE / "obj" / "isal" / "isa-l_crypto.a"
    minimal = MODULE / "isa_l_crypto_ps5_minimal.c"
    sha_zen2 = MODULE / "isa_l_crypto_ps5_sha256_zen2.asm"
    asm_sources = [
        (sha_zen2, sha_zen2.stem),
        (ISA_L / "aes" / "keyexp_128.asm", "keyexp_128"),
        (ISA_L / "aes" / "cbc_dec_128_x8_avx.asm", "cbc_dec_128_x8_avx"),
        (ISA_L / "aes" / "XTS_AES_128_enc_expanded_key_avx.asm", "XTS_AES_128_enc_expanded_key_avx"),
        (ISA_L / "aes" / "XTS_AES_128_dec_expanded_key_avx.asm", "XTS_AES_128_dec_expanded_key_avx"),
        (ISA_L / "sha256_mb" / "sha256_ni_x1.asm", "sha256_ni_x1"),
    ]
    inputs = [Path(__file__), minimal, sha_zen2] + [src for src, _ in asm_sources[1:]]
    inputs += list((ISA_L / "include").rglob("*.h"))
    for sub in ("aes", "sha256_mb", "intel-ipsec-mb/lib"):
        p = ISA_L / sub
        if p.exists():
            inputs += [f for f in p.rglob("*") if f.is_file() and f.suffix in (".h", ".inc", ".asm")]
    if up_to_date(archive, inputs):
        log("ISA-L crypto: cached archive is up to date")
        return
    log("ISA-L crypto: compiling native crypto objects")
    objdir = archive.parent
    if objdir.exists():
        shutil.rmtree(objdir)
    objdir.mkdir(parents=True, exist_ok=True)
    run(
        [
            CLANG, "--target=x86_64-unknown-linux-gnu",
            *host_inc_flags(),
            "-O3", "-fPIC", "-ffunction-sections", "-fdata-sections", "-fno-stack-protector",
            "-U_FORTIFY_SOURCE", "-DNO_COMPAT_ISAL_CRYPTO_API_2_24", "-DSAFE_PARAM",
            f"-I{ISA_L / 'include'}",
            "-c", minimal, "-o", objdir / "isa_l_crypto_ps5_minimal.o",
        ],
        cwd=objdir,
        label="isa_l_crypto_ps5_minimal.c",
    )
    isa_inc_flags = [
        f"-I{ISA_L}",
        f"-I{ISA_L / 'include'}",
        f"-I{ISA_L / 'aes'}",
        f"-I{ISA_L / 'sha256_mb'}",
        f"-I{ISA_L / 'intel-ipsec-mb' / 'lib'}",
    ]
    nasm_flags = ["-f", "elf64", "-DSAFE_DATA", *isa_inc_flags]
    for src, stem in asm_sources:
        run([NASM, *nasm_flags, src, "-o", objdir / f"{stem}.o"], cwd=objdir, label=src.name)
    objects = ["isa_l_crypto_ps5_minimal.o"] + [f"{stem}.o" for _, stem in asm_sources]
    if archive.exists():
        archive.unlink()
    run([LLVM_AR, "crs", "isa-l_crypto.a", *objects], cwd=objdir, label="archive isa-l_crypto.a")
    strip_res = subprocess.run(
        [str(LLVM_STRIP), "--strip-debug", "--remove-section=.comment", str(archive)],
        cwd=str(objdir), env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
    )
    if strip_res.returncode != 0:
        log("ISA-L crypto: strip warning: " + (strip_res.stdout or "").strip())
    log("ISA-L crypto archive ready")


def build_uelf() -> None:
    log("Compiling UELF (clang, one link call)")
    stage_src = STAGE / "src"
    archive_bear = STAGE / "obj" / "bearssl" / "libbearssl.a"
    archive_isal = STAGE / "obj" / "isal" / "isa-l_crypto.a"
    uelf_dir = stage_src / "uelf"
    c_sources = sorted(uelf_dir.glob("*.c"))
    out_elf = uelf_dir / "uelf"
    out_bin = uelf_dir / "uelf.bin"
    cmd = [
        CLANG,
        "--target=x86_64-unknown-linux-gnu",
        "-fuse-ld=lld",
        "-Wl,-Bsymbolic",
        "-Wl,-gc-sections",
        "-ffunction-sections", "-fdata-sections",
        "-O3", "-march=znver2", "-mtune=znver2", "-g",
        f"-I{STAGE / 'include'}",
        "-iquote", str(MODULE),
        "-isystem", str(SDK / "target" / "include"),
        "-isystem", str(ISA_L / "include"),
        "-isystem", str(CLANG_RESOURCE_INC),
        "-nostdinc", "-nostdlib",
        "-mgeneral-regs-only",
        "-fno-stack-protector",
        "-fPIE", "-fPIC", "-shared", "-fvisibility=hidden", "-ffreestanding",
        uelf_dir / "crt.o",
        "-DKSTUFF_OBS=0",
        "-DKSTUFF_KELF_NO_TF=1",
        "-DKSTUFF_FPKG_P2=1",
        "-DKSTUFF_FSELF_P3=1",
        "-DKSTUFF_FSELF_P3_DENY=0",
        "-DKSTUFF_FSELF_P3_NOXO=1",
        "-DKSTUFF_KLOGK=1",
        "-DKSTUFF_DIAG_RETAIL_PROBE=0",
        *c_sources,
        archive_bear,
        archive_isal,
        "-o", out_elf,
        "-Wl,-z,max-page-size=4096",
    ]
    run(cmd, cwd=STAGE, label="UELF compile/link")
    nm_out = run([LLVM_NM, out_elf], cwd=STAGE, label="llvm-nm uelf")
    if "__stack_chk_fail" in nm_out:
        print("[local_build] UELF uses the stack protector; this hangs the console. Rebuild UELF with -fno-stack-protector.", flush=True)
        raise SystemExit(1)
    run([LLVM_OBJCOPY, "--strip-all", out_elf, out_bin], cwd=uelf_dir, label="objcopy uelf.bin")
    log(f"UELF ready: {out_bin.stat().st_size} bytes")


def build_program() -> bool:
    log("Compiling PS5 program objects")
    stage_src = STAGE / "src"
    core_sources = sorted((stage_src / "core").rglob("*.c"))
    other_sources = sorted(
        p for p in stage_src.rglob("*.c")
        if p.parent != stage_src / "core"
        and stage_src / "core" not in p.parents
        and p.parent != stage_src / "uelf"
        and stage_src / "uelf" not in p.parents
        and p.name != "blob_embed.c"
    )
    core_flags = [
        *ps5_flags(),
        *cpp_flags(),
        "-Wall", "-Werror", "-Os", "-g0", "-Wno-string-plus-int",
        "-O0", "-fno-stack-protector", "-ffunction-sections", "-fdata-sections",
        "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
        "-Wno-unused-function", "-Wno-unused-variable", "-Wno-parentheses", "-Wno-format", "-Wno-string-plus-int",
    ]
    other_flags = [
        *ps5_flags(),
        *cpp_flags(),
        "-Wall", "-Werror", "-Os", "-g0", "-Wno-string-plus-int",
    ]
    core_objs = compile_c_batch(core_sources, core_flags, STAGE / "obj" / "core")
    other_objs = compile_c_batch(other_sources, other_flags, STAGE / "obj" / "nonc")

    blob_src = stage_src / "blob_embed.c"
    blob_obj = STAGE / "obj" / "nonc" / "blob_embed.o"
    run([CLANG, *other_flags, "-c", blob_src, "-o", blob_obj], cwd=STAGE, label="blob_embed.c")
    other_objs.append(blob_obj)

    end_shim_src = stage_src / "core" / "end_shim.S"
    end_shim_obj = STAGE / "obj" / "core" / "end_shim.o"
    run([CLANG, *ps5_flags(), *cpp_flags(), "-c", end_shim_src, "-o", end_shim_obj], cwd=STAGE, label="end_shim.S")
    core_objs.append(end_shim_obj)

    alias_embed_src = stage_src / "fpkg" / "fpkg_alias_embed.S"
    alias_embed_obj = STAGE / "build" / "fpkg" / "fpkg_alias_embed.o"
    run(
        [CLANG, *ps5_flags(), *cpp_flags(), "-DFPKG_ALIAS_OUT=build/fpkg", "-c", alias_embed_src, "-o", alias_embed_obj],
        cwd=STAGE,
        label="fpkg_alias_embed.S",
    )

    log("Linking luskstuff.elf with prospero-lld")
    WORK.mkdir(parents=True, exist_ok=True)
    out_work = WORK / "luskstuff.elf"
    if out_work.exists():
        out_work.unlink()
    hookdir = stage_src / "core" / "shellcore_hooks"
    core_objdir = STAGE / "obj" / "core"
    link_inputs = [
        *other_objs,
        *core_objs,
        core_objdir / "r0run.o",
        hookdir / "fpkg_mount_blob.o",
        hookdir / "fpkg_resume_blob.o",
        alias_embed_obj,
        SDK / "target" / "lib" / "crt1.o",
        STAGE / "obj" / "bearssl" / "libbearssl.a",
    ]
    cmd = [
        PROSPERO_LLD,
        "-o", out_work,
        *link_inputs,
        f"-L{SDK / 'target' / 'lib'}",
        f"-L{SDK / 'target' / 'user' / 'homebrew' / 'lib'}",
        "--sysroot", SDK,
        "-lc",
        "-lkernel",
        "-lSceSystemService",
        "-lSceUserService",
        "-lsqlite3",
        "-lSceLibcInternal",
        "-lSceNet",
        "--hash-style=gnu",
        "-s",
    ]
    run(cmd, cwd=WORK, label="final link")
    if not out_work.exists() or out_work.stat().st_size == 0:
        print("[local_build] linker did not create a valid ELF", flush=True)
        raise SystemExit(1)

    patch_script = ROOT / "scripts" / "patch_fw_1423.py"
    spec = importlib.util.spec_from_file_location("patch_fw_1423", patch_script)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    patched, already, native = module.patch_file(out_work)
    if patched:
        log(f"Firmware switch patched for all 14.xx: {patched} site(s)")
    elif already:
        log(f"Firmware switch already accepts all 14.xx: {already} site(s)")
    elif native:
        log("Firmware switch: native 14.xx support present")
    else:
        print("[local_build] firmware switch pattern was not found or patched", flush=True)
        raise SystemExit(1)

    verify_single_file_payload(out_work)

    root_elf = ROOT / "luskstuff.elf"
    dist = ROOT / "dist"
    dist_elf = dist / "luskstuff.elf"
    dist_sha = dist / "luskstuff.elf.sha256"
    try:
        dist.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out_work, root_elf)
        shutil.copy2(out_work, dist_elf)
        digest = hashlib.sha256(dist_elf.read_bytes()).hexdigest()
        dist_sha.write_text(f"{digest}  luskstuff.elf\n", encoding="ascii", newline="\n")
    except OSError as exc:
        print(f"[local_build] ERROR: could not write build outputs in {ROOT}: {exc}", flush=True)
        raise SystemExit(1)
    log(f"Built: {root_elf} ({root_elf.stat().st_size} bytes)")
    log(f"Copied: {dist_elf}")
    log(f"SHA-256: {digest}")

    # Desktop and Downloads are convenience copies. A copy error must be loud
    # but must not fail an otherwise completed build. Keep ELF and SHA-256 in
    # the same folder in sync: do not update the hash when the ELF failed.
    extra_ok = True
    for folder in ("Desktop", "Downloads"):
        dest_dir = Path.home() / folder
        if not copy_file(root_elf, dest_dir / "luskstuff.elf", f"{folder} ELF"):
            extra_ok = False
            continue
        if not copy_file(dist_sha, dest_dir / "luskstuff.elf.sha256", f"{folder} SHA-256"):
            extra_ok = False
            continue
        log(f"Copied: {dest_dir / 'luskstuff.elf'} and luskstuff.elf.sha256")
    if not extra_ok:
        print(
            "[local_build] WARNING: the build finished, but a Desktop/Downloads copy failed. "
            "An old copy there may be stale. Fix the error and run the build again.",
            flush=True,
        )
    return extra_ok


def verify_single_file_payload(elf: Path) -> None:
    """Fail if the built ELF does not embed every part needed at run time."""
    data = elf.read_bytes()
    parts = {
        "kernel ELF": STAGE / "src" / "kelf",
        "user ELF": STAGE / "src" / "uelf" / "uelf.bin",
        "ShellCore mount hook": STAGE / "src" / "core" / "shellcore_hooks" / "fpkg_mount.bin",
        "ShellCore resume hook": STAGE / "src" / "core" / "shellcore_hooks" / "fpkg_resume.bin",
        "A53 FPKG worker": STAGE / "build" / "fpkg" / "fpkg_alias_worker.bin",
    }
    missing = []
    for label, path in parts.items():
        try:
            blob = path.read_bytes() if path.exists() else b""
        except OSError:
            blob = b""
        if not blob or blob not in data:
            missing.append(f"{label} ({path.name})")
    if missing:
        print(
            "[local_build] ERROR: luskstuff.elf is not a single-file payload. "
            "Missing inside the ELF: " + ", ".join(missing),
            flush=True,
        )
        raise SystemExit(1)
    log("Single-file check OK: kernel, user, ShellCore hooks and A53 worker are inside luskstuff.elf")


def main() -> int:
    t0 = time.time()
    log(f"Project: {ROOT}")
    log(f"Toolchain: {TOOLCHAIN}")
    check_toolchain()
    log("Step 1/8: sync sources")
    sync_sources()
    log("Step 2/8: SQLite for PS5")
    ensure_sqlite()
    log("Step 3/8: kernel blobs and AArch64 worker")
    build_blobs()
    build_worker()
    log("Step 4/8: BearSSL")
    build_bearssl()
    log("Step 5/8: ISA-L crypto")
    build_isal()
    log("Step 6/8: UELF")
    build_uelf()
    log("Step 7/8: PS5 objects")
    copies_ok = build_program()
    log(f"Done in {time.time() - t0:.0f}s")
    return 0 if copies_ok else 2


if __name__ == "__main__":
    sys.exit(main())
