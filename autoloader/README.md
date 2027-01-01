# WebKit loader (WebKit Auto Loader) 1.1.0 for PS5 firmware 14.00–14.42

An ELF payload for the ElNino payload menu (elfldr, port 9021) that loads the
ElNino WebKit jailbreak page by itself. When you press **Send WebKit loader**
in the payload menu, the payload:

1. starts a small web server on the console at `http://127.0.0.1:12580/`,
2. opens the PS5 web browser at that address,
3. serves the jailbreak page from its own ELF (no internet needed).

The page starts the jailbreak chain by itself as soon as the browser loads it.
After the chain, the Payload menu on the page works as usual and can send the
payloads (they are packed in the ELF too).

> This is experimental homebrew. It needs a jailbroken PS5 that loads
> fake-signed packages (kstuff / ElKerninoStuff). Do not use an important PSN
> account on a jailbroken console.

## Payload

| Item | Value |
| --- | --- |
| Payload file | `dist/webkitloader.elf` (built to `build/WebKitAutoLoader.elf`) |
| Checksum file | `dist/webkitloader.elf.sha256` |
| Target firmware | PS5 14.00 to 14.42 |
| Version | 1.1.0 |
| Title | WebKit loader (WebKit Auto Loader), icon version 2 ("V2" badge) |
| Local page | `http://127.0.0.1:12580/` |

The payload is sent to elfldr on port 9021 after the jailbreak. The 1.0.0 PKG
tile could not start on the PS5 (CE-100008-9): a payload ELF is not a PS5
title format. The PKG builder files are kept for reference, but the package is
not distributed.

## Icon version 2

`pkg/sce_sys/icon0.png` is the version 2 icon: a flat cyan WebKit globe with a
white lightning bolt on a full dark blue square, and a cyan `V2` badge at the
bottom right. No white corners and no gloss. `pkg/sce_sys/pic0.png` and
`pic1.png` are the 1920×1080 background.

## The WebKit chain changes are here, not on the web page

The web page at `https://kelsimodgar.github.io/` keeps the upstream WebKit
chain scripts. The WebKit chain overlay lives in this app:

- fast timing in `src/native/boot.fast.js`, `src/webkit/arw.js` and
  `src/webkit/fontranges-entry.js` (1 ms spins, 0.1 ms GPU waits, 1 ms stage
  delays; `?safe=1` restores the upstream timings),
- the wider heap range checks (`0x1080000000`) in `src/webkit/arw.js`,
- the observer-table walk retry in `src/webkit/fontranges-entry.js`.

`scripts/build_site.sh` unpacks `tools/build_site.py` from the site repository,
fetches the pinned ElNino upstream and the pinned payloads, and runs
`tools/build_site.py --chain-overlay`. That option adds the overlay. The site
CI build runs the same script without the option, so the site has the upstream
WebKit scripts.

## How the app works

- `src/main.c`: starts the HTTP server on TCP 12580, registers one route for
  each top-level name of the packed page, then calls
  `sceSystemServiceLaunchWebBrowser("http://127.0.0.1:12580/", 0)`.
- `src/ps5_launch.c`: user service, browser launch, notification, and a best
  effort app-jailbreak request (the same request files and legacy command as
  PS5Torrent / etaHEN tools).
- `src/net_utils.c`, `src/http_server.c`, `src/log.c`: the local HTTP server
  (from the PS5Torrent project).
- The page files are linked into the ELF: `scripts/pack_web.py` writes
  `build/site_blob.bin` and `src/site_index.h`; `src/site_blob.S` puts the
  blob in read-only data. The ELF is about 13.7 MB, the package about 22.6 MB.
- The app keeps running behind the browser. Close the app from the PS5
  switcher when you are done with the page.

## Build on Windows

All commands run in Git Bash.

### Needed tools

- Clang 18 or newer and `ld.lld` (`CLANG` and `LD_LLD` point to `clang.exe` and
  `ld.lld.exe`), or Zig 0.15.x (`ZIG`) as a fallback
- PS5 payload SDK extracted from `ps5-payload-sdk.zip` (`PS5_SDK` points to the
  `ps5-payload-sdk` folder that contains `target/include`)
- .NET 10 SDK (`DOTNET` points to `dotnet.exe`) for the package builder
- Python 3 (`PYTHON` points to `python.exe`) for the site build and the packer
- The site source parts (`tools/site-src.tar.xz.b64.part*`). The script looks
  in the repository root (`..`) and in a sibling `../kelsimodgar.github.io`
  folder; set `SITE_REPO` to use another folder.
- The bundled GPL-3.0 source in `.deps/LibProsperoPKG`
- The prebuilt 14.xx startup object `tools/crt1-14xx.o`

### Build everything

```bash
export CLANG=/c/path/to/clang.exe
export LD_LLD=/c/path/to/ld.lld.exe
export PS5_SDK=/c/path/to/ps5-payload-sdk
export DOTNET=/c/path/to/dotnet.exe
bash scripts/build_all.sh
```

The steps can also run one by one:

1. `bash scripts/build_site.sh` – fetches upstream ElNino at the pinned commit
   and the pinned payloads, checks their SHA-256, and builds the page with the
   WebKit chain overlay into `build/site`.
2. `python scripts/pack_web.py` – writes `build/site_blob.bin` and
   `src/site_index.h`.
3. `bash scripts/build_elf.sh` – builds `build/WebKitAutoLoader.elf`.
4. `bash scripts/build_pkg.sh` – builds and checks the package in `dist/`.

## Install and use

1. Install `dist/WebKitAutoLoader-v1.0.0-fw14.00-14.42.pkg` with your package
   installer on a jailbroken PS5 that runs firmware 14.00–14.42.
2. Start **WebKit Auto Loader** from the PS5 home screen.
3. The PS5 browser opens `http://127.0.0.1:12580/` by itself and the jailbreak
   starts. If the PS5 asks "This page is not responding. Stop loading it?",
   press **No**.
4. When the page says Jailbroken, use the Payload menu on the page.

If the browser does not open by itself, the notification shows the address;
open `http://127.0.0.1:12580/` in the PS5 browser by hand while the app runs.

## Credits and license

This project is licensed under the GNU General Public License v3.0. See
`LICENSE`.

- The jailbreak page and chain: ElNino by BreadJS, Ascend, GK1899 and
  contributors; page design by Elkaister.
- The local HTTP server, net helpers and log code come from the PS5Torrent
  project (GPL-3.0).
- Package build and checks use LibProsperoPKG v3.0 by SvenGDK
  (GPL-3.0-or-later), bundled at `.deps/LibProsperoPKG`.
