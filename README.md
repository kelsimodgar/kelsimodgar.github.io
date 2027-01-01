# ElNino WebKit — PS5 jailbreak page, LU'skstuff and WebKit Auto Loader

![ElNino WebKit banner](assets/banner.png)

[![Live page](https://img.shields.io/badge/live-kelsimodgar.github.io-22d3ee?style=flat-square)](https://kelsimodgar.github.io/)
[![Firmware](https://img.shields.io/badge/PS5-14.00%20--%2014.42-003791?style=flat-square)](#firmware)
[![WebKit loader](https://img.shields.io/badge/ELF-WebKit%20loader%20v1.1.0-7de8ff?style=flat-square)](#webkit-loader-webkit-auto-loader)
[![License](https://img.shields.io/badge/license-GPL--3.0%20(autoloader)-8a9bb0?style=flat-square)](autoloader/LICENSE)

Everything for the ElNino WebKit jailbreak on PS5 firmware 14.00 – 14.42 in one
place:

- **The web page** at [kelsimodgar.github.io](https://kelsimodgar.github.io/):
  the ElNino jailbreak chain with a payload menu. The chain starts by itself
  when the page loads. The page is saved in the PS5 browser cache, so it also
  works offline after the first load.
- **LU'skstuff**, a fork of ElKerninoStuff 0.1.7: the fake-PKG (kstuff)
  patch for PS5 firmware 14.00 – 14.42. It is the first payload in the payload
  menu and covers every ElNino firmware.
- **WebKit loader** (WebKit Auto Loader), an ELF payload: send it from the
  payload menu and it serves the jailbreak page from the console itself and
  opens the PS5 browser at `http://127.0.0.1:12580/`, so the jailbreak starts
  with no typing. The fast WebKit chain settings live here.

Made by **Elkaister**, **BreadJS** and **Ascend**.

## What's new

### 1 January 2027

- **LU'skstuff 0.1.7** is now the kstuff payload in the payload menu. It
  replaces ElKerninoStuff 0.1.2 and covers all ElNino firmware, 14.00 – 14.42.
  Download: [release `luskstuff-v0.1.7`](https://github.com/kelsimodgar/kelsimodgar.github.io/releases/tag/luskstuff-v0.1.7).
- **WebKit loader 1.1.0** is now an ELF payload in the payload menu (Send
  WebKit loader). The 1.0.0 PKG tile could not start on the PS5 (CE-100008-9)
  and its release is removed.
- The local page served by the WebKit loader offers LU'skstuff 0.1.7 and the
  other current payloads.
- ShadowMountPlus and NexHEN notes now point to LU'skstuff. ShadowMountPlus is
  offered on 14.40 and 14.42 as well.
- New source folder [`luskstuff/`](luskstuff) and release `luskstuff-v0.1.7`.

## What is in this repository

| Path | What it is |
| --- | --- |
| [`tools/site-src.tar.xz.b64.part*`](tools) | Source of the web page: `build_site.py`, the payload list and the page scripts, packed in parts |
| [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml) | Builds the page and deploys it to GitHub Pages on each push to `main` |
| [`luskstuff/`](luskstuff) | Source and build of LU'skstuff 0.1.7 (kstuff fork for fake PKGs on 14.00 – 14.42) |
| [`autoloader/`](autoloader) | Source of the WebKit loader (WebKit Auto Loader) payload (C app, build scripts, icon, page packer) |
| [`assets/`](assets) | Banners for this README |

## The web page

Open **<https://kelsimodgar.github.io/>** in the PS5 internet browser.

- The page loads the ElNino WebKit chain at once and starts it by itself.
- The **Payload menu** lists payloads that work on firmware 14.00 – 14.42.
  Choose a payload and press **Send**. Payloads go to elfldr on
  `127.0.0.1:9021`. Send **LU'skstuff** first.
- **WebKit loader (WebKit Auto Loader)** is in the payload menu. It starts a
  local page server on the PS5 and opens the browser there. It is 13.8 MB and
  not in the offline cache, so send it while the PS5 is online.
- **Clear cache and cookies**, **Reload page**, **Check ELF loader** and
  **Copy logs** are on the toolbar.
- **Auto-send Payload Manager** sends Payload Manager by itself after the
  jailbreak. It is off by default.
- The page is in the offline cache (`elnino.appcache`), about 9 MB. After the
  first online load it also works without internet.
- If the PS5 asks "This page is not responding. Stop loading it?", press
  **No** and wait.
- `?safe=1` on the page address keeps the upstream chain timings for one load.

The site build keeps the upstream WebKit chain scripts. The fast chain
settings (0.1 ms waits, 1 ms spins, wider heap range checks, observer-table
walk retry) are in the WebKit Auto Loader page. See
[`autoloader/README.md`](autoloader/README.md).

## LU'skstuff

LU'skstuff 0.1.7 is a fork of ElKerninoStuff 0.1.7 (the kstuff-ng 14.xx line,
built on sleirsgoevy's original kstuff). It provides the kernel and shell
patches for fake packages (FPKG) and fake-signed files (FSELF).

| Item | Value |
| --- | --- |
| Download | [Release `luskstuff-v0.1.7`](https://github.com/kelsimodgar/kelsimodgar.github.io/releases/tag/luskstuff-v0.1.7) or [`luskstuff/luskstuff.elf`](luskstuff/luskstuff.elf) (also sent by the payload menu) |
| Firmware | 14.00, 14.10, 14.20, 14.22, 14.23, 14.40, 14.42 (exact tables); other 14.23 builds use the nearest lower exact table |
| Version | 0.1.7 |
| Size | 2,113,848 bytes |
| SHA-256 | `7f7b7693b853deef29da4b4cd4d4a87da3ddfb117a2b063a929dd1490017b969` |
| License | GPL-3.0 |

Send **LU'skstuff** first from the payload menu and wait for the PS5
notification `FPKG patch installed successfully`. Load it again after each
reboot. The changes over ElKerninoStuff 0.1.2 are in
[`luskstuff/README.md`](luskstuff/README.md#whats-new-in-luskstuff-017).

## WebKit loader (WebKit Auto Loader)

![WebKit Auto Loader banner](assets/banner-autoloader.png)

WebKit loader 1.1.0 is an ELF payload for the ElNino payload menu (elfldr on
port 9021). It needs the jailbreak to be active: first open
<https://kelsimodgar.github.io/> and let the ElNino chain finish.

| Item | Value |
| --- | --- |
| Download | [webkitloader.elf](https://github.com/kelsimodgar/kelsimodgar.github.io/releases/download/webkit-loader-v1.1.0/webkitloader.elf) |
| Checksum | [SHA-256](https://github.com/kelsimodgar/kelsimodgar.github.io/releases/download/webkit-loader-v1.1.0/webkitloader.elf.sha256) |
| Firmware | PS5 14.00 – 14.42 |
| Version | 1.1.0 |
| Size | 13,780,704 bytes |
| SHA-256 | `5604a416581d5534c251e21b7bbbdebc20c74ac8e61299e6cf3e227565d69072` |
| Local page | `http://127.0.0.1:12580/` |
| Icon | version 2: flat WebKit globe with white lightning bolt and `V2` badge |

### Use

1. Open <https://kelsimodgar.github.io/> in the PS5 browser and let the ElNino
   chain finish.
2. In the payload menu, press **Send WebKit loader**. Send **LU'skstuff**
   first if you use fake PKG apps.
3. The payload starts a web server at `http://127.0.0.1:12580/` and opens the
   PS5 browser there by itself. The jailbreak chain starts at page load.
4. The page served from the console offers the current payloads (including
   LU'skstuff 0.1.7) and the fast WebKit chain overlay. Add `?safe=1` to the
   address for the upstream timings.
5. If the browser does not open by itself, the notification shows the address.
   Open `http://127.0.0.1:12580/` in the PS5 browser by hand while the payload
   runs.

What the payload does:

- serves the jailbreak page, chain scripts, `elfldr.elf` and all payloads from
  its own ELF (no internet needed after it is sent),
- opens the PS5 browser with `sceSystemServiceLaunchWebBrowser`,
- includes the fast WebKit chain overlay: `?safe=1` restores the upstream
  timings,
- stays in the background while the browser is open.

The 1.0.0 PKG tile could not start on the PS5 (error CE-100008-9): a payload
ELF is not a PS5 title format. Version 1.1.0 removes the package and uses the
ELF payload.

### Build the payload

The build runs on Windows in Git Bash and needs Clang 18+ with `ld.lld`, the
PS5 payload SDK, .NET 10 SDK and Python 3. Full steps are in
[`autoloader/README.md`](autoloader/README.md#build-on-windows).

```bash
cd autoloader
export CLANG=/c/path/to/clang.exe
export LD_LLD=/c/path/to/ld.lld.exe
export PS5_SDK=/c/path/to/ps5-payload-sdk
export DOTNET=/c/path/to/dotnet.exe
bash scripts/build_all.sh
```

The payload ELF is written to `autoloader/build/WebKitAutoLoader.elf` and
copied to `autoloader/dist/webkitloader.elf`.

## Build the web page

Each push to `main` runs the `Build and deploy site` workflow:

1. unpack `tools/site-src.tar.xz.b64.part*`,
2. check the SHA-256 of all six source files,
3. fetch the pinned ElNino commit `d4d069d` and the pinned payloads
   (LU'skstuff comes from [`luskstuff/luskstuff.elf`](luskstuff/luskstuff.elf)
   and WebKit loader from release `webkit-loader-v1.1.0`),
4. run `python3 tools/build_site.py --stage build/site`,
5. deploy `build/site` to GitHub Pages.

`build_site.py --chain-overlay` adds the WebKit chain overlay; the Auto Loader
build uses that option, the site build does not.

## Firmware

ElNino supports PS5 firmware 14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and
14.42. The page detects the firmware and shows the payloads that work on it.
LU'skstuff (fake-package support) covers every one of these firmwares, so
fake PKG apps work on 14.00 – 14.42.

## Credits

- **Elkaister** — page design and build, LU'skstuff, WebKit Auto Loader (WebKit loader) payload.
- **Fenix46** — ElKerninoStuff 0.1.7 and the kstuff-ng 14.xx line, the base of
  LU'skstuff.
- **EchoStretch**, **sleirsgoevy** — kstuff-ng and original kstuff.
- **BreadJS**, **Ascend** and **GK1899** — ElNino WebKit chain and page.
- **SSN (Jaden Miller)** — userland R/W.
- **TFujiwara** — NaN subscription for GLM 5.3.
- **discodrew** — Claude subscription.
- **UnknownLabs community** — thanks for the ride and the fun calls.
- Payloads come from their own projects (see the source link on each payload
  card).

## License

The WebKit Auto Loader code in [`autoloader/`](autoloader) and LU'skstuff in
[`luskstuff/`](luskstuff) are licensed under the GNU General Public License
v3.0; see [`autoloader/LICENSE`](autoloader/LICENSE) and
[`luskstuff/LICENSE`](luskstuff/LICENSE). The package builder files in
`autoloader/` use LibProsperoPKG v3.0 by SvenGDK (GPL-3.0-or-later).
