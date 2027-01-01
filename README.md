# ElNino WebKit — PS5 jailbreak page and WebKit Auto Loader

![ElNino WebKit banner](assets/banner.png)

[![Live page](https://img.shields.io/badge/live-kelsimodgar.github.io-22d3ee?style=flat-square)](https://kelsimodgar.github.io/)
[![Firmware](https://img.shields.io/badge/PS5-14.00%20--%2014.42-003791?style=flat-square)](#firmware)
[![Auto Loader](https://img.shields.io/badge/PKG-WebKit%20Auto%20Loader%20v1.0.0-7de8ff?style=flat-square)](#webkit-auto-loader-package)
[![License](https://img.shields.io/badge/license-GPL--3.0%20(autoloader)-8a9bb0?style=flat-square)](autoloader/LICENSE)

Everything for the ElNino WebKit jailbreak on PS5 firmware 14.00 – 14.42 in one
place:

- **The web page** at [kelsimodgar.github.io](https://kelsimodgar.github.io/):
  the ElNino jailbreak chain with a payload menu. The chain starts by itself
  when the page loads. The page is saved in the PS5 browser cache, so it also
  works offline after the first load.
- **WebKit Auto Loader**, a PS5 homebrew package: one tile on the PS5 home
  screen that serves the jailbreak page from the console itself and opens the
  PS5 browser at it, so the jailbreak starts with no typing. The fast WebKit
  chain settings live here.

Made by **Elkaister**, **BreadJS** and **Ascend**.

## What is in this repository

| Path | What it is |
| --- | --- |
| [`tools/site-src.tar.xz.b64.part*`](tools) | Source of the web page: `build_site.py`, the payload list and the page scripts, packed in parts |
| [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml) | Builds the page and deploys it to GitHub Pages on each push to `main` |
| [`autoloader/`](autoloader) | Source of the WebKit Auto Loader PS5 package (C app, build scripts, icon, package builder) |
| [`assets/`](assets) | Banners for this README |

## The web page

Open **<https://kelsimodgar.github.io/>** in the PS5 internet browser.

- The page loads the ElNino WebKit chain at once and starts it by itself.
- The **Payload menu** lists payloads that work on firmware 14.00 – 14.42.
  Choose a payload and press **Send**. Payloads go to elfldr on
  `127.0.0.1:9021`.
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

## WebKit Auto Loader package

![WebKit Auto Loader banner](assets/banner-autoloader.png)

| Item | Value |
| --- | --- |
| Download | [WebKitAutoLoader-v1.0.0-fw14.00-14.42.pkg](https://github.com/kelsimodgar/kelsimodgar.github.io/releases/download/v1.0.0/WebKitAutoLoader-v1.0.0-fw14.00-14.42.pkg) |
| Checksum | [SHA-256](https://github.com/kelsimodgar/kelsimodgar.github.io/releases/download/v1.0.0/WebKitAutoLoader-v1.0.0-fw14.00-14.42.pkg.sha256) |
| Firmware | PS5 14.00 – 14.42 |
| Version | 1.0.0 |
| Title ID | `LAPY51235` |
| Local page | `http://127.0.0.1:12580/` |
| Icon | version 2: flat WebKit globe with white lightning bolt and `V2` badge |

### Install and use

1. Send **ElKerninoStuff (kstuff)** from the payload menu or another payload
   loader, and wait for the "FPKG patch installed successfully" notification.
   Load kstuff again after each reboot.
2. Install `WebKitAutoLoader-v1.0.0-fw14.00-14.42.pkg` with your package
   installer.
3. Start **WebKit Auto Loader** from the PS5 home screen.
4. The app starts a web server at `http://127.0.0.1:12580/` and opens the PS5
   browser there by itself. The jailbreak chain starts at page load.
5. When the page says Jailbroken, use the payload menu on the page.

What the app does:

- serves the jailbreak page, chain scripts, `elfldr.elf` and all payloads from
  its own ELF (no internet needed),
- opens the PS5 browser with `sceSystemServiceLaunchWebBrowser`,
- includes the fast WebKit chain overlay: `?safe=1` restores the upstream
  timings,
- stays in the background while the page is open. Close it from the PS5
  switcher when you are done.

If the browser does not open by itself, the notification shows the address.
Open `http://127.0.0.1:12580/` in the PS5 browser by hand while the app runs.

### Build the package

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

The package is written to `autoloader/dist/`.

## Build the web page

Each push to `main` runs the `Build and deploy site` workflow:

1. unpack `tools/site-src.tar.xz.b64.part*`,
2. check the SHA-256 of all six source files,
3. fetch the pinned ElNino commit `d4d069d` and the pinned payloads,
4. run `python3 tools/build_site.py --stage build/site`,
5. deploy `build/site` to GitHub Pages.

`build_site.py --chain-overlay` adds the WebKit chain overlay; the Auto Loader
build uses that option, the site build does not.

## Firmware

ElNino supports PS5 firmware 14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and
14.42. The page detects the firmware and shows the payloads that work on it.
kstuff (fake-package support) has builds for 14.20, 14.22 and 14.23, so
homebrew packages such as WebKit Auto Loader need one of those three
firmwares.

## Credits

- **Elkaister** — page design and build, WebKit Auto Loader package.
- **BreadJS**, **Ascend** and **GK1899** — ElNino WebKit chain and page.
- **SSN (Jaden Miller)** — userland R/W.
- **TFujiwara** — NaN subscription for GLM 5.3.
- **discodrew** — Claude subscription.
- **UnknownLabs community** — thanks for the ride and the fun calls.
- Payloads come from their own projects (see the source link on each payload
  card).

## License

The WebKit Auto Loader package in [`autoloader/`](autoloader) is licensed under
the GNU General Public License v3.0; see [`autoloader/LICENSE`](autoloader/LICENSE).
It uses LibProsperoPKG v3.0 by SvenGDK (GPL-3.0-or-later) for package building.
