/**
 * Smart Assist v2 — Content Script (revised)
 *
 * Core architecture change:
 *  - NEVER blocks native events (no preventDefault / stopPropagation)
 *    Clicks are OBSERVED passively so dropdowns, contextual menus and modals
 *    all work normally.
 *  - Azure DevOps-aware selector strategy:
 *      aria-label > role+text > data-* > name > stable-CSS > xpath
 *      Hash-suffixed class names (e.g. item_278ff396) are stripped/ignored.
 *  - Portal / overlay awareness:
 *      bolt-portal-host, ms-Layer, Callout etc. are treated the same as the
 *      main document — clicks inside them are captured normally.
 *  - Text input dialog no longer uses a blocking overlay popup;
 *    it floats non-intrusively in the corner.
 *  - Re-record mode captures one element and auto-closes.
 */

(function () {
  'use strict';

  const SERVER   = 'http://localhost:5000';
  const WEBHOOK  = SERVER + '/webhook';
  const STATUS   = SERVER + '/status';
  const WIN_INFO = SERVER + '/window_info';

  // ── State ─────────────────────────────────────────────────────────────────
  let isRecording    = false;
  let recordingMode  = null;   // 'click' | 'input' | null
  let rerecordActive = false;
  let rerecordNodeId = null;
  let hoveredEl      = null;
  let highlightBox   = null;
  let modeBanner     = null;
  let labelToast     = null;   // non-blocking floating label prompt
  let pendingInputEl = null;   // element waiting for label
  let hasSentWindowInfo = false;

  // Debounce so rapid mousemoves don't thrash the highlight
  let highlightRaf = null;

  const COLORS = {
    click:    'rgba(124,106,247,0.30)',
    input:    'rgba(212,153,34,0.30)',
    rerecord: 'rgba(63,185,80,0.40)',
  };

  // ── Init ──────────────────────────────────────────────────────────────────
  function init() {
    createHighlight();
    // PASSIVE mouse listeners — do NOT suppress native events
    document.addEventListener('mouseover',  onMouseOver,  { capture: true, passive: true });
    document.addEventListener('mousedown',  onMouseDown,  { capture: true, passive: true });
    document.addEventListener('keydown',    onKeyDown,    { capture: true, passive: true });
    chrome.runtime.onMessage.addListener(onMessage);
    setInterval(syncState, 800);
  }

  // ── Server sync ───────────────────────────────────────────────────────────
  async function syncState() {
    try {
      const res = await fetch(STATUS, { signal: AbortSignal.timeout(1200) });
      if (!res.ok) { resetState(); return; }
      const d = await res.json();

      setRecording(d.is_recording, d.mode);

      const rr = d.rerecord || {};
      if (rr.active && !rerecordActive) {
        rerecordActive = true;
        rerecordNodeId = rr.node_id;
        showBanner('Re-record mode  —  click the element to replace', '#3fb950');
      } else if (!rr.active && rerecordActive) {
        rerecordActive = false;
        rerecordNodeId = null;
        hideBanner(); hideHighlight();
      }

      if (d.is_recording && !hasSentWindowInfo) {
        hasSentWindowInfo = true;
        reportWindowSize();
      }
      if (!d.is_recording) hasSentWindowInfo = false;

    } catch (_) { resetState(); }
  }

  function resetState() {
    setRecording(false, null);
  }

  function setRecording(active, mode) {
    isRecording   = active;
    recordingMode = mode;
    if (!active && !rerecordActive) {
      hideHighlight(); hideBanner(); dismissLabelToast();
    } else if (active) {
      const text = mode === 'click'
        ? 'Click mode  —  hover + click any element'
        : mode === 'input'
        ? 'Input mode  —  click any input / dropdown / checkbox / radio'
        : 'Recording  —  choose Click or Input mode in the app';
      const color = mode === 'click' ? '#7c6af7'
                  : mode === 'input' ? '#d29922'
                  : '#6c7086';
      showBanner(text, color);
    }
  }

  function reportWindowSize() {
    fetch(WIN_INFO, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ width: window.innerWidth, height: window.innerHeight }),
    }).catch(() => {});
  }

  // ── Highlight box ─────────────────────────────────────────────────────────
  function createHighlight() {
    highlightBox = document.createElement('div');
    highlightBox.id = '__sa_hl__';
    highlightBox.style.cssText =
      'position:fixed;pointer-events:none;z-index:2147483630;' +
      'border:2px solid;border-radius:3px;display:none;box-sizing:border-box;' +
      'transition:all 0.06s ease;';
    document.documentElement.appendChild(highlightBox);
  }

  function showHighlight(el, color) {
    if (!el || !highlightBox) return;
    if (highlightRaf) cancelAnimationFrame(highlightRaf);
    highlightRaf = requestAnimationFrame(() => {
      const r = el.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) return;
      highlightBox.style.display = 'block';
      highlightBox.style.left    = r.left + 'px';
      highlightBox.style.top     = r.top  + 'px';
      highlightBox.style.width   = r.width  + 'px';
      highlightBox.style.height  = r.height + 'px';
      highlightBox.style.backgroundColor = color;
      highlightBox.style.borderColor = color.replace(/[\d.]+\)$/, '0.9)');
    });
  }

  function hideHighlight() {
    if (highlightBox) highlightBox.style.display = 'none';
  }

  // ── Banner ────────────────────────────────────────────────────────────────
  function showBanner(text, bg) {
    hideBanner();
    modeBanner = document.createElement('div');
    modeBanner.id = '__sa_banner__';
    modeBanner.style.cssText =
      'position:fixed;top:0;left:0;right:0;z-index:2147483647;' +
      'background:' + bg + ';color:#fff;font-family:Segoe UI,Arial,sans-serif;' +
      'font-size:12px;font-weight:600;text-align:center;padding:5px 12px;' +
      'pointer-events:none;';
    modeBanner.textContent = text;
    document.documentElement.appendChild(modeBanner);
  }
  function hideBanner() {
    if (modeBanner) { modeBanner.remove(); modeBanner = null; }
  }

  // ── Input type detection ──────────────────────────────────────────────────
  function detectInputType(el) {
    const tag  = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    const role = (el.getAttribute('role') || '').toLowerCase();

    if (tag === 'select') return 'select';
    if (tag === 'textarea') return 'text';
    if (type === 'checkbox') return 'checkbox';
    if (type === 'radio') return 'radio';
    // Azure DevOps contextual menus / combo boxes exposed via ARIA
    if (role === 'option' || role === 'menuitemcheckbox' || role === 'menuitemradio')
      return 'select';
    if (role === 'combobox' || role === 'listbox') return 'select';
    if (tag === 'input') return 'text';
    if (el.isContentEditable) return 'text';
    return 'text';
  }

  function isInputElement(el) {
    const tag  = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    const role = (el.getAttribute('role') || '').toLowerCase();
    const textInputRoles = ['textbox','combobox','spinbutton','searchbox'];
    const selectRoles    = ['option','listbox','menuitemcheckbox','menuitemradio'];
    if (tag === 'select' || tag === 'textarea') return true;
    if (tag === 'input' && type !== 'submit' && type !== 'button' && type !== 'image') return true;
    if (el.isContentEditable) return true;
    if (textInputRoles.includes(role) || selectRoles.includes(role)) return true;
    return false;
  }

  // ── Hover highlight (passive, no DOM blocking) ────────────────────────────
  function onMouseOver(e) {
    const active = isRecording || rerecordActive;
    if (!active) return;
    if (labelToast) return;   // don't shift highlight while dialog is open

    const el = e.target;
    if (!el || isOurUI(el)) return;
    if (el === hoveredEl) return;
    hoveredEl = el;

    if (rerecordActive) { showHighlight(el, COLORS.rerecord); return; }
    if (!recordingMode) { hideHighlight(); return; }
    if (recordingMode === 'input' && !isInputElement(el)) { hideHighlight(); return; }

    showHighlight(el, recordingMode === 'input' ? COLORS.input : COLORS.click);
  }

  // ── Click capture (passive — does NOT block the native click) ─────────────
  function onMouseDown(e) {
    const active = isRecording || rerecordActive;
    if (!active) return;

    const el = e.target;
    if (!el || isOurUI(el)) return;

    // Re-record: grab ONE element then stop
    if (rerecordActive) {
      captureElement(el, null, rerecordNodeId);
      return;
    }

    if (!recordingMode) return;

    if (recordingMode === 'click') {
      captureElement(el, null, null);
      return;
    }

    // Input mode
    if (!isInputElement(el)) return;

    const itype = detectInputType(el);
    if (itype === 'text') {
      // Show non-blocking floating label prompt AFTER the native click lands
      setTimeout(() => showLabelToast(el, itype), 50);
    } else {
      // For selection types: capture options immediately; ask for label via toast
      // We give 300ms for the native interaction to finish first
      setTimeout(() => showLabelToast(el, itype), 300);
    }
  }

  function isOurUI(el) {
    const id = el.id || '';
    return id.startsWith('__sa_') ||
           (el.closest && (
             el.closest('#__sa_hl__') ||
             el.closest('#__sa_banner__') ||
             el.closest('#__sa_toast__')
           ));
  }

  // ── Non-blocking floating label toast ────────────────────────────────────
  function showLabelToast(el, inputType) {
    dismissLabelToast();
    pendingInputEl = el;

    // Guess label from DOM
    const guessed = guessLabel(el);

    labelToast = document.createElement('div');
    labelToast.id = '__sa_toast__';
    labelToast.style.cssText =
      'position:fixed;bottom:20px;right:20px;z-index:2147483647;' +
      'background:#2a2a3e;border:2px solid #7c6af7;border-radius:10px;' +
      'padding:14px 18px;min-width:280px;max-width:360px;' +
      'box-shadow:0 8px 24px rgba(0,0,0,0.6);' +
      'font-family:Segoe UI,Arial,sans-serif;font-size:13px;color:#cdd6f4;';

    const badge = inputType === 'select'   ? 'SELECT / MENU'
                : inputType === 'radio'    ? 'RADIO'
                : inputType === 'checkbox' ? 'CHECKBOX'
                : 'TEXT INPUT';
    const badgeColor = inputType === 'select' ? '#3fb950'
                     : inputType === 'radio'  ? '#d29922'
                     : inputType === 'checkbox' ? '#f0883e'
                     : '#58a6ff';

    labelToast.innerHTML =
      '<div style="display:flex;align-items:center;gap:8px;margin-bottom:10px;">' +
        '<span style="background:' + badgeColor + ';color:#0d1117;font-size:10px;' +
              'font-weight:700;padding:2px 7px;border-radius:4px;">' + badge + '</span>' +
        '<span style="color:#6c7086;font-size:11px;">Label this field</span>' +
        '<span id="__sa_dismiss__" style="margin-left:auto;cursor:pointer;' +
              'color:#6c7086;font-size:16px;line-height:1;">x</span>' +
      '</div>' +
      '<input id="__sa_label_inp__" type="text" value="' + escAttr(guessed) + '" ' +
             'placeholder="e.g. Work Type" autocomplete="off" ' +
             'style="width:100%;padding:8px;background:#45475a;color:#cdd6f4;' +
                    'border:1px solid #6c7086;border-radius:6px;' +
                    'font-size:12px;box-sizing:border-box;outline:none;">' +
      '<div style="display:flex;gap:8px;margin-top:10px;">' +
        '<button id="__sa_skip__" ' +
                'style="flex:1;padding:6px;background:#45475a;color:#cdd6f4;' +
                       'border:none;border-radius:6px;cursor:pointer;font-size:11px;">Skip</button>' +
        '<button id="__sa_capture__" ' +
                'style="flex:2;padding:6px;background:#7c6af7;color:#fff;' +
                       'border:none;border-radius:6px;cursor:pointer;' +
                       'font-size:11px;font-weight:700;">Capture  (Enter)</button>' +
      '</div>';

    document.documentElement.appendChild(labelToast);

    const inp = document.getElementById('__sa_label_inp__');
    // Don't auto-focus — it would steal focus from the page's own dropdowns
    // Instead just make it easy to click into
    setTimeout(() => { if (inp) inp.focus(); }, 80);

    function doCapture() {
      const label = (inp ? inp.value.trim() : '') || 'Unnamed Field';
      dismissLabelToast();
      captureElement(el, label, null);
    }
    function doSkip() { dismissLabelToast(); }

    document.getElementById('__sa_capture__').addEventListener('mousedown', e => {
      e.stopPropagation();
      doCapture();
    });
    document.getElementById('__sa_skip__').addEventListener('mousedown', e => {
      e.stopPropagation();
      doSkip();
    });
    document.getElementById('__sa_dismiss__').addEventListener('mousedown', e => {
      e.stopPropagation();
      doSkip();
    });
    inp.addEventListener('keydown', ev => {
      if (ev.key === 'Enter') { ev.stopPropagation(); doCapture(); }
      if (ev.key === 'Escape') { ev.stopPropagation(); doSkip(); }
    });
  }

  function dismissLabelToast() {
    if (labelToast) { labelToast.remove(); labelToast = null; }
    pendingInputEl = null;
  }

  // ── Smart label guesser ───────────────────────────────────────────────────
  function guessLabel(el) {
    // 1. aria-label
    if (el.getAttribute('aria-label')) return el.getAttribute('aria-label').trim();
    // 2. placeholder
    if (el.placeholder) return el.placeholder.trim();
    // 3. <label for="id">
    if (el.id) {
      const lbl = document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
      if (lbl) return lbl.textContent.trim();
    }
    // 4. ancestor <label>
    const aLbl = el.closest('label');
    if (aLbl) return aLbl.textContent.trim().slice(0, 60);
    // 5. preceding sibling / parent text
    const parent = el.parentElement;
    if (parent) {
      // look for a label-like sibling before this element
      for (const sib of parent.children) {
        if (sib === el) break;
        const tag = sib.tagName.toLowerCase();
        if (tag === 'label' || tag === 'span' || tag === 'div') {
          const t = sib.textContent.trim();
          if (t && t.length < 60) return t;
        }
      }
    }
    // 6. name attribute
    if (el.name) return el.name;
    // 7. text content (for buttons acting as menu items)
    const txt = el.textContent ? el.textContent.trim().slice(0, 60) : '';
    if (txt) return txt;
    return '';
  }

  // ── Option capture for selection-type inputs ──────────────────────────────
  function captureOptions(el) {
    const tag  = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    const role = (el.getAttribute('role') || '').toLowerCase();

    // Native <select>
    if (tag === 'select') {
      const options = Array.from(el.options).map(o => ({
        value: o.value, text: o.text.trim(),
      }));
      return { options, selected_option: el.value };
    }

    // Native radio group
    if (type === 'radio') {
      const name = el.getAttribute('name');
      const radios = name
        ? Array.from(document.querySelectorAll('input[type="radio"][name="' + CSS.escape(name) + '"]'))
        : [el];
      const options = radios.map(r => {
        const lblEl = r.id
          ? document.querySelector('label[for="' + CSS.escape(r.id) + '"]')
          : r.closest('label');
        return { value: r.value, text: (lblEl ? lblEl.textContent.trim() : r.value) };
      });
      const checked = radios.find(r => r.checked);
      return { options, selected_option: checked ? checked.value : el.value };
    }

    // Native checkbox
    if (type === 'checkbox') {
      const lbl = el.id
        ? document.querySelector('label[for="' + CSS.escape(el.id) + '"]')
        : el.closest('label');
      const name = (lbl ? lbl.textContent.trim() : el.name || 'Option');
      return {
        options: [
          { value: 'true',  text: name + ' (Checked)' },
          { value: 'false', text: name + ' (Unchecked)' },
        ],
        selected_option: el.checked ? 'true' : 'false',
      };
    }

    // Azure DevOps / ARIA contextual menus
    // The clicked element may be an <li role="presentation"> or <button role="menuitem">
    // Walk up to find the containing menu and harvest siblings
    if (role === 'option' || role === 'menuitemcheckbox' || role === 'menuitemradio') {
      const listEl = el.closest('[role="listbox"],[role="menu"],[role="menubar"]');
      if (listEl) {
        const items = Array.from(listEl.querySelectorAll('[role="option"],[role="menuitem"],[role="menuitemcheckbox"],[role="menuitemradio"]'));
        const options = items.map(item => ({
          value: item.getAttribute('data-value') || item.getAttribute('aria-label') || item.textContent.trim(),
          text:  item.getAttribute('aria-label') || item.textContent.trim(),
        }));
        const current = el.getAttribute('aria-label') || el.textContent.trim();
        return { options, selected_option: current };
      }
    }

    // Generic Azure DevOps contextual menus — harvest the visible menu list
    // The menu is usually a <ul class="ms-ContextualMenu-list"> or similar
    const menuList = el.closest('ul[role="menu"],ul[class*="ContextualMenu"],ul[class*="contextualMenu"]');
    if (menuList) {
      const items = Array.from(menuList.querySelectorAll('li[role="presentation"],li[role="menuitem"]'));
      const options = items.map(li => {
        const btn = li.querySelector('button,a,[role="menuitem"]');
        const text = btn ? (btn.getAttribute('aria-label') || btn.textContent.trim())
                         : li.textContent.trim();
        return { value: text, text };
      });
      const clickedText = el.closest('li')
        ? (el.closest('li').textContent.trim())
        : el.textContent.trim();
      return { options, selected_option: clickedText };
    }

    return { options: [], selected_option: null };
  }

  // ── Capture and send ──────────────────────────────────────────────────────
  function captureElement(el, label, rerecordId) {
    const inputType = label !== null ? detectInputType(el) : null;
    const { options, selected_option } = (inputType && inputType !== 'text')
      ? captureOptions(el) : { options: [], selected_option: null };

    const metadata = {
      selectors:      buildSelectors(el),
      tag_name:       el.tagName.toLowerCase(),
      text_content:   (el.textContent || '').trim().slice(0, 120),
      bounding_rect:  (function() {
        const r = el.getBoundingClientRect();
        return { x: r.x, y: r.y, width: r.width, height: r.height };
      })(),
      page_url:       window.location.href,
      input_label:    label,
      input_type:     inputType,
      options:        options,
      selected_option: selected_option,
      mode:           recordingMode,
    };
    if (rerecordId) metadata.rerecord_node_id = rerecordId;

    // Flash highlight to confirm capture
    showHighlight(el, rerecordId ? COLORS.rerecord
                 : recordingMode === 'input' ? COLORS.input : COLORS.click);
    setTimeout(hideHighlight, 500);

    sendWebhook(metadata);
  }

  // ── Smart selector builder ────────────────────────────────────────────────
  /**
   * Priority for Azure DevOps:
   * 1. ID (if it doesn't look dynamic)
   * 2. aria-label (very stable in DevOps)
   * 3. name attribute
   * 4. data-* attributes
   * 5. role + text content XPath
   * 6. Stable CSS (no hash-suffixed classes)
   * 7. Full XPath as fallback
   */
  function buildSelectors(el) {
    const id       = el.id && !isDynamicId(el.id)    ? el.id    : null;
    const name     = el.getAttribute('name')         || null;
    const ariaLbl  = el.getAttribute('aria-label')   || null;
    const ariaDesc = el.getAttribute('aria-describedby') || null;
    const role     = el.getAttribute('role')         || null;
    const dataId   = el.getAttribute('data-id') || el.getAttribute('data-automation-id') || null;
    const rawCls   = el.className                    || null;
    const stableCls = rawCls ? filterStableClasses(rawCls) : null;
    const tag = el.tagName.toLowerCase();

    return {
      id:           id,
      aria_label:   ariaLbl,
      name:         name,
      data_id:      dataId,
      role:         role,
      xpath:        buildXPath(el, id, ariaLbl, name, role),
      css_selector: buildCSS(el, id, ariaLbl, name, stableCls),
      dom_path:     buildDOMPath(el),
      class:        stableCls,
      text_content: (el.textContent || '').trim().slice(0, 80),
      tag_name:     tag,
    };
  }

  /** IDs that are stable vs. those that are dynamically generated */
  function isDynamicId(id) {
    // e.g. "container-55", "list-57", "root_278ff396" — numeric suffixes or hash suffixes
    return /[-_][0-9a-f]{6,}$/i.test(id) ||
           /^\d/.test(id) ||
           /(container|root|list|item|node|popup|layer|callout)[-_]\d+$/i.test(id);
  }

  /** Strip hash-suffixed class tokens (e.g. "itemLink_278ff396") */
  function filterStableClasses(classStr) {
    const stable = classStr.split(/\s+/).filter(c => {
      if (!c) return false;
      // Keep if it does NOT look like SomeClass_<hex> or SomeClass_<num>
      if (/_[0-9a-f]{5,}$/i.test(c)) return false;
      return true;
    });
    return stable.length ? stable.slice(0, 3).join(' ') : null;
  }

  function buildXPath(el, id, ariaLabel, name, role) {
    const tag = el.tagName.toLowerCase();

    // 1. Stable ID
    if (id) return '//' + tag + '[@id="' + esc(id) + '"]';

    // 2. aria-label (most reliable for Azure DevOps)
    if (ariaLabel) return '//' + tag + '[@aria-label="' + esc(ariaLabel) + '"]';

    // 3. name attribute
    if (name) return '//' + tag + '[@name="' + esc(name) + '"]';

    // 4. role + text content for menu items
    if (role && (role === 'menuitem' || role === 'option' || role === 'button')) {
      const txt = (el.textContent || '').trim().slice(0, 50);
      if (txt) return '//' + tag + '[@role="' + role + '" and contains(text(),"' + esc(txt) + '")]';
    }

    // 5. data-id / data-automation-id
    const dataId = el.getAttribute('data-id') || el.getAttribute('data-automation-id');
    if (dataId) return '//*[@data-id="' + esc(dataId) + '" or @data-automation-id="' + esc(dataId) + '"]';

    // 6. text content for buttons/links
    const txt = (el.textContent || '').trim().slice(0, 40);
    if (txt && (tag === 'button' || tag === 'a' || tag === 'li')) {
      return '//' + tag + '[contains(normalize-space(.),"' + esc(txt) + '")]';
    }

    // 7. Structural XPath
    return buildStructuralXPath(el);
  }

  function buildCSS(el, id, ariaLabel, name, stableClass) {
    const tag = el.tagName.toLowerCase();
    if (id)         return '#' + CSS.escape(id);
    if (ariaLabel)  return tag + '[aria-label="' + esc(ariaLabel) + '"]';
    if (name)       return tag + '[name="' + esc(name) + '"]';
    if (stableClass) {
      const cls = stableClass.trim().split(/\s+/)[0];
      if (cls) return tag + '.' + CSS.escape(cls);
    }
    return tag;
  }

  function buildStructuralXPath(el) {
    if (el.id && !isDynamicId(el.id)) return '//*[@id="' + esc(el.id) + '"]';
    let path = '';
    let cur = el;
    while (cur && cur.tagName && cur !== document.documentElement) {
      const tag    = cur.tagName.toLowerCase();
      const parent = cur.parentElement;
      if (!parent) break;
      const sibs = Array.from(parent.children).filter(c => c.tagName === cur.tagName);
      const idx  = sibs.indexOf(cur) + 1;
      path = '/' + tag + (sibs.length > 1 ? '[' + idx + ']' : '') + path;
      // Anchor at a stable ID to keep xpath short
      if (parent.id && !isDynamicId(parent.id)) {
        path = '//*[@id="' + esc(parent.id) + '"]' + path;
        return path;
      }
      cur = parent;
    }
    return '/html/body' + path;
  }

  function buildDOMPath(el) {
    const parts = [];
    let cur = el;
    while (cur && cur.tagName && cur !== document.documentElement) {
      const tag    = cur.tagName.toLowerCase();
      const parent = cur.parentElement;
      if (!parent) break;
      const idx = Array.from(parent.children).indexOf(cur);
      parts.unshift(tag + '[' + idx + ']');
      cur = parent;
    }
    return parts.join('.');
  }

  function esc(s) { return (s || '').replace(/"/g, '\\"'); }
  function escAttr(s) {
    return (s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;')
                    .replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  }

  // ── Keyboard handler ──────────────────────────────────────────────────────
  function onKeyDown(e) {
    if (e.key === 'Escape' && labelToast) dismissLabelToast();
  }

  // ── Webhook ───────────────────────────────────────────────────────────────
  function sendWebhook(data) {
    fetch(WEBHOOK, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }).catch(() => {});
  }

  // ── Workflow execution ────────────────────────────────────────────────────
  async function executeWorkflow(assistantName, inputValues) {
    inputValues = inputValues || {};
    try {
      const res = await fetch(SERVER + '/workflow/' + assistantName);
      if (!res.ok) throw new Error('Workflow not found');
      const wf = await res.json();
      const actions = wf.actions || [];

      showBanner('Running ' + assistantName + ' (' + actions.length + ' steps)', '#7c6af7');

      for (let i = 0; i < actions.length; i++) {
        const action = actions[i];
        showBanner('[' + (i+1) + '/' + actions.length + '] ' + (action.description || action.type), '#7c6af7');

        if (action.type === 'wait') { await sleep(action.ms || 1000); continue; }

        const el = await waitForElement(action.selectors || {}, 15000);
        if (!el) {
          showBanner('Element not found at step ' + (i+1), '#f85149');
          await sleep(3000); hideBanner(); return;
        }

        showHighlight(el, 'rgba(88,166,255,0.4)');
        await executeAction(el, action, inputValues);
        hideHighlight();
        await sleep(600);
      }

      showBanner('Workflow complete!', '#3fb950');
      await sleep(2500);
      hideBanner();

    } catch(err) {
      showBanner('Error: ' + err.message, '#f85149');
      await sleep(3000); hideBanner();
    }
  }

  async function executeAction(el, action, inputValues) {
    const itype = action.input_type || 'text';
    const label = action.label || '';

    if (action.type === 'click') {
      el.click();
      await sleep(800);
      return;
    }

    if (action.type !== 'input') return;

    if (itype === 'text') {
      const val = inputValues[label] || '';
      el.focus();
      // Clear existing value
      el.value = '';
      el.dispatchEvent(new Event('input', { bubbles: true }));
      // Type character by character for React/Angular controlled inputs
      for (const ch of val) {
        el.value += ch;
        el.dispatchEvent(new InputEvent('input', { bubbles: true, data: ch }));
        await sleep(20);
      }
      el.dispatchEvent(new Event('change', { bubbles: true }));

    } else if (itype === 'select') {
      // Native select
      if (el.tagName.toLowerCase() === 'select') {
        const sel = action.selected_option;
        const opt = Array.from(el.options).find(o => o.value === sel || o.text === sel);
        if (opt) el.value = opt.value;
        el.dispatchEvent(new Event('change', { bubbles: true }));
      } else {
        // ARIA / contextual menu: click the element to open, then find and click the option
        el.click();
        await sleep(600);
        // Try to find the specific option in the resulting menu
        const sel = action.selected_option;
        if (sel) {
          const optEl = await waitForAnyElement([
            '[role="option"][aria-label="' + esc(sel) + '"]',
            '[role="menuitem"][aria-label="' + esc(sel) + '"]',
            'li[role="presentation"] button',  // generic fallback
          ], 4000, sel);
          if (optEl) { optEl.click(); await sleep(500); }
        }
      }

    } else if (itype === 'radio') {
      const sel  = action.selected_option;
      const name = (action.selectors || {}).name;
      const radioSel = name
        ? 'input[type="radio"][name="' + esc(name) + '"][value="' + esc(sel) + '"]'
        : 'input[type="radio"][value="' + esc(sel) + '"]';
      const radio = document.querySelector(radioSel);
      if (radio) radio.click(); else el.click();

    } else if (itype === 'checkbox') {
      const desired = action.selected_option === 'true' || action.selected_option === true;
      if (el.checked !== desired) el.click();
    }
  }

  /**
   * Wait for an element matching any of the given CSS selectors.
   * If textFilter is provided, also checks textContent.
   */
  async function waitForAnyElement(selectors, timeout, textFilter) {
    const deadline = Date.now() + timeout;
    while (Date.now() < deadline) {
      for (const sel of selectors) {
        try {
          const candidates = Array.from(document.querySelectorAll(sel));
          for (const c of candidates) {
            if (!textFilter) return c;
            if (c.textContent.trim().includes(textFilter) ||
                (c.getAttribute('aria-label') || '').includes(textFilter)) return c;
          }
        } catch(_) {}
      }
      await sleep(150);
    }
    return null;
  }

  async function waitForElement(selectors, timeout) {
    const deadline = Date.now() + timeout;
    const tries = [
      () => selectors.id        && !isDynamicId(selectors.id) && document.getElementById(selectors.id),
      () => selectors.aria_label && safeQ('[aria-label="' + esc(selectors.aria_label) + '"]'),
      () => selectors.name      && safeQ('[name="' + esc(selectors.name) + '"]'),
      () => selectors.data_id   && safeQ('[data-id="' + esc(selectors.data_id) + '"],[data-automation-id="' + esc(selectors.data_id) + '"]'),
      () => selectors.css_selector && safeQ(selectors.css_selector),
      () => selectors.xpath     && xpathFirst(selectors.xpath),
      // Text content fallback for menu items
      () => selectors.text_content && selectors.role &&
             xpathFirst('//' + (selectors.tag_name || '*') +
               '[@role="' + selectors.role + '" and contains(normalize-space(.),"' +
               esc(selectors.text_content.slice(0,40)) + '")]'),
    ];
    while (Date.now() < deadline) {
      for (const fn of tries) {
        try { const el = fn(); if (el) return el; } catch(_) {}
      }
      await sleep(200);
    }
    return null;
  }

  function safeQ(sel) {
    try { return document.querySelector(sel); } catch(_) { return null; }
  }
  function xpathFirst(expr) {
    try {
      const r = document.evaluate(expr, document, null,
                  XPathResult.FIRST_ORDERED_NODE_TYPE, null);
      return r.singleNodeValue;
    } catch(_) { return null; }
  }
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  // ── Message handler ────────────────────────────────────────────────────────
  function onMessage(msg, _sender, sendResp) {
    switch (msg.action) {
      case 'startRecording': setRecording(true,  null); break;
      case 'stopRecording':  setRecording(false, null); break;
      case 'setMode':        recordingMode = msg.mode;  break;
      case 'getStatus':
        sendResp({ isRecording, mode: recordingMode, rerecordActive }); return;
      case 'executeWorkflow':
        executeWorkflow(msg.assistant, msg.inputValues || {})
          .then(() => sendResp({ ok: true }))
          .catch(e  => sendResp({ ok: false, error: e.message }));
        return true;
    }
    sendResp({ ok: true });
    return true;
  }

  // ── Boot ──────────────────────────────────────────────────────────────────
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

})();