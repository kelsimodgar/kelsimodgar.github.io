// ElNino payload menu overlay (not part of upstream ElNino).
//
// The payload list is on the page from the first load, also before the
// jailbreak, so the user always sees it. Send buttons need the chain: a press
// before the chain is ready reports an error and sends nothing. After the
// ElNino chain succeeds, src/main.js calls elnino_menu_open(), which switches
// the page to the compact jailbroken layout. A payload send uses the exploit
// chain's own sigreturn syscall path (window.elnino_chain_syscall, defined in
// the staged src/native/boot.fast.js) and the ELF loader on 127.0.0.1:9021
// that ElNino leaves running. Nothing is sent until the user presses a Send
// button.

const ELNO_MENU_PORT = 9021;
const ELNO_MENU_CHUNK = 0x8000;
const ELNO_MENU_CONNECT_TRIES = 50;
const ELNO_MENU_CONNECT_WAIT_MS = 200;
const ELNO_MENU_SOCKADDR_PORT = 0x3d23; // 9021 in network byte order
// Fallback firmware: used before the payload list loads, and for a firmware
// that ElNino does not support yet. The list itself carries supportedFirmwares
// (the ElNino upstream list) and each payload carries its own firmwares.
// RGB debug note: shown once per page load when the menu starts.
const ELNO_RGB_TEXT = 'Jailbreak site upgraded by kaister made by ascend and breadjs';
let elno_menu_rgb_done = false;
function elno_menu_rgb_show() {
  if (elno_menu_rgb_done) return;
  const node = document.getElementById('elno-rgb');
  if (!node) return;
  elno_menu_rgb_done = true;
  node.textContent = ELNO_RGB_TEXT;
  node.hidden = false;
  try {
    if (node.classList && typeof node.classList.add === 'function') node.classList.add('elno-rgb-on');
  } catch (ignoreClass) {}
  try {
    if (typeof logger !== 'undefined' && logger && typeof logger.log === 'function') {
      logger.log('[i]', 'Debug note shown.');
    }
  } catch (ignoreLog) {}
}
const ELNO_MENU_TARGET_FW = '14.23';
const ELNO_MENU_FALLBACK_FWS = ['14.00', '14.10', '14.20', '14.22', '14.23'];
const ELNO_MENU_MANIFEST = 'payloads/manifest.json';
let elno_menu_manifest = null;
let elno_menu_rendered_fw = null;
let elno_menu_fw_timer = null;
// Auto-send of Payload Manager after the jailbreak. Off by default. The choice
// is saved in localStorage; the send never redirects the page.
const ELNO_AUTOLOAD_KEY = 'elno_autoload_pldmgr';
let elno_menu_autoload_running = false;

function elno_menu_autoload_get() {
  try {
    return !!(window.localStorage && window.localStorage.getItem(ELNO_AUTOLOAD_KEY) === '1');
  } catch (ignoreRead) {
    return false;
  }
}

function elno_menu_autoload_set(on) {
  try {
    if (window.localStorage) {
      if (on) window.localStorage.setItem(ELNO_AUTOLOAD_KEY, '1');
      else window.localStorage.removeItem(ELNO_AUTOLOAD_KEY);
    }
  } catch (ignoreWrite) {}
}

function elno_menu_autoload_update() {
  const on = elno_menu_autoload_get();
  const toggle = document.getElementById('elno-autoload-toggle');
  if (toggle) {
    toggle.textContent = 'Auto-send Payload Manager: ' + (on ? 'on' : 'off');
    if (typeof toggle.setAttribute === 'function') toggle.setAttribute('aria-pressed', on ? 'true' : 'false');
  }
  const warn = document.getElementById('elno-autoload-warn');
  if (warn) warn.hidden = !on;
  return on;
}

function elno_menu_autoload_click() {
  elno_menu_autoload_set(!elno_menu_autoload_get());
  return elno_menu_autoload_update();
}

function elno_menu_el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function elno_menu_sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function elno_menu_fw() {
  try {
    if (typeof FW_VERSION !== 'undefined' && FW_VERSION) return String(FW_VERSION);
  } catch (ignore) {}
  return '';
}

// Firmware list from the payload list (the ElNino upstream list), or the
// fallback list before the payload list loads.
function elno_menu_supported_fws() {
  const list = elno_menu_manifest && elno_menu_manifest.supportedFirmwares;
  if (Object.prototype.toString.call(list) === '[object Array]' && list.length) return list;
  return ELNO_MENU_FALLBACK_FWS;
}

// Firmware the cards describe: the detected firmware when ElNino supports it,
// else 14.23 (the list checked here). This keeps labels correct on old WebKit
// before core.js has detected the firmware.
function elno_menu_view_fw() {
  const fw = elno_menu_fw();
  if (!fw) return ELNO_MENU_TARGET_FW;
  if (elno_menu_supported_fws().indexOf(fw) === -1) return ELNO_MENU_TARGET_FW;
  return fw;
}

// Firmwares a payload works on. A payload without a firmwares list is treated
// as 14.23 only, the firmware the compatibility list was checked on.
function elno_menu_item_fws(item) {
  if (item && Object.prototype.toString.call(item.firmwares) === '[object Array]' && item.firmwares.length) {
    return item.firmwares;
  }
  return [ELNO_MENU_TARGET_FW];
}

function elno_menu_supports(item, fw) {
  return elno_menu_item_fws(item).indexOf(fw) !== -1;
}

// True when the payload this item needs (item.needs, e.g. kstuff) is offered on
// fw too. ShadowMountPlus needs kstuff, and kstuff has no 14.40/14.42 build yet.
function elno_menu_needs_ready(item, fw, manifest) {
  if (!item || !item.needs) return true;
  const works = (manifest && manifest.works) || [];
  for (let i = 0; i < works.length; i++) {
    const other = works[i];
    if (other.id === item.needs && other.id !== item.id) {
      return elno_menu_supports(other, fw) && elno_menu_needs_ready(other, fw, manifest);
    }
  }
  return false;
}

// Shallow copy of a payload item with extra fields (Object.assign is not used
// so the copy also works on the older PS5 WebKit).
function elno_menu_copy_item(item, extra) {
  const copy = {};
  for (const key in item) {
    if (Object.prototype.hasOwnProperty.call(item, key)) copy[key] = item[key];
  }
  for (const key in extra) {
    if (Object.prototype.hasOwnProperty.call(extra, key)) copy[key] = extra[key];
  }
  return copy;
}

function elno_menu_set_status(text) {
  try {
    if (typeof set_status === 'function') set_status(text);
  } catch (ignoreStatus) {}
  const chip = document.getElementById('payload-menu-status');
  if (chip) {
    chip.textContent = text;
    let chipClass = 'payload-chip chip-warn';
    if (text === 'Jailbroken' || text === 'Payload sent') chipClass = 'payload-chip chip-ok';
    else if (text === 'Payload failed') chipClass = 'payload-chip chip-bad';
    chip.className = chipClass;
  }
}

// Offline status for the menu chip. The page, the chain scripts, elfldr.elf
// and the payload ELFs are stored in the browser's AppCache on the first
// online load (elnino.appcache). The cache fills in the background while the
// chain runs; the page never waits for it. IDLE means this page has a
// complete cache: the next launch works without internet, and Send loads
// the payload ELF from that cache. UPDATEREADY means a newer cache was
// saved and the next launch uses it.
let elno_menu_offline_percent = 0;

function elno_menu_offline_chip(cache) {
  if (!cache) return { cls: 'payload-chip chip-warn', text: 'Offline: not available' };
  const status = cache.status;
  if (status === cache.IDLE) {
    return { cls: 'payload-chip chip-ok', text: 'Offline: ready' };
  }
  if (status === cache.UPDATEREADY) {
    return { cls: 'payload-chip chip-ok', text: 'Offline: update ready' };
  }
  if (status === cache.CHECKING || status === cache.DOWNLOADING) {
    const percent = elno_menu_offline_percent;
    const text = percent > 0 && percent < 100 ? 'Offline: saving ' + percent + '%...' : 'Offline: saving...';
    return { cls: 'payload-chip chip-warn', text: text };
  }
  return { cls: 'payload-chip chip-warn', text: 'Offline: not saved' };
}

function elno_menu_offline_update() {
  const chip = document.getElementById('payload-menu-offline');
  if (!chip) return;
  let cache = null;
  try {
    cache = window.applicationCache || null;
  } catch (ignoreCache) {
    cache = null;
  }
  const state = elno_menu_offline_chip(cache);
  // A saved newer cache is swapped in at once, so the next reload runs the new
  // build without another visit.
  if (cache && cache.status === cache.UPDATEREADY && typeof cache.swapCache === 'function') {
    try {
      cache.swapCache();
    } catch (ignoreSwap) {}
  }
  chip.className = state.cls;
  chip.textContent = state.text;
}

function elno_menu_offline_progress(event) {
  if (!event || !event.lengthComputable || !(event.total > 0)) return;
  const percent = Math.round((event.loaded / event.total) * 100);
  if (percent < 0) return;
  elno_menu_offline_percent = Math.min(100, percent);
  elno_menu_offline_update();
}

function elno_menu_offline_watch() {
  elno_menu_offline_update();
  let cache = null;
  try {
    cache = window.applicationCache || null;
  } catch (ignoreCache) {
    cache = null;
  }
  if (!cache || typeof cache.addEventListener !== 'function') return;
  const events = ['cached', 'updateready', 'noupdate', 'downloading', 'error', 'obsolete'];
  for (let i = 0; i < events.length; i++) {
    try {
      cache.addEventListener(events[i], elno_menu_offline_update);
    } catch (ignoreEvent) {}
  }
  try {
    cache.addEventListener('downloading', function () {
      elno_menu_offline_percent = 0;
      elno_menu_offline_update();
    });
    cache.addEventListener('progress', elno_menu_offline_progress);
  } catch (ignoreProgress) {}
}

// True only when a syscall path exists: the chain helper that boot.fast.js
// installs when the exploit succeeds, or the slow-boot native_syscall path.
// A failed run has neither, so the page never sends a payload then.
function elno_menu_chain_ready() {
  const chainFn =
    typeof elnino_chain_syscall === 'function' ||
    (typeof window !== 'undefined' && typeof window.elnino_chain_syscall === 'function');
  return chainFn || typeof native_syscall === 'function';
}

// One raw syscall through the exploit chain's own sigreturn path. The helper
// set up by boot.fast.js accepts up to six arguments and returns a signed
// 64-bit BigInt (negative errno on failure).
function elno_menu_syscall(id, args) {
  const chainFn =
    typeof elnino_chain_syscall === 'function'
      ? elnino_chain_syscall
      : typeof window !== 'undefined' && typeof window.elnino_chain_syscall === 'function'
        ? window.elnino_chain_syscall
        : null;
  if (chainFn) {
    return chainFn(
      id,
      args[0] === undefined ? 0 : args[0],
      args[1] === undefined ? 0 : args[1],
      args[2] === undefined ? 0 : args[2],
      args[3] === undefined ? 0 : args[3],
      args[4] === undefined ? 0 : args[4],
      args[5] === undefined ? 0 : args[5]
    );
  }
  if (typeof native_syscall === 'function') return native_syscall(id, args);
  throw new Error('The chain syscall helper is not ready.');
}

function elno_menu_connect() {
  let socketResult;
  try {
    socketResult = elno_menu_syscall(SYSCALL.socket, [AF_INET, SOCK_STREAM, 0]);
  } catch (socketError) {
    return -1;
  }
  if (socketResult < 0n) return -1;
  const fd = Number(socketResult);
  if (!(fd >= 0)) return -1;

  let connected = false;
  try {
    with_arena(() => {
      const enable = malloc(4);
      write32(enable, 1);
      elno_menu_syscall(SYSCALL.setsockopt, [fd, SOL_SOCKET, SO_NOSIGPIPE, enable, 4]);

      const sockaddr = malloc(16);
      write8(sockaddr, 16);
      write8(sockaddr + 1, AF_INET);
      write16(sockaddr + 2, ELNO_MENU_SOCKADDR_PORT);
      write8(sockaddr + 4, 127);
      write8(sockaddr + 5, 0);
      write8(sockaddr + 6, 0);
      write8(sockaddr + 7, 1);
      connected = elno_menu_syscall(SYSCALL.connect, [fd, sockaddr, 16]) === 0n;
    });
  } catch (connectError) {
    connected = false;
  }

  if (connected) return fd;
  try {
    elno_menu_syscall(SYSCALL.close, [fd]);
  } catch (ignoreClose) {}
  return -1;
}

async function elno_menu_wait_for_elfldr() {
  for (let attempt = 0; attempt < ELNO_MENU_CONNECT_TRIES; attempt++) {
    const fd = elno_menu_connect();
    if (fd >= 0) return fd;
    await elno_menu_sleep(ELNO_MENU_CONNECT_WAIT_MS);
  }
  return -1;
}

function elno_menu_write(fd, chunk) {
  return with_arena(() => {
    const buffer = malloc(chunk.length);
    write_buffer(buffer, chunk);
    return Number(elno_menu_syscall(SYSCALL.write, [fd, buffer, chunk.length]));
  });
}

function elno_menu_is_elf(bytes) {
  return (
    !!bytes &&
    bytes.length >= 0x1000 &&
    bytes[0] === 0x7f &&
    bytes[1] === 0x45 &&
    bytes[2] === 0x4c &&
    bytes[3] === 0x46
  );
}

// Low-memory sync XHR: ask for an ArrayBuffer instead of a text string.
// Older WebKit can refuse responseType on a sync window XHR; then this returns
// null and the caller uses the x-user-defined text path below.
function elno_menu_fetch_elf_buffer_sync(name) {
  if (typeof XMLHttpRequest === 'undefined') return null;
  try {
    const xhr = new XMLHttpRequest();
    xhr.open('GET', name, false);
    xhr.responseType = 'arraybuffer';
    xhr.send(null);
    if (xhr.status && xhr.status !== 200) return null;
    const buffer = xhr.response;
    if (!buffer || typeof buffer.byteLength !== 'number') return null;
    const bytes = new Uint8Array(buffer);
    return elno_menu_is_elf(bytes) ? bytes : null;
  } catch (bufferError) {
    return null;
  }
}

// The ElNino chain loads elfldr.elf with a synchronous XHR, so use the same
// request type for payloads. Returns null when XHR is missing or did not
// return an ELF, so the caller can fall back to fetch().
function elno_menu_fetch_elf_sync(name) {
  if (typeof XMLHttpRequest === 'undefined') return null;
  try {
    const xhr = new XMLHttpRequest();
    xhr.open('GET', name, false);
    xhr.overrideMimeType('text/plain; charset=x-user-defined');
    xhr.send(null);
    const text = xhr.responseText || '';
    if (text.length < 0x1000) return null;
    if (
      text.charCodeAt(0) !== 0x7f ||
      text.charCodeAt(1) !== 0x45 ||
      text.charCodeAt(2) !== 0x4c ||
      text.charCodeAt(3) !== 0x46
    ) {
      return null;
    }
    const bytes = new Uint8Array(text.length);
    for (let i = 0; i < text.length; i++) {
      const code = text.charCodeAt(i);
      bytes[i] = code >= 0xf780 ? code - 0xf780 + 0x80 : code & 0xff;
    }
    return bytes;
  } catch (xhrError) {
    return null;
  }
}

async function elno_menu_load_elf(name) {
  const bufferBytes = elno_menu_fetch_elf_buffer_sync(name);
  if (bufferBytes) return bufferBytes;
  const syncBytes = elno_menu_fetch_elf_sync(name);
  if (syncBytes) return syncBytes;

  const response = await fetch(name);
  if (!response || !response.ok) {
    throw new Error(
      'Could not load ' + name + ' (HTTP ' + (response ? response.status : 'no response') + ').'
    );
  }
  return new Uint8Array(await response.arrayBuffer());
}

function elno_menu_fetch_text_sync(name) {
  if (typeof XMLHttpRequest === 'undefined') return null;
  try {
    const xhr = new XMLHttpRequest();
    xhr.open('GET', name, false);
    xhr.send(null);
    if (xhr.status && xhr.status !== 200) return null;
    const text = xhr.responseText || '';
    return text ? text : null;
  } catch (xhrError) {
    return null;
  }
}

async function elno_menu_load_manifest() {
  const syncText = elno_menu_fetch_text_sync(ELNO_MENU_MANIFEST);
  if (syncText) return JSON.parse(syncText);
  const response = await fetch(ELNO_MENU_MANIFEST);
  if (!response || !response.ok) {
    throw new Error('Could not load ' + ELNO_MENU_MANIFEST + ' (HTTP ' + (response ? response.status : 'no response') + ').');
  }
  return await response.json();
}

function elno_menu_source_link(item) {
  if (!item.source) return null;
  const link = elno_menu_el('a', 'payload-source', item.sourceLabel || item.source);
  link.href = item.source;
  link.target = '_blank';
  link.rel = 'noopener';
  return link;
}

function elno_menu_card(item, offer, fw) {
  const canSend = offer === true && typeof item.file === 'string' && item.file.length > 0;
  const targetFw = fw || elno_menu_view_fw();
  const card = elno_menu_el('article', 'payload-card');
  if (typeof item.id === 'string' && item.id.length > 0) card.setAttribute('data-payload', item.id);

  const head = elno_menu_el('div', 'payload-card-head');
  const title = elno_menu_el('h4', '', item.name || 'Payload');
  if (item.version) title.appendChild(elno_menu_el('span', 'payload-ver', item.version));
  head.appendChild(title);
  if (canSend) {
    head.appendChild(elno_menu_el('span', 'payload-chip chip-ok', 'Works on ' + targetFw));
    if (item.first) head.appendChild(elno_menu_el('span', 'payload-chip chip-first', 'Send this first'));
    if (item.needsInternet) head.appendChild(elno_menu_el('span', 'payload-chip chip-warn', 'Needs internet'));
  } else {
    head.appendChild(
      elno_menu_el('span', 'payload-chip ' + (item.chip || 'chip-warn'), item.status || 'Not confirmed on ' + targetFw)
    );
  }
  card.appendChild(head);

  if (item.what) card.appendChild(elno_menu_el('p', 'payload-what', item.what));
  if (item.worksNote) card.appendChild(elno_menu_el('p', 'payload-compat', item.worksNote));
  if (canSend && item.needsInternet) {
    card.appendChild(elno_menu_el('p', 'payload-compat', 'Not saved in the offline cache. Send it while the PS5 is online.'));
  }
  if (item.detail) card.appendChild(elno_menu_el('p', 'payload-compat', item.detail));
  if (item.after) card.appendChild(elno_menu_el('p', 'payload-after', item.after));

  const actions = elno_menu_el('div', 'payload-actions');
  let resultEl = null;
  if (canSend) {
    const button = elno_menu_el('button', 'payload-send', 'Send ' + item.name);
    button.type = 'button';
    resultEl = elno_menu_el('p', 'payload-result');
    resultEl.setAttribute('role', 'status');
    button.onclick = () => {
      elno_menu_handle_send(item, button, resultEl);
    };
    actions.appendChild(button);
  }
  const link = elno_menu_source_link(item);
  if (link) actions.appendChild(link);
  card.appendChild(actions);
  if (resultEl) card.appendChild(resultEl);
  return card;
}

function elno_menu_group(title, chipClass, chipText, sub, items, offer, fw) {
  const group = elno_menu_el('div', 'payload-group');
  const heading = elno_menu_el('h3', 'payload-group-title', title);
  heading.appendChild(elno_menu_el('span', 'payload-chip ' + chipClass, chipText));
  heading.appendChild(elno_menu_el('span', 'payload-count', '(' + items.length + ')'));
  group.appendChild(heading);
  if (sub) group.appendChild(elno_menu_el('p', 'payload-group-sub', sub));
  for (let i = 0; i < items.length; i++) group.appendChild(elno_menu_card(items[i], offer === true, fw));
  return group;
}

// Render the list for the firmware the PS5 reports (14.23 until it is known).
// Payloads without a support statement for that firmware move out of the
// Works group and get no Send button. A payload whose dependency (kstuff) has
// no build for that firmware gets its own info group and no Send button.
function elno_menu_render(manifest) {
  const body = document.getElementById('payload-menu-body');
  if (!body) return;
  body.textContent = '';
  elno_menu_manifest = manifest;
  const detectedFw = elno_menu_fw();
  elno_menu_rendered_fw = detectedFw;

  const targetFw = elno_menu_view_fw();
  const supported = elno_menu_supported_fws();
  const works = manifest.works || [];
  const offered = [];
  const blocked = [];
  const otherFw = [];
  for (let i = 0; i < works.length; i++) {
    const item = works[i];
    if (!elno_menu_supports(item, targetFw)) {
      otherFw.push(elno_menu_copy_item(item, { status: 'Not confirmed on ' + targetFw, chip: 'chip-warn' }));
    } else if (!elno_menu_needs_ready(item, targetFw, manifest)) {
      blocked.push(elno_menu_copy_item(item, { status: 'Needs ' + (item.needs || 'kstuff') + ' first', chip: 'chip-warn' }));
    } else {
      offered.push(item);
    }
  }
  const unconfirmed = manifest.unconfirmed || [];
  const cannot = manifest.cannot || [];
  const notConfirmed = otherFw.concat(unconfirmed);

  const note = document.getElementById('payload-menu-note');
  if (note) {
    const parts = [];
    parts.push('ElNino supports firmware ' + supported.join(', ') + '.');
    if (detectedFw && supported.indexOf(detectedFw) === -1) {
      parts.push('Firmware ' + detectedFw + ' is not in that list yet, so the cards below show firmware ' + targetFw + '.');
    } else if (!detectedFw) {
      parts.push('The cards below show firmware ' + targetFw + ' until the page detects your PS5.');
    } else {
      parts.push('The cards below show payload support for firmware ' + targetFw + '.');
    }
    if (blocked.length > 0) {
      const names = [];
      for (let i = 0; i < blocked.length; i++) names.push(blocked[i].name);
      parts.push(
        names.join(', ') + ' needs kstuff (the fake-PKG patch), and kstuff has no build for firmware ' + targetFw + ' yet.'
      );
    }
    parts.push('Payloads marked Needs internet are not saved in the offline cache: send them while the PS5 is online.');
    if (window.__ELNO_JB_SECS) parts.push('Jailbreak time: ' + window.__ELNO_JB_SECS + ' s.');
    note.textContent = parts.join(' ');
  }

  body.appendChild(
    elno_menu_group(
      'Works on ' + targetFw,
      'chip-ok',
      'Can be sent now',
      'Tap Send to load the payload. It goes to the ELF loader on 127.0.0.1:9021 (port ' + ELNO_MENU_PORT + ') and starts on the PS5.',
      offered,
      true,
      targetFw
    )
  );
  if (blocked.length > 0) {
    body.appendChild(
      elno_menu_group(
        'Needs kstuff on ' + targetFw,
        'chip-warn',
        'Not offered yet',
        'These need kstuff (the fake-PKG patch). kstuff has no build for firmware ' + targetFw + ' yet, so they are not offered here.',
        blocked,
        false,
        targetFw
      )
    );
  }
  if (notConfirmed.length > 0) {
    body.appendChild(
      elno_menu_group(
        'Not confirmed on ' + targetFw,
        'chip-warn',
        'Unconfirmed',
        'These have no support statement for firmware ' + targetFw + ' yet. They are not offered here.',
        notConfirmed,
        false,
        targetFw
      )
    );
  }
  if (cannot.length > 0) {
    body.appendChild(
      elno_menu_group(
        'Cannot work yet',
        'chip-bad',
        'Not supported',
        'These need a newer build or a kernel patch that does not exist for 14.x yet. They are not offered here.',
        cannot,
        false,
        targetFw
      )
    );
  }
}

async function elno_menu_handle_send(item, button, resultEl) {
  if (button.disabled) return;
  // Send works only after the chain succeeded on this page. The list is on the
  // page before that, so a press before the jailbreak only shows this hint and
  // touches no socket, ELF file or arena.
  if (window.__elnino_menu_open !== true) {
    resultEl.className = 'payload-result bad';
    resultEl.textContent = 'Run the jailbreak first. Send works after the ElNino chain succeeds on this page.';
    try {
      if (typeof logger !== 'undefined' && logger && typeof logger.log === 'function') {
        logger.log('[!]', 'Payload not sent: the jailbreak has not succeeded yet.');
      }
    } catch (ignoreLog) {}
    return;
  }
  button.disabled = true;
  resultEl.className = 'payload-result';
  resultEl.textContent = 'Loading ' + item.file + '...';
  elno_menu_set_status('Sending ' + item.name + '...');
  logger.info('Payload: loading ' + item.file + '...');

  try {
    if (!elno_menu_chain_ready()) {
      throw new Error(
        'The ElNino chain is not active on this page. Restart the PS5, reload the page and run ElNino again.'
      );
    }
    // Payloads marked needsInternet are not in the offline cache. Report that
    // clearly instead of a generic download error when the PS5 is offline.
    const elnoOnline =
      typeof window !== 'undefined' && window.navigator && typeof window.navigator.onLine === 'boolean'
        ? window.navigator.onLine
        : true;
    if (item.needsInternet && elnoOnline === false) {
      throw new Error('This payload is not saved offline. Connect the PS5 to the internet and reload the page.');
    }
    let bytes;
    try {
      bytes = await elno_menu_load_elf(item.file);
    } catch (loadError) {
      if (item.needsInternet) {
        throw new Error(
          'This payload is not saved offline. Connect the PS5 to the internet and reload the page. (' +
            ((loadError && loadError.message) || loadError) +
            ')'
        );
      }
      throw loadError;
    }
    if (!elno_menu_is_elf(bytes)) {
      throw new Error(item.file + ' is not a valid ELF file.');
    }
    if (item.size && bytes.length !== item.size) {
      throw new Error(item.file + ' size mismatch (' + bytes.length + ' bytes, expected ' + item.size + ').');
    }

    // Start from a clean stage arena; the exploit is finished, so earlier
    // scratch allocations are no longer needed.
    try {
      arena_release(HEAP_OFFSET);
    } catch (ignoreArena) {}

    resultEl.textContent = 'Waiting for the ELF loader on port ' + ELNO_MENU_PORT + '...';
    const fd = await elno_menu_wait_for_elfldr();
    if (fd < 0) {
      throw new Error('The ELF loader is not listening on port ' + ELNO_MENU_PORT + '.');
    }

    logger.info('Payload: sending ' + bytes.length + ' bytes (' + item.name + ') to port ' + ELNO_MENU_PORT + '...');
    let sent = 0;
    try {
      while (sent < bytes.length) {
        const chunk = bytes.subarray(sent, Math.min(sent + ELNO_MENU_CHUNK, bytes.length));
        const written = elno_menu_write(fd, chunk);
        if (!(written > 0) || written > chunk.length) {
          throw new Error('ELF transfer failed after ' + sent + ' bytes.');
        }
        sent += written;
      }
    } finally {
      try {
        elno_menu_syscall(SYSCALL.close, [fd]);
      } catch (ignoreClose) {}
    }

    logger.info('Payload: sent ' + sent + ' bytes (' + item.name + '). ' + (item.after || ''));
    resultEl.className = 'payload-result ok';
    resultEl.textContent = 'Sent ' + sent + ' bytes. ' + (item.after || '');
    button.textContent = 'Send ' + item.name + ' again';
    elno_menu_set_status('Payload sent');
  } catch (error) {
    const message = (error && error.message) || String(error);
    logger.log('[!]', 'Payload failed: ' + message);
    resultEl.className = 'payload-result bad';
    resultEl.textContent = 'Failed: ' + message;
    elno_menu_set_status('Payload failed');
  } finally {
    button.disabled = false;
  }
}

// The userland exploit keeps a large heap groom alive: up to 256 canvases and
// one spray array of strings per P45 cycle (hundreds of 824-char strings each).
// Free all of it once the chain has succeeded, so the WebKit process has room
// for the payload download (Payload Manager is 2.8 MB).
function elno_menu_release_grooming() {
  try {
    if (typeof fr_spray !== 'undefined' && fr_spray) {
      for (let i = 0; i < fr_spray.length; i++) fr_spray[i] = [];
      fr_spray.length = 0;
    }
  } catch (ignoreSpray) {}
  try {
    if (typeof fr_keep !== 'undefined' && fr_keep) {
      for (let i = 0; i < fr_keep.length; i++) {
        const list = fr_keep[i] || [];
        for (let j = 0; j < list.length; j++) {
          try {
            if (list[j] && typeof list[j].remove === 'function') list[j].remove();
          } catch (ignoreNode) {}
        }
        fr_keep[i] = [];
      }
      fr_keep.length = 0;
    }
  } catch (ignoreKeep) {}
  try {
    if (typeof fr_ctx !== 'undefined' && fr_ctx) {
      for (let i = 1; i < fr_ctx.length; i++) {
        try {
          const node = document.getElementById('frc' + (i + 1));
          if (node && typeof node.remove === 'function') node.remove();
        } catch (ignoreCanvas) {}
        fr_ctx[i] = null;
      }
      fr_ctx.length = Math.min(fr_ctx.length, 1);
    }
  } catch (ignoreCtx) {}
  try {
    if (typeof fr_plan !== 'undefined' && fr_plan) fr_plan.length = 0;
  } catch (ignorePlan) {}
  try {
    if (typeof fr_cache !== 'undefined' && fr_cache && typeof fr_cache.clear === 'function') fr_cache.clear();
  } catch (ignoreCache) {}
}

// Show the payload menu and the payload list from the first load, also before
// the jailbreak. A Send before the chain is ready reports an error and sends
// nothing (see elno_menu_chain_ready in elno_menu_handle_send).
function elno_menu_show() {
  const menu = document.getElementById('payload-menu');
  if (menu) menu.hidden = false;
  try {
    if (document.documentElement && document.documentElement.classList) {
      document.documentElement.classList.add('menu-visible');
    }
    if (document.body && document.body.classList) {
      document.body.classList.add('menu-visible');
    }
  } catch (ignoreVisible) {}
}

// Load the payload list once at start, so it is on screen before the
// jailbreak. A failed load is retried when elnino_menu_open() runs.
let elno_menu_render_started = false;

function elno_menu_start_render() {
  if (elno_menu_render_started) return;
  elno_menu_render_started = true;
  elno_menu_load_manifest()
    .then(function (manifest) {
      elno_menu_render(manifest);
      elno_menu_refresh_fw();
      elno_menu_fw_watch();
    })
    .catch(function (error) {
      elno_menu_render_started = false;
      const message = (error && error.message) || String(error);
      const body = document.getElementById('payload-menu-body');
      if (body) body.textContent = 'Could not load the payload list: ' + message;
      try {
        if (typeof logger !== 'undefined' && logger && typeof logger.log === 'function') {
          logger.log('[!]', 'Payload menu: ' + message);
        }
      } catch (ignoreLog) {}
    });
}

// Firmware chip of the menu head. Before the chain loads the firmware files it
// reads detecting; after detection it shows the real firmware. When the
// firmware is new (or no longer supported), the cards render again for it.
function elno_menu_refresh_fw() {
  const fwEl = document.getElementById('payload-menu-fw');
  const fw = elno_menu_fw();
  const supported = elno_menu_supported_fws();
  if (fwEl) {
    fwEl.textContent = fw ? 'Your PS5: firmware ' + fw : 'Your PS5: firmware detecting...';
    const mismatch = !!fw && supported.indexOf(fw) === -1;
    if (fwEl.classList) {
      try {
        if (mismatch && typeof fwEl.classList.add === 'function') fwEl.classList.add('fw-mismatch');
        if (!mismatch && typeof fwEl.classList.remove === 'function') fwEl.classList.remove('fw-mismatch');
      } catch (ignoreClass) {}
    }
  }
  if (elno_menu_manifest && fw !== elno_menu_rendered_fw) {
    elno_menu_render(elno_menu_manifest);
  }
}

// The list renders at page load, before core.js has read the firmware from the
// user agent. main.js calls elno_menu_refresh_fw() as soon as the firmware is
// known; this short poll also covers a run that stops before that (for example
// a load error), so the cards still switch to the real firmware.
function elno_menu_fw_watch() {
  if (elno_menu_fw_timer || typeof setInterval !== 'function') return;
  let ticks = 0;
  elno_menu_fw_timer = setInterval(function () {
    ticks++;
    elno_menu_refresh_fw();
    const fw = elno_menu_fw();
    if ((fw && fw === elno_menu_rendered_fw) || ticks >= 150) {
      clearInterval(elno_menu_fw_timer);
      elno_menu_fw_timer = null;
    }
  }, 400);
}

function elnino_menu_open(result) {
  if (window.__elnino_menu_open) return;
  window.__elnino_menu_open = true;
  try {
    if (document.body && document.body.classList) {
      document.body.classList.remove('menu-visible');
      document.body.classList.add('menu-open');
    }
    if (document.documentElement && document.documentElement.classList) {
      document.documentElement.classList.remove('menu-visible');
      document.documentElement.classList.add('menu-open');
    }
    const menu = document.getElementById('payload-menu');
    if (menu) menu.hidden = false;
    elno_menu_release_grooming();

    const sub = document.getElementById('payload-menu-sub');
    if (sub) sub.textContent = (window.__ELNO_JB_SECS ? 'Jailbreak done in ' + window.__ELNO_JB_SECS + ' s. ' : 'Jailbreak done. ') + 'Choose a payload to send to the ELF loader on port 9021.';
    elno_menu_refresh_fw();
    elno_menu_set_status('Jailbroken');
    elno_menu_offline_watch();
    logger.info('Payload menu: choose a payload below.');
    // A custom script may ask for a delay before the scroll to the payload
    // menu. Without that value the scroll stays instant.
    const scrollDelay = Number(window.__ELNO_JB_SCROLL_DELAY_MS) || 0;
    const scrollToMenu = function () {
      try {
        if (menu && menu.scrollIntoView) menu.scrollIntoView({ block: 'start' });
      } catch (ignoreScroll) {}
    };
    if (scrollDelay > 0) setTimeout(scrollToMenu, scrollDelay);
    else scrollToMenu();

    // The list is rendered at page load; this retries a failed load.
    elno_menu_start_render();
    elno_menu_rgb_show();
    elno_menu_autoload_update();
    if (elno_menu_autoload_get()) elno_menu_autoload_send();
  } catch (error) {
    const message = (error && error.message) || String(error);
    try {
      logger.log('[!]', 'Payload menu failed: ' + message);
    } catch (ignoreLog) {}
  }
}

window.elnino_menu_open = elnino_menu_open;

// Auto-send Payload Manager with the same code path as the Send button. The
// ELF comes from the local offline cache; the page does not redirect.
function elno_menu_find_card(id) {
  const body = document.getElementById('payload-menu-body');
  if (!body || !body.querySelectorAll) return null;
  let cards = [];
  try {
    cards = body.querySelectorAll('.payload-card');
  } catch (ignoreQuery) {
    return null;
  }
  for (let i = 0; i < cards.length; i++) {
    if (cards[i].getAttribute && cards[i].getAttribute('data-payload') === id) return cards[i];
  }
  return null;
}

function elno_menu_find_send(card) {
  if (!card || !card.querySelectorAll) return null;
  try {
    const buttons = card.querySelectorAll('button.payload-send');
    return buttons && buttons.length ? buttons[0] : null;
  } catch (ignoreQuery) {
    return null;
  }
}

async function elno_menu_autoload_send() {
  if (window.__elnino_menu_open !== true || elno_menu_autoload_running) return;
  if (!elno_menu_autoload_get()) return;
  elno_menu_autoload_running = true;
  try {
    for (let i = 0; i < 20; i++) {
      const card = elno_menu_find_card('pldmgr');
      const send = card ? elno_menu_find_send(card) : null;
      if (send) {
        logger.info('Auto-send: Payload Manager...');
        try {
          await send.onclick();
        } catch (sendError) {
          logger.log('[!]', 'Auto-send failed: ' + ((sendError && sendError.message) || sendError));
        }
        return;
      }
      await elno_menu_sleep(150);
    }
    logger.log('[!]', 'Auto-send: Payload Manager card not found.');
  } finally {
    elno_menu_autoload_running = false;
  }
}

// ---------- Clear cache and cookies ----------
// The button sits on the page at all times (also before the jailbreak), so a
// user who gets an error can reset the site data without the payload menu.
// A page cannot delete the browser's AppCache from JavaScript, so the button
// does what a page can do: it expires the cookies it can see, clears local
// and session storage and any Cache Storage, then asks the AppCache to check
// the manifest again. A newer cache is swapped in at once. Last, the page
// reloads and skips the HTTP cache (reload(true)).
const ELNO_CLEAR_WAIT_MS = 8000;
const ELNO_CLEAR_RELOAD_MS = 500;
const ELNO_CLEAR_FLAG = 'elno_cleared';

function elno_menu_set_clear_msg(text) {
  const msg = document.getElementById('elno-clear-msg');
  if (msg) msg.textContent = text;
}

function elno_menu_clear_cookies() {
  let cleared = 0;
  try {
    const raw = document.cookie || '';
    const parts = raw.split(';');
    for (let i = 0; i < parts.length; i++) {
      const name = parts[i].split('=')[0].replace(/^\s+|\s+$/g, '');
      if (!name) continue;
      document.cookie = name + '=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
      cleared++;
    }
  } catch (ignoreCookie) {}
  return cleared;
}

function elno_menu_clear_storage() {
  let cleared = 0;
  try {
    const store = window.localStorage;
    if (store) {
      cleared += store.length || 0;
      store.clear();
    }
  } catch (ignoreLocal) {}
  try {
    const store = window.sessionStorage;
    if (store) {
      cleared += store.length || 0;
      store.clear();
    }
  } catch (ignoreSession) {}
  return cleared;
}

// Cache Storage and service workers exist on newer browsers only. The PS5
// WebKit browser has neither; there this is a safe no-op.
function elno_menu_clear_web_caches() {
  try {
    const stores = window.caches;
    if (stores && typeof stores.keys === 'function') {
      stores.keys().then(function (keys) {
        for (let i = 0; i < keys.length; i++) {
          try {
            stores.delete(keys[i]);
          } catch (ignoreDelete) {}
        }
      }, function () {});
    }
  } catch (ignoreCaches) {}
  try {
    const sw = window.navigator && window.navigator.serviceWorker;
    if (sw && typeof sw.getRegistrations === 'function') {
      sw.getRegistrations().then(function (list) {
        for (let i = 0; i < list.length; i++) {
          try {
            list[i].unregister();
          } catch (ignoreUnregister) {}
        }
      }, function () {});
    }
  } catch (ignoreSw) {}
}

function elno_menu_clear_appcache(done) {
  let cache = null;
  try {
    cache = window.applicationCache || null;
  } catch (ignoreCache) {
    cache = null;
  }
  if (!cache || typeof cache.update !== 'function' || typeof cache.addEventListener !== 'function') {
    done('none');
    return;
  }
  if (cache.status === cache.UPDATEREADY && typeof cache.swapCache === 'function') {
    try {
      cache.swapCache();
    } catch (ignoreSwap) {}
    done('updated');
    return;
  }
  let finished = false;
  let timer = null;
  function onNoUpdate() {
    finish('uptodate');
  }
  function onUpdateReady() {
    try {
      if (typeof cache.swapCache === 'function') cache.swapCache();
    } catch (ignoreSwap) {}
    finish('updated');
  }
  function onCached() {
    finish('cached');
  }
  function onError() {
    finish('error');
  }
  function onObsolete() {
    finish('obsolete');
  }
  function finish(state) {
    if (finished) return;
    finished = true;
    if (timer) {
      clearTimeout(timer);
      timer = null;
    }
    if (typeof cache.removeEventListener === 'function') {
      const pairs = [
        ['noupdate', onNoUpdate],
        ['updateready', onUpdateReady],
        ['cached', onCached],
        ['error', onError],
        ['obsolete', onObsolete],
      ];
      for (let i = 0; i < pairs.length; i++) {
        try {
          cache.removeEventListener(pairs[i][0], pairs[i][1]);
        } catch (ignoreRemove) {}
      }
    }
    done(state);
  }
  cache.addEventListener('noupdate', onNoUpdate);
  cache.addEventListener('updateready', onUpdateReady);
  cache.addEventListener('cached', onCached);
  cache.addEventListener('error', onError);
  cache.addEventListener('obsolete', onObsolete);
  if (
    (cache.status === cache.DOWNLOADING || cache.status === cache.CHECKING) &&
    typeof cache.abort === 'function'
  ) {
    try {
      cache.abort();
    } catch (ignoreAbort) {}
  }
  try {
    cache.update();
  } catch (ignoreUpdate) {
    finish('error');
    return;
  }
  timer = setTimeout(function () {
    finish('timeout');
  }, ELNO_CLEAR_WAIT_MS);
}

function elno_menu_clear_result_text(state) {
  if (state === 'updated') return 'New version saved. Reloading...';
  if (state === 'uptodate') return 'Offline cache is up to date. Reloading...';
  if (state === 'cached') return 'Offline cache saved. Reloading...';
  if (state === 'obsolete') return 'Old cache removed. Reloading...';
  if (state === 'error') return 'Site not reachable. Reloading the saved page...';
  if (state === 'timeout') return 'Cache check timed out. Reloading...';
  return 'Reloading...';
}

function elno_menu_clear_reload() {
  try {
    if (window.location && typeof window.location.reload === 'function') {
      window.location.reload(true);
      return;
    }
  } catch (ignoreReload) {}
  try {
    window.location.href = window.location.href;
  } catch (ignoreHref) {}
}

function elno_menu_clear_click() {
  const button = document.getElementById('elno-clear-cache');
  if (button && button.disabled) return;
  if (button) {
    button.disabled = true;
    button.textContent = 'Clearing...';
  }
  const cookies = elno_menu_clear_cookies();
  const stored = elno_menu_clear_storage();
  elno_menu_clear_web_caches();
  elno_menu_set_clear_msg('Cookies and site data cleared. Checking the offline cache...');
  try {
    if (typeof logger !== 'undefined' && logger && typeof logger.info === 'function') {
      logger.info('Clear cache and cookies: cookies=' + cookies + ', stored=' + stored + '.');
    }
  } catch (ignoreLog) {}
  elno_menu_clear_appcache(function (state) {
    elno_menu_set_clear_msg('Cookies and site data cleared. ' + elno_menu_clear_result_text(state));
    try {
      if (window.sessionStorage) window.sessionStorage.setItem(ELNO_CLEAR_FLAG, '1');
    } catch (ignoreFlag) {}
    setTimeout(elno_menu_clear_reload, ELNO_CLEAR_RELOAD_MS);
  });
}

function elno_menu_clear_init() {
  const button = document.getElementById('elno-clear-cache');
  if (button) button.onclick = elno_menu_clear_click;
  try {
    const store = window.sessionStorage;
    if (store && store.getItem(ELNO_CLEAR_FLAG) === '1') {
      store.removeItem(ELNO_CLEAR_FLAG);
      elno_menu_set_clear_msg('Cookies and site data cleared.');
    }
  } catch (ignoreFlag) {}
}

// ---------- Tools: reload, ELF loader check, copy logs ----------
// These buttons sit next to Clear cache and cookies. Reload retries the chain;
// Check ELF loader tests port 9021 after the jailbreak; Copy logs copies the
// log text so the user can paste it in a bug report.
function elno_menu_reload_click() {
  try {
    if (window.location && typeof window.location.reload === 'function') {
      window.location.reload();
      return;
    }
  } catch (ignoreReload) {}
  try {
    window.location.href = window.location.href;
  } catch (ignoreHref) {}
}

function elno_menu_check_loader_click() {
  if (window.__elnino_menu_open !== true) {
    elno_menu_set_clear_msg('Run the jailbreak first. The check works after the ElNino chain succeeds on this page.');
    return;
  }
  if (!elno_menu_chain_ready()) {
    elno_menu_set_clear_msg('The ElNino chain is not active on this page. Reload the page and run the jailbreak again.');
    return;
  }
  let fd = -1;
  try {
    fd = elno_menu_connect();
  } catch (checkError) {
    fd = -1;
  }
  if (fd >= 0) {
    try {
      elno_menu_syscall(SYSCALL.close, [fd]);
    } catch (ignoreClose) {}
    elno_menu_set_clear_msg('ELF loader is ready on port 9021. You can send a payload.');
    try {
      logger.info('Payload: ELF loader check: ready on port 9021.');
    } catch (ignoreLog) {}
    return;
  }
  elno_menu_set_clear_msg('ELF loader is not listening on port 9021 yet. Wait a moment and press the button again.');
  try {
    logger.info('Payload: ELF loader check: not listening on port 9021.');
  } catch (ignoreLog) {}
}

function elno_menu_logs_text() {
  const consoleEl = document.getElementById('console');
  if (!consoleEl || typeof consoleEl.textContent !== 'string') return '';
  return consoleEl.textContent;
}

// Copy without the async Clipboard API (older WebKit): a hidden textarea and
// execCommand('copy'). Returns true when the browser reports success.
function elno_menu_copy_fallback(text) {
  try {
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', 'readonly');
    if (area.style) {
      area.style.position = 'fixed';
      area.style.top = '-1000px';
    }
    document.body.appendChild(area);
    if (typeof area.select === 'function') area.select();
    let ok = false;
    if (typeof document.execCommand === 'function') ok = document.execCommand('copy') === true;
    if (area.parentNode && typeof area.parentNode.removeChild === 'function') {
      area.parentNode.removeChild(area);
    } else if (typeof area.remove === 'function') {
      area.remove();
    }
    return ok;
  } catch (copyError) {
    return false;
  }
}

function elno_menu_copy_done(ok, lines) {
  const button = document.getElementById('elno-copy-logs');
  if (button) button.disabled = false;
  if (!ok) {
    elno_menu_set_clear_msg('Could not copy the logs. Select the log text and copy it.');
    return;
  }
  elno_menu_set_clear_msg('Logs copied (' + lines + (lines === 1 ? ' line' : ' lines') + ').');
}

function elno_menu_copy_logs_click() {
  const button = document.getElementById('elno-copy-logs');
  if (button && button.disabled) return;
  const text = elno_menu_logs_text();
  let lines = 0;
  const parts = text.split(/\r?\n/);
  for (let i = 0; i < parts.length; i++) {
    if (parts[i].length > 0) lines++;
  }
  if (!lines) {
    elno_menu_set_clear_msg('No logs to copy yet.');
    return;
  }
  if (button) button.disabled = true;
  let clipboard = null;
  try {
    clipboard = window.navigator && window.navigator.clipboard;
  } catch (ignoreClip) {
    clipboard = null;
  }
  if (clipboard && typeof clipboard.writeText === 'function') {
    try {
      const pending = clipboard.writeText(text);
      if (pending && typeof pending.then === 'function') {
        pending.then(
          function () {
            elno_menu_copy_done(true, lines);
          },
          function () {
            elno_menu_copy_done(elno_menu_copy_fallback(text), lines);
          }
        );
        return;
      }
    } catch (ignoreWrite) {}
  }
  elno_menu_copy_done(elno_menu_copy_fallback(text), lines);
}

function elno_menu_tools_init() {
  const reload = document.getElementById('elno-reload');
  if (reload) reload.onclick = elno_menu_reload_click;
  const check = document.getElementById('elno-check-loader');
  if (check) check.onclick = elno_menu_check_loader_click;
  const copy = document.getElementById('elno-copy-logs');
  if (copy) copy.onclick = elno_menu_copy_logs_click;
  const autoload = document.getElementById('elno-autoload-toggle');
  if (autoload) autoload.onclick = elno_menu_autoload_click;
  elno_menu_autoload_update();
}

// ---------- Offline cache refresh ----------
// The page runs from the browser's AppCache, so a new build only applies
// after the browser has saved it. If a newer cache is already saved when the
// page starts (UPDATEREADY), swap it in and reload once before the chain
// starts, so this run uses the new build. A session flag stops a reload loop.
// Otherwise ask the browser to check the manifest now: the download runs in
// the background while the chain runs, and the next reload switches to it.
function elno_menu_auto_swap() {
  let cache = null;
  try {
    cache = window.applicationCache || null;
  } catch (ignoreCache) {
    cache = null;
  }
  if (!cache) return false;
  const KEY = 'elno_swap_done';
  try {
    if (cache.status === cache.UPDATEREADY) {
      let done = null;
      try {
        done = window.sessionStorage ? window.sessionStorage.getItem(KEY) : null;
      } catch (ignoreRead) {}
      if (done !== '1') {
        try {
          if (window.sessionStorage) window.sessionStorage.setItem(KEY, '1');
        } catch (ignoreWrite) {}
        try {
          if (typeof cache.swapCache === 'function') cache.swapCache();
        } catch (ignoreSwap) {}
        try {
          window.location.reload();
        } catch (ignoreReload) {
          try {
            window.location.href = window.location.href;
          } catch (ignoreHref) {}
        }
        return true;
      }
    }
    if (cache.status === cache.IDLE && typeof cache.update === 'function') cache.update();
  } catch (ignoreUpdate) {}
  return false;
}

if (typeof document !== 'undefined' && typeof document.getElementById === 'function') {
  elno_menu_auto_swap();
  elno_menu_clear_init();
  elno_menu_tools_init();
  elno_menu_rgb_show();
  elno_menu_show();
  elno_menu_offline_watch();
  elno_menu_start_render();
}
