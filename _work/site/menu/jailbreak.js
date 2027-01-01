// Custom page script (not part of upstream ElNino).
//
// The real ElNino chain starts by itself when the page loads: this calls
// window.elnoStartChain (set by the inline bootstrap), which loads src/main.js
// once. The debug output stays in the upstream log console. There is no chain
// scene, no achievement toast and no state overlay.

(function () {
  'use strict';

  function start() {
    if (window.__ELNO_CHAIN_STARTED) return;
    try {
      if (typeof window.elnoStartChain === 'function') {
        window.elnoStartChain();
        return;
      }
    } catch (ignoreStart) {}
    window.__ELNO_CHAIN_STARTED = true;
    window.__ELNO_JB_T0 = Date.now();
    var script = document.createElement('script');
    script.src = 'src/main.js';
    script.async = false;
    document.body.appendChild(script);
  }

  window.elnoJailbreakInit = start;

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading' && document.addEventListener) {
      document.addEventListener('DOMContentLoaded', start);
    } else {
      start();
    }
  }
})();
