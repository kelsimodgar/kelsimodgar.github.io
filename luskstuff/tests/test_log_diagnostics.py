#!/usr/bin/env python3
"""Unit tests for scripts/analyze_kstuff_log.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import analyze_kstuff_log  # noqa: E402


class LogDiagnosticsTests(unittest.TestCase):
    def test_splits_multi_boot_sessions_and_detects_preworker_stall(self) -> None:
        sample = [
            "100.000 kstuff-ng: args ok rwpair=3/4 kpipe=ffff1111",
            "100.100 kstuff-ng: DIAG fwver=0x1442; entering CFI/int3-hook setup",
            "105.000 kstuff-ng: DIAG P3 relay start (deny=0 noxo=1 writer=0 klog=0)",
            "105.010 kstuff-ng: fpkg: alias-1423 race writable test L2[0x1C8] -> 0x78000751",
            "115.010 kstuff-ng: fpkg: alias-1423 writable alias verified, race R-X L2[0x1C9]",
            "120.000 kstuff-ng: fpkg: alias-1423 invoke worker via 79200c00/28",
            "121.000 kstuff-ng: fpkg: alias-1423 worker nonce=abcd marker=0xc0de0001 status=0 index=74 verified=74 publications=4",
            "121.001 kstuff-ng: fpkg: FPKG patch installed successfully.",
            "121.002 kstuff-ng: DIAG INSTALL result=0 total_ms=20500",
            "10.000 kstuff-ng: args ok rwpair=3/4 kpipe=ffff2222",
            "10.100 kstuff-ng: DIAG fwver=0x1442; entering CFI/int3-hook setup",
            "11.000 kstuff-ng: fpkg-resume: manager: validation begin",
            "19.000 kstuff-ng: fpkg: alias-1423 race writable test L2[0x1C8] -> 0x78000751",
            "29.500 kstuff-ng: fpkg: alias-1423 writable alias verified, race R-X L2[0x1C9]",
            "45.000 kstuff-ng: DIAG P3 writer hb stage=p2 for_ms=34000 iter=2 klog_busy_ms=0",
        ]
        sessions = analyze_kstuff_log.split_sessions(sample)
        self.assertEqual(len(sessions), 2)

        s1 = analyze_kstuff_log.analyze_session(1, sessions[0])
        self.assertEqual(s1.firmware, "1442")
        self.assertTrue(s1.install_succeeded)
        self.assertEqual(s1.install_total_ms, 20500)
        self.assertEqual(s1.findings, [])

        s2 = analyze_kstuff_log.analyze_session(2, sessions[1])
        self.assertFalse(s2.install_succeeded)
        codes = {f["code"] for f in s2.findings}
        self.assertIn("install_stalled_before_worker", codes)

    def test_detects_resumed_install_stall_and_watchdog_underflow(self) -> None:
        sample = [
            "10.0 kstuff-ng: args ok rwpair=3/4 kpipe=ffff4444",
            "10.1 kstuff-ng: DIAG fwver=0x1442; entering CFI/int3-hook setup",
            "11.0 kstuff-ng: fpkg-resume: manager: validation begin",
            "20.0 kstuff-ng: fpkg: FPKG patch installed successfully.",
            "30.0 kstuff-ng: DIAG P3 watch stuck=2 td=0x1 site=3 age_ms=11555112942951 strands=0",
            "40.0 kstuff-ng: fpkg-resume: manager: validation begin",
            "48.0 kstuff-ng: fpkg: alias-1423 race writable test L2[0x1C8] -> 0x78000751",
        ]
        report = analyze_kstuff_log.analyze_session(1, sample)
        codes = {f["code"] for f in report.findings}
        self.assertIn("resume_install_stalled_before_worker", codes)
        self.assertIn("p3_watchdog_tsc_underflow", codes)

    def test_detects_known_issue_signatures(self) -> None:
        sample = [
            "1.0 kstuff-ng: args ok rwpair=3/4 kpipe=ffff3333",
            "1.1 kstuff-ng: DIAG fwver=0x1423; entering CFI/int3-hook setup",
            "2.0 kstuff-k: #10 P3 verify xo id=2 n=65535 v=0x101",
            "3.0 sceRifManagerStoreRif() ret = 80870003",
            "4.0 sceRifManagerEntitlementStat() ret = 80e90004",
            "5.0 [0]verify_ppr_sblock_100() line=1154 verify error=0x800f0a02->EICV!",
            "5.1 _pfsMountData(407) ***ERR*** nmount() failed. /mnt/sandbox/pfsmnt/PPSA01547-app0-nest 0x80020060 error_code=0x00000060",
            "6.0 ERROR: pltAuthSmVeriR1C2GenR2(360) retVal -35",
            "7.0 ERROR: sceSblPfsClearKey(531) ret -2",
            "8.0 # fault address: 0000000000000070",
            "8.1 # rip offset: eboot+0x2127156 (lbf +0x21270d6, lbt +0x212712c)",
        ]
        report = analyze_kstuff_log.analyze_session(1, sample)
        codes = {f["code"] for f in report.findings}
        self.assertEqual(
            codes,
            {
                "p3_xo_unlisted",
                "rif_store_failed",
                "entitlement_stat_failed",
                "pfs_verify_eicv",
                "pfs_nmount_failed",
                "pltauth_resume_error",
                "clear_key_failed",
                "rif_ioctl_bypass_not_logged",
                "user_sigsegv",
            },
        )

    def test_cli_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "sample.log"
            log_path.write_text(
                "1.0 kstuff-ng: args ok rwpair=3/4 kpipe=ffff1111\n"
                "1.1 kstuff-ng: DIAG fwver=0x1420; entering CFI/int3-hook setup\n"
                "2.0 kstuff-ng: fpkg: FPKG patch installed successfully.\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(REPO_ROOT / "scripts/analyze_kstuff_log.py"), "--json", str(log_path)],
                capture_output=True,
                text=True,
                check=True,
            )
            parsed = json.loads(proc.stdout)
            self.assertEqual(len(parsed), 1)
            self.assertEqual(parsed[0]["sessions"][0]["firmware"], "1420")
            self.assertTrue(parsed[0]["sessions"][0]["install_succeeded"])

    def test_detects_v016_pr40_pr44_and_110_141_signatures(self) -> None:
        sample = [
            "1.0 kstuff-ng: args ok rwpair=3/4 kpipe=ffff5555",
            "1.1 kstuff-ng: DIAG fwver=0x1423; entering CFI/int3-hook setup",
            "1.2 kstuff-ng: DIAG P3 relay start (deny=0 noxo=1 file=0 writer=-1 klog=0)",
            "1.3 kstuff-ng: r0gdb_setup: bind_to_some_cpu failed (tid=101 get_rv=0 get_err=0 mask=0xffff fail_mask=0xffff last_err=1)",
            "2.0 kstuff-k: #12 crypto rejected fake handle op=2108000 handle=13000101 src=0 dst=0 len=0 pos=0 keys=0",
            "2.1 kstuff-k: #13 P3 block refused id=2 out=4000 staged=2000 dst=1000 src=2000",
            "3.0 cleanup_a53io_pkg_keys() line=25062 error=-40 0xffffffd8",
            "3.1 kstuff-ng: DIAG P2 scope[0] td=0xffff8b6680c28000 state=0x100000003 p2=0xd tdstate=1 wchan=0xffff8b5e28327800 wmesg=ppfscleanup",
            "4.0 kstuff-ng: DIAG P3 alive ms=1070513 acquired=12784 trace=5485 mblk=1890 blk=1371 live=0 klog_out=2360 klog_drop=3 file_out=606 file_drop=853",
            "4.1 kstuff-ng: DIAG P3 fsync slow ms=12082902 bytes=83",
            "4.2 kstuff-ng: DIAG P3 lock acquired=100 pass=100 returns=100 sleeps=1 wakes=1 restarts=0 handoffs=1 spins=0 handovers=0 handover_ret=0x0 heals=2 rearms=3 word=0x1",
        ]
        report = analyze_kstuff_log.analyze_session(1, sample)
        self.assertEqual(
            report.p3_config,
            {"deny": 0, "noxo": 1, "file": 0, "writer": -1, "klog": 0},
        )
        self.assertEqual(report.p3_klog_drop_max, 3)
        self.assertEqual(report.p3_file_drop_max, 853)
        self.assertEqual(report.p3_fsync_slow_max_ms, 12082902)
        self.assertEqual(report.p3_lock_heals, 2)
        self.assertEqual(report.p3_lock_rearms, 3)
        codes = {f["code"] for f in report.findings}
        self.assertEqual(
            codes,
            {
                "r0gdb_setup_failed",
                "crypto_urgent_failure",
                "p3_block_refused",
                "ppfscleanup_deadlock",
                "p3_klog_drop",
                "p3_file_log_drop",
                "p3_fsync_slow",
                "p3_lock_healed",
            },
        )
        rendered = analyze_kstuff_log.format_text(Path("sample.log"), [report])
        self.assertIn("file=0", rendered)

    def test_detects_pr61_s3_reuse_false_shutdown_and_affinity_signatures(self) -> None:
        sample = [
            "1.0 kstuff-ng: args ok rwpair=3/4 kpipe=ffff6666",
            "1.1 kstuff-ng: DIAG fwver=0x1442; entering CFI/int3-hook setup",
            "1.2 kstuff-ng: r0gdb_restore_affinity failed (tid=101 mask=0xea00 err=1)",
            "2.0 kstuff-ng: DIAG ASLR armed=0 pending=0 arm=12 disarm=12 gp=4 hijacks=1 applied=1",
            "2.5 kstuff-k: #99 P3 loadable ctx alias id=7 slot_id=9 ctx=0xffff8000",
            "3.0 kstuff-ng: lifecycle: SHUTDOWN_ON_GOING; closing FPKG readiness and A53 transport",
            "4.0 kstuff-ng: lifecycle: left SHUTDOWN_ON_GOING; monitor resumed state=500",
            "5.0 kstuff-ng: fpkg-resume: security_flags bit 0x04 restored",
            "5.1 kstuff-ng: fpkg-resume: reusing resident FPKG patch",
            "6.0 [IOD] process_completion: error opc: 0x24, ec: 0x2c, ering: 0x10",
        ]
        report = analyze_kstuff_log.analyze_session(1, sample)
        self.assertEqual(
            report.aslr_notf_last,
            {"armed": 0, "pending": 0, "arm": 12, "disarm": 12, "gp": 4, "hijacks": 1, "applied": 1},
        )
        codes = {f["code"] for f in report.findings}
        self.assertEqual(
            codes,
            {
                "r0gdb_restore_affinity_failed",
                "p3_loadable_ctx_alias",
                "false_shutdown_on_rest_mode",
                "s3_reused_resident_patch",
                "post_wake_a53_eio_storm",
            },
        )
        rendered = analyze_kstuff_log.format_text(Path("sample.log"), [report])
        self.assertIn("aslr_notf: arm=12 disarm=12 gp=4 hijacks=1 applied=1", rendered)

    def test_benign_p2_unmount_error40_is_not_flagged_as_deadlock(self) -> None:
        sample = [
            "1.0 kstuff-ng: args ok rwpair=3/4 kpipe=ffff7777",
            "1.1 kstuff-ng: DIAG fwver=0x1423; entering CFI/int3-hook setup",
            "2.0 cleanup_a53io_pkg_keys() line=25062 error=-40 0xffffffd8",
            "2.1 cleanup_a53io_pkg_keys() line=25066 error=-40 0xffffffd8",
            "2.2 kstuff-ng: DIAG P2 cleanup planted=1 emulated=1 last_fail=0x0",
            "2.3 umount finished 0",
        ]
        report = analyze_kstuff_log.analyze_session(1, sample)
        codes = {f["code"] for f in report.findings}
        self.assertNotIn("ppfscleanup_deadlock", codes)


    def test_detects_rif_signature_patch_diagnostics(self) -> None:
        applied = [
            "1.0 kstuff-ng: args ok rwpair=3/4 kpipe=ffff7777",
            "1.1 kstuff-ng: DIAG fwver=0x1423; entering CFI/int3-hook setup",
            "1.2 kstuff-ng: DIAG RIF ioctl result bypass ShellCore+0xd51220",
            "1.3 kstuff-ng: DIAG RIF expiry bypass ShellCore+0x80e3ba -> +0x80e47c",
        ]
        report = analyze_kstuff_log.analyze_session(1, applied)
        self.assertEqual(report.rif_ioctl_bypass, "0xd51220")
        self.assertEqual(report.rif_expiry_bypass, "0x80e3ba -> 0x80e47c")
        self.assertIsNone(report.rif_ioctl_skipped)
        codes = {f["code"] for f in report.findings}
        self.assertNotIn("rif_ioctl_signature_skipped", codes)

        skipped = [
            "1.0 kstuff-ng: args ok rwpair=3/4 kpipe=ffff7777",
            "1.1 kstuff-ng: DIAG RIF ioctl result bypass skipped: 2 matches",
            "2.0 kstuff-ng: sceRifManagerStoreRif() ret = 0x80870003",
        ]
        report = analyze_kstuff_log.analyze_session(1, skipped)
        self.assertEqual(report.rif_ioctl_skipped, 2)
        codes = {f["code"] for f in report.findings}
        self.assertIn("rif_ioctl_signature_skipped", codes)
        self.assertIn("rif_store_failed", codes)

        missing = [
            "1.0 kstuff-ng: args ok rwpair=3/4 kpipe=ffff7777",
            "2.0 kstuff-ng: sceRifManagerStoreRif() ret = 0x80870003",
        ]
        report = analyze_kstuff_log.analyze_session(1, missing)
        codes = {f["code"] for f in report.findings}
        self.assertIn("rif_ioctl_bypass_not_logged", codes)


if __name__ == "__main__":
    unittest.main()
