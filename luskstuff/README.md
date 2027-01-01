# LU'skstuff 0.1.7

**Fake-PKG (FPKG) and fake-SELF (FSELF) support for PS5 firmware 14.00 – 14.42.**

LU'skstuff is a fork of **ElKerninoStuff 0.1.7** (the 14.xx no-TF line of
kstuff-ng), built on sleirsgoevy's original kstuff. It gives the PS5 the kernel
and shell patches that fake packages and fake-signed files need. Homebrew PKG
tiles such as [WebKit Auto Loader](../autoloader) start only while this patch is
loaded.

| Item | Value |
| --- | --- |
| Payload file | [`luskstuff.elf`](luskstuff.elf) |
| Version | 0.1.7 |
| Size | 2,113,848 bytes |
| SHA-256 | `7f7b7693b853deef29da4b4cd4d4a87da3ddfb117a2b063a929dd1490017b969` |
| Firmware | 14.00, 14.10, 14.20, 14.22, 14.23, 14.40, 14.42 (exact tables); other 14.xx builds use the nearest lower exact table |
| License | GPL-3.0 |

## Use

1. Open the jailbreak page and let the ElNino chain finish.
2. In the payload menu, press **Send LU'skstuff** and wait for the PS5
   notification `FPKG patch installed successfully`.
3. Load it again after each reboot. Keep it loaded while you start a PKG tile
   or use fake-package features.

If the install fails, turn the PS5 fully off, wait about 30 seconds, run the
jailbreak again and send LU'skstuff again.

## What's new in LU'skstuff 0.1.7

Based on ElKerninoStuff 0.1.7. This is the first LU'skstuff release, and it
replaces ElKerninoStuff 0.1.2 in the payload menu on
<https://kelsimodgar.github.io/>. Changes over ElKerninoStuff 0.1.2:

- **All 14.xx firmware:** the loader switch accepts every 14.xx build. 14.00,
  14.10, 14.20, 14.22, 14.23, 14.40 and 14.42 keep their exact kernel, A53 and
  FPKG tables. Other 14.xx builds reuse the newest exact table at or below
  their version (for example 14.60 uses 14.42) and keep the live checks.
- **14.23 ShellCore RIF / DLC patches by signature:** ShellCore is scanned for
  the RifMgr ioctl result-mapping tail and for the `SetEndTime` expiry check.
  The result-mapping patch forces success so the add-on RIF is stored and DLC
  stays unlocked. The expiry patch bypasses a stale PSN end date. The scan runs
  on all 14.23 builds.
- **Missing FPKG licence repair:** each time kstuff loads, it reads the fake
  licence inside the installed `app.pkg`, `patch.pkg` and `ac.pkg` files. If
  `/user/license/` has no entry for a package, it adds the licence and updates
  the index. This restores licences for games, updates and DLC installed before
  kstuff, or with an older build, without a reinstall. External drives
  (`/mnt/ext0` to `/mnt/ext3`, `/mnt/usb0` to `/mnt/usb3`, where present) are
  checked too. Only packages made with the default all-zero passcode are
  handled.
- **Update guard and live licence recheck:** at load, and again a few seconds
  after package folders or `app.db` change, kstuff looks for a fake base with
  an update package that is not a fake FPKG (for example, an official Sony
  update). It logs the title ID and shows `Update problem on <title>` in a
  notification. The same recheck reruns the missing-licence repair, so a base,
  fake update or DLC installed while kstuff is loaded gets a missing licence
  without a reboot.
- **More licence compatibility:** the licence repair and the update watch cover
  `/user` and the external mount points. If the fake licence store file is
  missing or broken while the index still belongs to the package, or if the
  index has bad fields, kstuff rebuilds both files from the installed package.
  When a package has more than one licence entry, every entry is checked.
- **Missing or bad licence fallback:** if a fake package's own fake licence
  cannot be read, kstuff builds a debug licence from the package content ID
  with the known debug key and writes the normal licence files. A bad index or
  licence store for the package's content service is rebuilt instead of left
  alone. Official Sony licences are never changed or faked.
- **PS4 FPKG licence gate / crash fix:** debug-RIF `verify` and `decrypt`
  ioctls (`0xC0204E0D`, `0xC0204E0E`, `0xC0204E16`) are emulated at syscall
  entry and report `endTimestamp = INT64_MAX`. This fixes the launch crash
  (CE-108255-1) of PS4 FPKGs that hit the licence gate.
- **PS4 `mprotect` fix:** PS4 processes can set `PROT_EXEC` on memory. This
  stops PS4 games that use it from crashing on launch.
- **Faster alias-L2 FPKG install path:** small A53 readbacks copy only the
  bytes requested instead of a large landing window, and the worker call polls
  the worker result in shared memory instead of the kernel coredump event.
- **Upstream 0.1.7 fixes:** ASLR disable without debug registers on 14.23,
  Rest Mode / S3 resume and PPFS cleanup hardening, A53 patch reinstall after
  S3 wake, shutdown/reboot guard, FSELF authinfo header-size fix, fake-key
  handle generations, indirect syscall decode, r0gdb CPU affinity / TSS IST /
  GSBASE fixes, UELF stability guards, faster boot, and P3 file log off by
  default.
- **Start notification:** `LU'skstuff 0.1.7 by Elkaister`, then the PS5
  firmware, then `Inspired by Fenix ElKerninoStuff`. The klog start line says
  `LU'skstuff: made by Elkaister; inspired by Fenix ElKerninoStuff`. The
  name and texts are in [`include/brand.h`](include/brand.h).

## Files

| Path | What it is |
| --- | --- |
| `luskstuff.elf` | The built payload for 14.00 – 14.42 |
| `include/brand.h` | Name, version, welcome text, process name and log path |
| `src/` | Kernel, ShellCore, FPKG, FSELF and license code |
| `module/` | BearSSL and ISA-L crypto sources |
| `Makefile` | Build with the PS5 payload SDK (`PS5_PAYLOAD_SDK`) |
| `tools/local_build.py` | Local Windows build (Clang, ld.lld, NASM, Python 3) |
| `tests/` | Firmware table and patch script tests |

## Build

Linux / CI, with the PS5 payload SDK:

```bash
export PS5_PAYLOAD_SDK=/path/to/ps5-payload-sdk
make
```

This writes `luskstuff.elf`.

Windows, without GitHub Actions:

```bash
set KSTUFF_BUILD_ROOT=C:\path\to\toolchain-root
python tools\local_build.py
```

The script uses the Clang 18+, ld.lld and NASM toolchain under
`%LOCALAPPDATA%\kstuff-fr-build\toolchain`. It builds the A53 FPKG alias
worker, BearSSL, ISA-L crypto, the UELF loader and the PS5 objects, links
`luskstuff.elf` and writes its SHA-256 to `dist/`.

## Credits

- **Elkaister** — LU'skstuff fork, 14.xx switch and the fixes listed above.
- **Fenix46** — ElKerninoStuff 0.1.7 and the kstuff-ng 14.xx line.
- **EchoStretch** and the kstuff-ng contributors — kstuff-ng.
- **sleirsgoevy** — original kstuff.
- Upstream projects in `module/` and `src/` keep their own authors and
  licenses; see the source files.

## License

GNU General Public License v3.0. See [`LICENSE`](LICENSE).
