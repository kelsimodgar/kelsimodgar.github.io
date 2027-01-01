#!/usr/bin/env python3
"""Unit tests for scripts/patch_fw_1423.py."""

from __future__ import annotations

import struct
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import patch_fw_1423  # noqa: E402


def _build_v050_switch_tail(
    prefix_len: int = 32,
    second_imm_bytes: bytes = b"\x22\x14",
    target_rel_from_end: int = 40,
    default_rel_from_end: int = 96,
) -> tuple[bytearray, int, int, int]:
    """Construct an ELF-like buffer containing the SDK v0.50 switch tail."""
    buf = bytearray(b"\x90" * prefix_len)
    start = len(buf)
    target = start + 29 + target_rel_from_end
    default = start + 29 + default_rel_from_end

    # +0: cmp ebx, 0x14200000; je target
    buf += b"\x81\xfb\x00\x00\x20\x14"
    buf += b"\x0f\x84" + struct.pack("<i", target - (start + 12))
    # +12: cmp ebx, 0x14220000 (or 0x14230000); je target
    buf += b"\x81\xfb\x00\x00" + second_imm_bytes
    buf += b"\x0f\x84" + struct.pack("<i", target - (start + 24))
    # +24: jmp default
    buf += b"\xe9" + struct.pack("<i", default - (start + 29))
    buf += b"\xcc" * 128
    return buf, start, target, default


class PatchFw1423Tests(unittest.TestCase):
    def test_patches_v050_tail_and_preserves_jump_targets(self) -> None:
        buf, start, target, default = _build_v050_switch_tail()
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "test.elf"
            elf.write_bytes(buf)

            patched, already, native = patch_fw_1423.patch_file(elf)
            self.assertEqual((patched, already, native), (1, 0, False))

            out = elf.read_bytes()
            self.assertEqual(len(out), len(buf))
            window = out[start : start + 29]
            self.assertTrue(window.startswith(patch_fw_1423.NEW_SIG))
            self.assertEqual(window[12:14], b"\x0f\x84")
            je_rel = struct.unpack_from("<i", window, 14)[0]
            self.assertEqual(start + 18 + je_rel, target)
            self.assertEqual(window[18], 0xE9)
            jmp_rel = struct.unpack_from("<i", window, 19)[0]
            self.assertEqual(start + 23 + jmp_rel, default)
            self.assertEqual(window[23:], b"\x90" * 6)

            # Second pass must be strictly idempotent.
            patched2, already2, native2 = patch_fw_1423.patch_file(elf)
            self.assertEqual((patched2, already2, native2), (0, 1, False))
            self.assertEqual(elf.read_bytes(), out)

    def test_converts_legacy_1423_patched_tail(self) -> None:
        buf, start, _, _ = _build_v050_switch_tail(second_imm_bytes=b"\x23\x14")
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "legacy1423.elf"
            elf.write_bytes(buf)
            patched, already, native = patch_fw_1423.patch_file(elf)
            self.assertEqual((patched, already, native), (1, 0, False))
            self.assertIn(patch_fw_1423.NEW_SIG, elf.read_bytes()[start : start + 29])

    def test_mask_matches_all_14xx_and_rejects_other_firmware(self) -> None:
        # The patched tail replaces the 14.20/14.22 arm of the SDK CRT switch
        # (14.00 and 14.10 already have earlier explicit case arms in SDK v0.50).
        mask = 0xFF000000
        tail_matched = [
            0x14000000,
            0x14010000,
            0x14100000,
            0x14200000,
            0x14220000,
            0x14230000,
            0x14400000,
            0x14420000,
            0x14500000,
            0x14FF0000,
        ]
        for fw in tail_matched:
            self.assertEqual(fw & mask, 0x14000000, f"failed for {hex(fw)}")

        tail_rejected = [
            0x10000000,
            0x13000000,
            0x13600000,
            0x13FF0000,
            0x15000000,
            0x15010000,
            0x20000000,
        ]
        for fw in tail_rejected:
            self.assertNotEqual(fw & mask, 0x14000000, f"unexpected match {hex(fw)}")

    def test_patches_early_14xx_guard_so_1401_to_140f_fall_through(self) -> None:
        buf = bytearray(b"\x90" * 8)
        start = len(buf)
        buf += patch_fw_1423.CMP_140_RANGE
        buf += b"\x00" * 16
        buf += patch_fw_1423.NEW_SIG
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "guard.elf"
            elf.write_bytes(buf)
            patched, already, native = patch_fw_1423.patch_file(elf)
            self.assertEqual((patched, already, native), (1, 1, False))
            out = elf.read_bytes()
            self.assertEqual(
                out[start : start + len(patch_fw_1423.CMP_140_RANGE_FIXED)],
                patch_fw_1423.CMP_140_RANGE_FIXED,
            )
            patched2, already2, native2 = patch_fw_1423.patch_file(elf)
            self.assertEqual((patched2, already2, native2), (0, 1, False))

        # After the patch, only 14.00 and older take the old 14.00-only branch.
        limit = int.from_bytes(patch_fw_1423.CMP_140_RANGE_FIXED[2:6], "little")
        self.assertEqual(limit, 0x14000000)
        for fw in (0x13600000, 0x14000000):
            self.assertLessEqual(fw, limit)
        for fw in (0x14010000, 0x14020000, 0x14090000, 0x140F0000, 0x14100000):
            self.assertGreater(fw, limit)

    def test_upgrades_old_masked_tail_to_all_14xx(self) -> None:
        buf = bytearray(b"\x90" * 16)
        start = len(buf)
        buf += patch_fw_1423.OLD_SIG
        buf += b"\x0f\x84" + struct.pack("<i", 0)
        buf += b"\xe9" + struct.pack("<i", 0)
        buf += b"\x90" * 6
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "oldmask.elf"
            elf.write_bytes(buf)
            patched, already, native = patch_fw_1423.patch_file(elf)
            self.assertEqual((patched, already, native), (1, 0, False))
            out = elf.read_bytes()
            self.assertEqual(len(out), len(buf))
            self.assertIn(patch_fw_1423.NEW_SIG, out[start : start + 29])
            self.assertNotIn(patch_fw_1423.OLD_SIG, out)
            # Second pass must be strictly idempotent.
            patched2, already2, native2 = patch_fw_1423.patch_file(elf)
            self.assertEqual((patched2, already2, native2), (0, 1, False))
            self.assertEqual(elf.read_bytes(), out)

    def test_accepts_native_sdk_switch_without_modification(self) -> None:
        for le32 in (
            patch_fw_1423.LE32_1423,
            patch_fw_1423.LE32_1440,
            patch_fw_1423.LE32_1442,
        ):
            # cmp eax, imm32; je rel32
            data = b"\x00" * 16 + b"\x3d" + le32 + b"\x0f\x84\x10\x00\x00\x00"
            with tempfile.TemporaryDirectory() as tmp:
                elf = Path(tmp) / "native.elf"
                elf.write_bytes(data)
                patched, already, native = patch_fw_1423.patch_file(elf)
                self.assertEqual((patched, already, native), (0, 0, True))
                self.assertEqual(elf.read_bytes(), data)

    def test_rejects_mismatched_targets_and_missing_pattern(self) -> None:
        buf, start, _, _ = _build_v050_switch_tail()
        # Break target2 so it no longer equals target1.
        struct.pack_into("<i", buf, start + 20, 999)
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "bad.elf"
            elf.write_bytes(buf)
            with self.assertRaises(ValueError):
                patch_fw_1423.patch_file(elf)
            self.assertEqual(elf.read_bytes(), buf)

    def test_cli_exit_codes(self) -> None:
        self.assertEqual(patch_fw_1423.main(["patch_fw_1423.py"]), 2)
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist.elf"
            self.assertEqual(patch_fw_1423.main(["patch_fw_1423.py", str(missing)]), 1)

            buf, _, _, _ = _build_v050_switch_tail()
            elf = Path(tmp) / "ok.elf"
            elf.write_bytes(buf)
            self.assertEqual(patch_fw_1423.main(["patch_fw_1423.py", str(elf)]), 0)


if __name__ == "__main__":
    unittest.main()
