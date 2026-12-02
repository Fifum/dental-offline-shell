"use strict";
/* 3.25 Our own list for every <select> of the program (styles-select.css).
   The list a <select> opened was the one of Windows (WebView2): black in the dark theme, a light grey bar on the chosen
   item, long items cut — nothing like the rest of the program. Now every <select> opens this list instead: the theme's card
   (white, graphite in the dark), its corners and shadow, a soft highlight under the mouse and the keys, the chosen item
   with a check, long items wrapped instead of cut, opened upwards when there is no room below, scrolled when long.
   The <select> stays the field: the value, `input` and `change` are its own (a choice sets selectedIndex and fires both, as
   a person's choice does), so the screens and their code did not change. One listener on the page serves every select,
   the ones drawn later too. The keys: ↑ ↓ Home End PgUp PgDn move, Enter or Space choose, Esc closes, letters find an item
   by its first letters (Space, Alt+↓ or F4 open the list from the field).
   Not for: a list of several lines (multiple, size > 1), a select under [data-native], a phone or a tablet (no mouse: its
   own picker is easier for a finger). */
(function () {
  const doc = document;
  const CAP = 500;  // the tallest list, px: about sixteen items; a longer one scrolls
  const CHECK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.6 4.5L19 7.5"/></svg>';
  const fingerOnly = () => !!(window.matchMedia && matchMedia("(hover: none) and (pointer: coarse)").matches);
  const ours = s => !!s && s.tagName === "SELECT" && !s.multiple && !(s.size > 1) && !s.matches(":disabled")  // a disabled fieldset too
    && !s.closest("[data-native]") && !fingerOnly();
  let pop = null;   // the one list of the page
  let st = null;    // the open list: {sel, items, act, word, wordAt, at, press, keyAt, rect, n}
  let opened = 0;   // the lists opened so far: the loop that follows a field stops when its own list is gone

  function box() {
    if (pop && pop.isConnected) return pop;
    pop = doc.createElement("div");
    pop.className = "sel-pop";
    pop.id = "selPop";
    pop.setAttribute("role", "listbox");
    pop.hidden = true;
    if (typeof pop.showPopover === "function") pop.setAttribute("popover", "manual");  // above the dialogs, in the top layer
    doc.body.appendChild(pop);
    return pop;
  }

  /** The items of the select as they are now (hidden ones left out, the groups as headings). */
  function build(sel) {
    const el = box(), items = [];
    el.textContent = "";
    let grp = null;
    for (const o of sel.options) {
      const g = o.parentElement && o.parentElement.tagName === "OPTGROUP" ? o.parentElement : null;
      if (o.hidden || (g && g.hidden) || o.style.display === "none") continue;
      if (g !== grp) {
        grp = g;
        if (g && g.label) { const h = doc.createElement("div"); h.className = "sel-grp"; h.textContent = g.label; el.appendChild(h); }
      }
      const it = doc.createElement("div"), t = doc.createElement("span");
      const text = (o.label || o.text || "").replace(/\s+/g, " ").trim();
      const off = o.disabled || !!(g && g.disabled);
      it.className = "sel-opt" + (off ? " off" : "") + (text ? "" : " empty");
      it.id = "selOpt" + o.index;
      it.setAttribute("role", "option");
      it.setAttribute("aria-selected", o.index === sel.selectedIndex ? "true" : "false");
      if (off) it.setAttribute("aria-disabled", "true");
      it.innerHTML = CHECK;
      t.textContent = text || "—";
      it.appendChild(t);
      el.appendChild(it);
      items.push({el: it, i: o.index, off, text: text.toLowerCase()});
    }
    return items;
  }

  /** The list by its field: under it, or over it when there is more room above; never past the window's edges. */
  function place() {
    if (!st) return;
    const s = pop.style, M = 8, gap = 4, de = doc.documentElement, vw = de.clientWidth, vh = de.clientHeight;
    const a = st.sel.getBoundingClientRect();
    st.rect = `${a.left}|${a.top}|${a.width}|${a.height}|${vw}|${vh}`;
    s.minWidth = `${Math.max(0, Math.min(a.width, vw - 2 * M))}px`;
    s.maxWidth = `${Math.max(160, Math.min(vw - 2 * M, Math.max(a.width, 460)))}px`;
    const full = Math.min(pop.scrollHeight + (pop.offsetHeight - pop.clientHeight), CAP);
    const below = vh - a.bottom - gap - M, above = a.top - gap - M;
    const up = full > below && above > below;
    const h = Math.min(full, Math.max(96, up ? above : below));
    s.maxHeight = `${h}px`;
    const w = pop.offsetWidth;
    let left = a.left;
    if (left + w > vw - M) left = vw - M - w;
    s.left = `${Math.round(Math.max(M, left))}px`;
    s.top = `${Math.round(up ? a.top - gap - h : a.bottom + gap)}px`;
    pop.classList.toggle("up", up);
  }

  /** While the list is open it follows its field (the page scrolled, the window changed) and closes when the field is gone. */
  function follow(n) {
    if (!st || st.n !== n) return;
    const sel = st.sel;
    const a = sel.isConnected ? sel.getBoundingClientRect() : null;
    if (!a || (!a.width && !a.height) || a.bottom < 0 || a.top > doc.documentElement.clientHeight || sel.matches(":disabled")) { close(); return; }
    const vw = doc.documentElement.clientWidth, vh = doc.documentElement.clientHeight;
    if (`${a.left}|${a.top}|${a.width}|${a.height}|${vw}|${vh}` !== st.rect) place();
    requestAnimationFrame(() => follow(n));
  }

  function reveal(el, center) {
    const top = el.offsetTop, h = el.offsetHeight, view = pop.clientHeight;
    if (center) pop.scrollTop = top - (view - h) / 2;
    else if (top < pop.scrollTop + 4) pop.scrollTop = top - 5;
    else if (top + h > pop.scrollTop + view - 4) pop.scrollTop = top + h - view + 5;
  }

  function setAct(k, scroll) {
    if (!st || k < 0 || k >= st.items.length) return;
    if (st.act >= 0 && st.items[st.act]) st.items[st.act].el.classList.remove("act");
    st.act = k;
    st.items[k].el.classList.add("act");
    pop.setAttribute("aria-activedescendant", st.items[k].el.id);
    if (scroll) reveal(st.items[k].el);
  }

  /** The next item that can be chosen from `from` in the direction `d` (1 down, -1 up); `from` itself when there is none. */
  function step(from, d) {
    for (let k = from + d; k >= 0 && k < st.items.length; k += d) if (!st.items[k].off) return k;
    return from;
  }
  function pageStep(d) {
    const one = (st.items[0] && st.items[0].el.offsetHeight) || 32;
    let k = st.act, n = Math.max(1, Math.floor(pop.clientHeight / one) - 1);
    while (n-- > 0) { const j = step(k, d); if (j === k) break; k = j; }
    return k;
  }

  /** Letters typed one after another find the item that begins with them; the same letter again goes to the next such item. */
  function seek(ch) {
    const now = Date.now();
    st.word = now - st.wordAt < 900 ? st.word + ch.toLowerCase() : ch.toLowerCase();
    st.wordAt = now;
    const w = st.word, same = w.length > 1 && [...w].every(c => c === w[0]);
    const q = same ? w[0] : w, n = st.items.length, from = w.length === 1 || same ? st.act + 1 : Math.max(0, st.act);
    for (let j = 0; j < n; j++) {
      const k = (from + j + n) % n, it = st.items[k];
      if (!it.off && it.text.startsWith(q)) { setAct(k, true); return; }
    }
  }

  function open(sel) {
    close();
    const items = build(sel);
    if (!items.length) return;
    const n = ++opened;
    st = {sel, items, act: -1, word: "", wordAt: 0, at: Date.now(), press: false, keyAt: 0, rect: "", n};
    const fs = parseFloat(getComputedStyle(sel).fontSize) || 14;
    pop.style.fontSize = `${Math.max(13, Math.min(15, fs))}px`;
    pop.hidden = false;
    if (pop.hasAttribute("popover")) { try { pop.showPopover(); } catch (e) { /* already shown */ } }
    place();
    const k = items.findIndex(x => x.i === sel.selectedIndex);
    setAct(k >= 0 && !items[k].off ? k : step(-1, 1), false);
    if (st.act >= 0) reveal(items[st.act].el, true);
    sel.classList.add("sel-open");
    sel.setAttribute("aria-expanded", "true");
    sel.setAttribute("aria-controls", "selPop");
    requestAnimationFrame(() => follow(n));
  }

  function close() {
    if (!st) return;
    const sel = st.sel;
    st = null;
    if (pop.hasAttribute("popover")) { try { pop.hidePopover(); } catch (e) { /* already hidden */ } }
    pop.hidden = true;
    pop.removeAttribute("aria-activedescendant");
    sel.classList.remove("sel-open");
    sel.setAttribute("aria-expanded", "false");
  }

  /** The choice: the select's own value, and `input` + `change` only when it really changed (as a person's choice). */
  function choose(k) {
    const it = st && st.items[k];
    if (!it || it.off) return;
    const sel = st.sel;
    close();
    if (!sel.isConnected) return;
    sel.focus({preventScroll: true});
    if (sel.selectedIndex === it.i) return;
    sel.selectedIndex = it.i;
    sel.dispatchEvent(new Event("input", {bubbles: true}));
    sel.dispatchEvent(new Event("change", {bubbles: true}));
  }

  const itemAt = t => {
    const el = t && t.closest ? t.closest(".sel-opt") : null;
    return el && st ? st.items.findIndex(x => x.el === el) : -1;
  };
  const inPop = t => !!(pop && t && pop.contains(t));

  // the mouse: a press on a field opens its list instead of the one of Windows; the presses inside the list are its own
  // (stopped here, before the page's «a click outside closes the menu» of a dialog the field is in)
  addEventListener("mousedown", e => {
    if (inPop(e.target)) {
      e.preventDefault(); e.stopImmediatePropagation();
      if (e.button === 0 && st) st.press = false;
      return;
    }
    const sel = e.target && e.target.tagName === "SELECT" ? e.target : null;
    if (st && sel !== st.sel) close();
    if (e.button !== 0 || !ours(sel)) return;
    e.preventDefault();  // no list of Windows
    if (st && st.sel === sel) { close(); sel.focus({preventScroll: true}); return; }
    sel.focus({preventScroll: true});
    open(sel);
    if (st) st.press = true;
  }, true);
  // pressed on the field, let go over an item: that item (as with the list of Windows)
  addEventListener("mouseup", e => {
    if (inPop(e.target)) { e.stopImmediatePropagation(); }
    if (!st || !st.press) return;
    st.press = false;
    const k = itemAt(e.target);
    if (k >= 0 && Date.now() - st.at > 250) choose(k);
  }, true);
  for (const type of ["pointerdown", "pointerup", "dblclick", "contextmenu"]) {
    addEventListener(type, e => { if (inPop(e.target)) { e.stopImmediatePropagation(); if (type === "contextmenu") e.preventDefault(); } }, true);
  }
  addEventListener("click", e => {
    if (!inPop(e.target)) return;
    e.preventDefault(); e.stopImmediatePropagation();
    const k = itemAt(e.target);
    if (k >= 0) choose(k);
  }, true);
  addEventListener("mousemove", e => {
    if (!st || !inPop(e.target) || (!e.movementX && !e.movementY) || Date.now() - st.keyAt < 120) return;
    const k = itemAt(e.target);
    if (k >= 0 && k !== st.act && !st.items[k].off) setAct(k, false);
  }, true);

  // the keys: while the list is open every key it uses is its own (Esc does not close the dialog under it, Enter does not
  // press its button); on a closed field Space, Alt+↓ and F4 open the list, the other keys work as they always did
  addEventListener("keydown", e => {
    if (st) {
      if (!st.sel.isConnected) { close(); return; }
      const k = e.key, n = st.items.length;
      let used = true;
      if ((k === "ArrowDown" || k === "ArrowUp") && e.altKey) choose(st.act);
      else if (k === "ArrowDown") setAct(step(st.act, 1), true);
      else if (k === "ArrowUp") setAct(step(st.act, -1), true);
      else if (k === "Home") setAct(step(-1, 1), true);
      else if (k === "End") setAct(step(n, -1), true);
      else if (k === "PageDown") setAct(pageStep(1), true);
      else if (k === "PageUp") setAct(pageStep(-1), true);
      else if (k === "Enter" || k === "F4") choose(st.act);
      else if (k === " ") { if (st.word && Date.now() - st.wordAt < 900) seek(" "); else choose(st.act); }
      else if (k === "Escape") close();
      else if (k === "Tab") { close(); used = false; }
      else if (k.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) seek(k);
      else used = false;
      if (used) { e.preventDefault(); e.stopImmediatePropagation(); if (st) st.keyAt = Date.now(); }
      return;
    }
    const sel = e.target;
    if (!ours(sel)) return;
    if (e.key === " " || e.key === "F4" || (e.altKey && (e.key === "ArrowDown" || e.key === "ArrowUp"))) {
      e.preventDefault(); e.stopImmediatePropagation();
      open(sel);
    }
  }, true);

  // the focus went elsewhere, the window lost it or changed its size: the list closes (a choice is never made by itself)
  addEventListener("focusin", e => { if (st && e.target !== st.sel && !inPop(e.target)) close(); }, true);
  addEventListener("blur", e => { if (st && e.target === window) close(); });
  addEventListener("wheel", e => { if (st && !inPop(e.target)) close(); }, {capture: true, passive: true});

  /** For the tests and the screens: open a select's list, close it, the list itself. */
  window.selMenu = {open: sel => { if (ours(sel)) { sel.focus({preventScroll: true}); open(sel); } }, close, el: () => pop, isOpen: () => !!st};
})();
