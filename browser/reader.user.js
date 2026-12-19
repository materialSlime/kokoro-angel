// ==UserScript==
// @name         Kokoro local reader
// @namespace    local.kokoro.reader
// @version      1.1
// @description  Read a selection or identifiable article with local Kokoro
// @match        http://*/*
// @match        https://*/*
// @grant        GM_xmlhttpRequest
// @grant        GM_registerMenuCommand
// @connect      127.0.0.1
// @run-at       document-idle
// @noframes
// ==/UserScript==
(() => {
  'use strict';
  const token = '__TOKEN__';
  const host = document.createElement('div');
  host.style.cssText = 'all:initial;position:fixed;right:12px;bottom:12px;z-index:2147483647';
  const root = host.attachShadow({mode:'closed'});
  root.innerHTML = `<style>
    :host { all: initial; } .wrap {font:13px system-ui,sans-serif;color:#eee;background:#20232a;padding:7px;border-radius:8px;box-shadow:0 2px 12px #0008;display:flex;gap:5px;align-items:center}
    button {font:inherit;color:white;background:#454c5a;border:0;border-radius:4px;padding:6px 8px;cursor:pointer} button:hover {background:#636f80} button:focus-visible {outline:2px solid #9ae7ff;outline-offset:2px}
    .status {max-width:260px;overflow-wrap:anywhere} .status:empty {display:none}
  </style><div class="wrap"><button data-action="selection">Read selection</button><button data-action="article">Read article</button><button data-action="stop">Stop</button><button data-action="hide" title="Hide controls; press Alt+Shift+K to bring them back" aria-label="Hide Kokoro controls; press Alt Shift K to show again">Hide</button><span class="status" role="status"></span></div>`;
  document.documentElement.appendChild(host);
  const status = root.querySelector('.status');
  let selection = '';
  let hidden = false;
  function toggleControls() {
    hidden = !hidden;
    host.style.display = hidden ? 'none' : '';
    selection = '';
  }
  // The keyboard shortcut works even while the host itself is hidden.
  window.addEventListener('keydown', e => {
    if (!e.isTrusted || e.repeat || !e.altKey || !e.shiftKey || e.ctrlKey || e.metaKey || e.key.toLowerCase() !== 'k') return;
    e.preventDefault();
    toggleControls();
  }, true);
  if (typeof GM_registerMenuCommand === 'function') GM_registerMenuCommand('Show or hide Kokoro controls', toggleControls);
  root.addEventListener('pointerdown', e => { if (e.isTrusted && e.target.dataset.action === 'selection') selection = String(window.getSelection()).trim(); });
  function send(path, payload) {
    status.textContent = 'Working…';
    GM_xmlhttpRequest({method:'POST', url:'http://127.0.0.1:18765/'+path, headers:{'Content-Type':'application/json','Authorization':'Bearer '+token}, data:JSON.stringify(payload), timeout:5000,
      onload: response => { try { const result=JSON.parse(response.responseText); status.textContent = response.status === 200 ? (path === 'stop' ? 'Stopped' : 'Reading · '+result.voice) : (result.error || 'Service error'); } catch (_) { status.textContent='Unexpected service response'; } },
      onerror: () => { status.textContent='Local reader unavailable. Check the Kokoro service.'; }, ontimeout: () => { status.textContent='Local reader timed out.'; }});
  }
  function articleText() {
    const candidates = [...document.querySelectorAll('article, main, [role="main"], [itemprop="articleBody"]')];
    let best = '', bestScore = 0;
    for (const candidate of candidates) {
      const copy = candidate.cloneNode(true);
      copy.querySelectorAll('script,style,noscript,nav,footer,header,aside,form,button,[hidden],[aria-hidden="true"]').forEach(n=>n.remove());
      const paras = [...copy.querySelectorAll('p')].map(p=>p.innerText || p.textContent).map(t=>t.trim()).filter(t=>t.length>=40);
      const text = paras.join('\n\n');
      if (paras.length >= 2 && text.length > bestScore) { best=text; bestScore=text.length; }
    }
    return best;
  }
  root.addEventListener('click', e => {
    if (!e.isTrusted) return;
    const action=e.target.dataset.action;
    if (action === 'hide') return toggleControls();
    if (action === 'stop') return send('stop',{});
    if (action === 'selection') {
      const text=selection || String(window.getSelection()).trim(); selection='';
      if (!text) { status.textContent='Select some text first.'; return; }
      return send('read',{text});
    }
    if (action === 'article') {
      const text=articleText();
      if (!text) { status.textContent='No identifiable article found on this page.'; return; }
      return send('read',{text});
    }
  });
})();
