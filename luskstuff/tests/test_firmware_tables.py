#!/usr/bin/env python3
"""Static invariant checks across firmware tables, offsets, and build files."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FW_14XX = ["14_00", "14_10", "14_20", "14_22", "14_23", "14_40", "14_42"]
FW_14XX_HEX = [0x1400, 0x1410, 0x1420, 0x1422, 0x1423, 0x1440, 0x1442]

# Tracked pre-existing duplicates outside 14.xx so new regressions fail CI
# immediately without silently masking legacy baseline notes.
KNOWN_LEGACY_SHELLCORE_DUPS = {
    "11_40.h::shellcore_patches_1140_retail": {0x7620B8},
}


def _strip_line_comments(text: str) -> str:
    return re.sub(r"//.*", "", text)


def _parse_offset_table(path: Path) -> tuple[dict[str, int], list[str]]:
    """Parse DEF(name, expr) entries in an offsets header."""
    defs: dict[str, int] = {}
    dups: list[str] = []
    clean = _strip_line_comments(path.read_text(encoding="utf-8"))
    for match in re.finditer(r"DEF\((\w+),\s*([^)]+)\)", clean):
        name, expr = match.group(1), match.group(2).strip()
        if name in defs:
            dups.append(name)
        defs[name] = int(eval(expr, {"__builtins__": {}}, defs))
    return defs, dups


def _parse_c_string_literal_bytes(raw: str) -> bytes:
    """Decode C string escape sequences to raw bytes."""
    out = bytearray()
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch != "\\":
            out.append(ord(ch))
            i += 1
            continue
        i += 1
        esc = raw[i]
        if esc == "x":
            hex_digits = ""
            j = i + 1
            while j < len(raw) and len(hex_digits) < 2 and raw[j] in "0123456789abcdefABCDEF":
                hex_digits += raw[j]
                j += 1
            if not hex_digits:
                raise ValueError(f"invalid hex escape in {raw!r}")
            out.append(int(hex_digits, 16))
            i = j
        elif esc in "01234567":
            oct_digits = esc
            j = i + 1
            while j < len(raw) and len(oct_digits) < 3 and raw[j] in "01234567":
                oct_digits += raw[j]
                j += 1
            out.append(int(oct_digits, 8))
            i = j
        else:
            simple = {
                "n": 10,
                "r": 13,
                "t": 9,
                "\\": 92,
                '"': 34,
                "'": 39,
                "a": 7,
                "b": 8,
                "f": 12,
                "v": 11,
            }
            out.append(simple.get(esc, ord(esc)))
            i += 1
    return bytes(out)


class FirmwareTablesTests(unittest.TestCase):
    def test_offsets_c_includes_and_switch_match_headers(self) -> None:
        offsets_c = (REPO_ROOT / "src/core/offsets.c").read_text(encoding="utf-8")
        included = set(re.findall(r'#include\s+"offsets/(\d+_\d+\.h)"', offsets_c))
        cases = {
            f"{int(fw, 16) >> 8:x}_{int(fw, 16) & 0xff:02x}.h"
            for fw in re.findall(r"case\s+0x([0-9a-fA-F]+):\s*set_offsets_", offsets_c)
        }
        on_disk = {p.name for p in (REPO_ROOT / "src/core/offsets").glob("*_*.h")}
        self.assertEqual(included, on_disk)
        self.assertEqual(cases, on_disk)

    def test_all_offset_headers_define_required_symbols(self) -> None:
        offset_list = re.sub(
            r"//.*",
            "",
            (REPO_ROOT / "src/core/offsets/offset_list.txt").read_text(encoding="utf-8"),
        )
        required = set(re.findall(r"(?:KDATA|ABSOLUTE)_OFFSET\((\w+)\)", offset_list))
        for p in sorted((REPO_ROOT / "src/core/offsets").glob("*_*.h")):
            defs, dups = _parse_offset_table(p)
            missing = sorted(required - set(defs.keys()))
            self.assertEqual(missing, [], f"{p.name} missing required symbols: {missing}")
            self.assertEqual(dups, [], f"{p.name} unexpected duplicate DEFs: {dups}")

    def test_14xx_authmgr_p3_and_core_deltas_match_fself_layout_guard(self) -> None:
        tables = {fw: _parse_offset_table(REPO_ROOT / f"src/core/offsets/{fw}.h")[0] for fw in FW_14XX}

        # Exact deltas enforced at runtime by fself_p3_layout_ok() in src/uelf/fself.c
        expected_p3_deltas = {
            "sceSblServiceMailbox_lr_sceSblAuthMgrSmFinalize": -0x78,
            "sceSblServiceMailbox_lr_verifyHeader": 0x31C,
            "sceSblServiceMailbox_lr_loadSelfSegment": 0x697,
            "sceSblServiceMailbox_lr_decryptSelfBlock": 0xC12,
            "sceSblServiceMailbox_lr_decryptMultipleSelfBlocks": 0x13CE,
            "decryptSelfBlock_epilogue": 0x89C,
        }
        for fw, defs in tables.items():
            base = defs["sceSblAuthMgrSmIsLoadable2"]
            for sym, delta in expected_p3_deltas.items():
                self.assertEqual(
                    defs[sym] - base,
                    delta,
                    f"{fw}: {sym} - sceSblAuthMgrSmIsLoadable2 = {hex(defs[sym] - base)}, expected {hex(delta)}",
                )

        # Shared FPKG and syscall deltas across all 14.00-14.42 kernels
        expected_pfs_deltas = {
            "sceSblServiceMailbox_lr_verifySuperBlock": 0x136C,
            "sceSblServiceMailbox_lr_sceSblPfsClearKey_1": 0xCEE,
            "sceSblServiceMailbox_lr_sceSblPfsClearKey_2": 0xD53,
            "fpkg_pfs_clear_key_missing": 0xBC1,
            "sceSblServiceMailbox_lr_verifyImage": -0x8DC,
            "fpkg_pfs_verify_image_no_key_success": -0x581,
        }
        for fw, defs in tables.items():
            pfs_base = defs["sceSblPfsSetKeys"]
            for sym, delta in expected_pfs_deltas.items():
                self.assertEqual(
                    defs[sym] - pfs_base,
                    delta,
                    f"{fw}: {sym} - sceSblPfsSetKeys mismatch",
                )
            self.assertEqual(defs["syscall_after"] - defs["syscall_before"], 0x22, fw)
            self.assertEqual(
                defs["sceSblServiceCryptAsync_deref_singleton"] - defs["sceSblServiceCryptAsync"],
                0x3A,
                fw,
            )

    def test_fpkg_firmware_profile_header_sorted_and_consistent(self) -> None:
        policy_txt = (REPO_ROOT / "include/fpkg-firmware-policy.h").read_text(encoding="utf-8")
        max_fw = int(re.search(r"KSTUFF_FPKG_MAX_FIRMWARE\s+0x([0-9a-fA-F]+)U", policy_txt).group(1), 16)
        self.assertEqual(max_fw, 0x14FF)

        prof_txt = (REPO_ROOT / "include/fpkg-firmware-profile.h").read_text(encoding="utf-8")
        m_arr = re.search(r"fpkg_firmware_profiles\[\]\s*=\s*\{(.*?)\};", prof_txt, re.S)
        self.assertIsNotNone(m_arr)
        entries = re.findall(r"\{(.*?)\}", m_arr.group(1), re.S)
        seen_fws: list[int] = []

        has_cleanup_resume = "cleanup_resume" in prof_txt
        for entry in entries:
            fw = int(re.search(r"0x([0-9a-fA-F]+)U", entry).group(1), 16)
            seen_fws.append(fw)
            self.assertLessEqual(fw, max_fw)
            u64s = [int(x, 16) for x in re.findall(r"UINT64_C\((0x[0-9a-fA-F]+)\)", entry)]
            if has_cleanup_resume:
                self.assertIn(len(u64s), (7, 8), f"expected 7 or 8 UINT64_C values for {hex(fw)}")
            else:
                self.assertEqual(len(u64s), 7, f"expected 7 UINT64_C values for {hex(fw)}")
            text_base, data_base, _, _, _, worker, mailbox = u64s[:7]
            if len(u64s) == 8:
                cleanup_resume = u64s[7]
                self.assertGreaterEqual(cleanup_resume, text_base, hex(fw))
                self.assertLess(cleanup_resume, text_base + 0x2000000, hex(fw))
                self.assertLess(abs(cleanup_resume - worker), 0x10000, hex(fw))
                self.assertGreater(abs(cleanup_resume - mailbox), 0x10000, hex(fw))

            fw_key = f"{fw >> 8:x}_{fw & 0xff:02x}"
            defs, _ = _parse_offset_table(REPO_ROOT / f"src/core/offsets/{fw_key}.h")
            self.assertEqual(mailbox - data_base, defs["sceSblServiceMailbox"], fw_key)

        self.assertEqual(seen_fws, sorted(seen_fws), "fpkg_firmware_profiles must be sorted for binary search")
        self.assertEqual(seen_fws, FW_14XX_HEX)

    def test_other_14xx_builds_use_the_shared_fallback_profile(self) -> None:
        policy_txt = (REPO_ROOT / "include/fpkg-firmware-policy.h").read_text(encoding="utf-8")
        thresholds = [int(x, 16) for x in re.findall(r"firmware >= 0x([0-9a-fA-F]+)U", policy_txt)]
        self.assertEqual(thresholds, [0x1442, 0x1440, 0x1423, 0x1422, 0x1420, 0x1410])
        self.assertIn("firmware < 0x1400U || firmware > 0x14FFU", policy_txt)
        self.assertIn("return 0x1400U;", policy_txt)
        for rel in (
            "include/fpkg-firmware-profile.h",
            "src/core/offsets.c",
            "src/core/core_main.c",
            "src/fpkg/fpkg_patch.c",
            "src/fpkg/fpkg_msgbuf_profile.c",
        ):
            self.assertIn(
                "kstuff_fw_14xx_profile",
                (REPO_ROOT / rel).read_text(encoding="utf-8"),
                rel,
            )
        for rel in ("src/uelf/fself.c", "src/uelf/syscall_fixes.c", "src/ldr/shellui_patch.c"):
            self.assertNotIn("0x1442", (REPO_ROOT / rel).read_text(encoding="utf-8"), rel)

    def test_a53_fpkg_and_msgbuf_profiles_invariants(self) -> None:
        fpkg_inc = (REPO_ROOT / "src/fpkg/fpkg_profiles.inc").read_text(encoding="utf-8")
        fws = [int(x, 16) for x in re.findall(r"\.firmware\s*=\s*(0x[0-9a-fA-F]+)U", fpkg_inc)]
        self.assertEqual(fws, [fw << 16 for fw in FW_14XX_HEX])

        # fpkg_alias_worker.S requires every patched VA to satisfy 1 <= (va >> 24) < 16
        # and to be 4-byte aligned ARM64 instructions inside the mapped IO or DEV range.
        profile_blocks = re.findall(r"\{\s*\.firmware\s*=.*?\n\s*\},", fpkg_inc, re.S)
        self.assertEqual(len(profile_blocks), len(FW_14XX_HEX))
        for block in profile_blocks:
            io_base = int(re.search(r"\.io_mapped_base\s*=\s*(0x[0-9a-fA-F]+)ULL", block).group(1), 16)
            io_size = int(re.search(r"\.io_mapped_size\s*=\s*(0x[0-9a-fA-F]+)ULL", block).group(1), 16)
            dev_base = int(re.search(r"\.dev_mapped_base\s*=\s*(0x[0-9a-fA-F]+)ULL", block).group(1), 16)
            dev_size = int(re.search(r"\.dev_mapped_size\s*=\s*(0x[0-9a-fA-F]+)ULL", block).group(1), 16)

            for field_match in re.finditer(r"(\.[a-z0-9_]+)\s*=\s*(.*?)(?=,\s*\.[a-z0-9_]+\s*=|\n\s*\},)", block, re.S):
                field_name, rhs = field_match.group(1), field_match.group(2)
                if not (field_name.endswith("_va") or field_name == ".call_va" or field_name == ".aes_site_va"):
                    continue
                for va_str in re.findall(r"0x[0-9a-fA-F]+", rhs):
                    va = int(va_str, 16)
                    self.assertEqual(va & 3, 0, f"unaligned A53 VA {hex(va)} in {field_name}")
                    self.assertGreaterEqual(va >> 24, 1, f"VA out of alias worker range: {hex(va)} in {field_name}")
                    self.assertLess(va >> 24, 16, f"VA out of alias worker range: {hex(va)} in {field_name}")
                    in_io = io_base <= va < io_base + io_size
                    in_dev = dev_base <= va < dev_base + dev_size
                    self.assertTrue(in_io or in_dev, f"A53 VA {hex(va)} ({field_name}) outside IO/DEV mappings")

        # Validate target index mapping
        targets = re.findall(r"\{\s*(0x[0-9a-fA-F]+)U,\s*FPKG_TARGET_RETAIL,\s*(\d+)U\s*\}", fpkg_inc)
        self.assertEqual(len(targets), len(FW_14XX_HEX))
        for idx, (fw_str, prof_idx) in enumerate(targets):
            self.assertEqual(int(fw_str, 16), FW_14XX_HEX[idx] << 16)
            self.assertEqual(int(prof_idx), idx)

        msgbuf_inc = (REPO_ROOT / "src/fpkg/fpkg_msgbuf_profiles.inc").read_text(encoding="utf-8")
        msg_fws = [
            int(x, 16)
            for x in re.findall(r"FPKG_MSGBUF_ENTRY\((0x[0-9a-fA-F]+)U", msgbuf_inc)
        ]
        self.assertEqual(msg_fws, [fw << 16 for fw in FW_14XX_HEX])

    def test_shellcore_patch_lengths_and_no_overlaps(self) -> None:
        patch_dir = REPO_ROOT / "src/core/shellcore_patches"
        for fw in FW_14XX:
            self.assertTrue((patch_dir / f"{fw}.h").is_file(), f"missing {fw}.h")

        for p in sorted(patch_dir.glob("*.h")):
            txt = p.read_text(encoding="utf-8")
            arrays = re.findall(
                r"static\s+struct\s+shellcore_patch\s+(\w+)\[\]\s*=\s*\{(.*?)\};",
                txt,
                re.S,
            )
            self.assertTrue(arrays, f"{p.name} has no patch arrays")
            for name, body in arrays:
                # Strip C line comments so commented-out entries are ignored.
                clean = re.sub(r"//.*", "", body)
                entries = re.findall(
                    r'\{\s*(0x[0-9a-fA-F]+)\s*,\s*"((?:\\.|[^"])*)"\s*,\s*(\d+)',
                    clean,
                )
                seen: dict[int, int] = {}
                dups: set[int] = set()
                for off_str, raw_bytes, len_str in entries:
                    off = int(off_str, 16)
                    decl_len = int(len_str)
                    actual = _parse_c_string_literal_bytes(raw_bytes)
                    self.assertEqual(
                        len(actual),
                        decl_len,
                        f"{p.name}::{name} @ {off_str}: literal has {len(actual)} bytes, declared {decl_len}",
                    )
                    if off in seen:
                        dups.add(off)
                    seen[off] = decl_len
                expected_dups = KNOWN_LEGACY_SHELLCORE_DUPS.get(f"{p.name}::{name}", set())
                self.assertEqual(
                    dups,
                    expected_dups,
                    f"{p.name}::{name} unexpected duplicate offsets: {[hex(x) for x in dups]}",
                )
                if not expected_dups:
                    sorted_e = sorted(seen.items())
                    for i in range(len(sorted_e) - 1):
                        a_off, a_len = sorted_e[i]
                        b_off, _ = sorted_e[i + 1]
                        self.assertLessEqual(
                            a_off + a_len,
                            b_off,
                            f"{p.name}::{name}: overlapping patches at {hex(a_off)}+{a_len} > {hex(b_off)}",
                        )

    def test_makefile_and_alias_worker_constants_align(self) -> None:
        makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn("KSTUFF_KELF_NO_TF ?= 1", makefile)
        self.assertIn("KSTUFF_FPKG_P2 ?= 1", makefile)
        self.assertIn("KSTUFF_FSELF_P3 ?= 1", makefile)
        self.assertIn("KSTUFF_FSELF_P3_NOXO ?= 1", makefile)
        m_size = re.search(r"wc -c < \$@\) -eq (\d+)", makefile)
        self.assertIsNotNone(m_size)
        worker_bytes = int(m_size.group(1))
        self.assertEqual(worker_bytes, 0x3B8)

        backend = (REPO_ROOT / "src/fpkg/fpkg_msgbuf_backend.c").read_text(encoding="utf-8")
        blob_size = int(re.search(r"#define\s+ALIAS_1423_BLOB_SIZE\s+0x([0-9a-fA-F]+)U", backend).group(1), 16)
        self.assertEqual(blob_size, worker_bytes)

    def test_p2_cleanup_poison_and_scope_layout_invariants(self) -> None:
        shared = (REPO_ROOT / "src/uelf/shared_area.h").read_text(encoding="utf-8")
        poison = int(re.search(r"#define\s+KSTUFF_CLEANUP_MTX_POISON\s+0x([0-9a-fA-F]+)ull", shared).group(1), 16)
        shift = int(re.search(r"#define\s+KSTUFF_CLEANUP_MTX_POISON_SLOT_SHIFT\s+(\d+)", shared).group(1))
        scopes = int(re.search(r"SHARED_FPKG_SCOPE_SLOTS\s*=\s*(\d+)", shared).group(1))
        slot_mask = 0x7 << shift
        self.assertEqual(poison & 0x7, 0)
        self.assertEqual(poison & slot_mask, 0)
        self.assertEqual(slot_mask & 0x7, 0)
        self.assertLessEqual(scopes, 8)
        self.assertIn("SHARED_FPKG_SCOPE_SLOTS * 7 * sizeof(uint64_t)", shared)

        uelf_main = (REPO_ROOT / "src/uelf/main.c").read_text(encoding="utf-8")
        self.assertIn("(regs[i] & ~KSTUFF_CLEANUP_MTX_POISON_SLOT_MASK) == KSTUFF_CLEANUP_MTX_POISON", uelf_main)

        fpkg_c = (REPO_ROOT / "src/uelf/fpkg.c").read_text(encoding="utf-8")
        self.assertIn("while((old & ~0x7ull) == poison)", fpkg_c)
        self.assertIn("fpkg_p2_rearm_cleanup();", fpkg_c)
        self.assertIn("fpkg_p2_arm_cleanup_ctx(scope, ctx, td, 1);", fpkg_c)


if __name__ == "__main__":
    unittest.main()
