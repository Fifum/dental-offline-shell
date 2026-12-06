/* The DOM checks of tools/visual_qa.py, run in the page by Playwright: (o) => {issues, n}.
   o.root     — a selector: check only inside it (a dialog, a menu, the print area); the whole page without it
   o.focus    — also focus the controls near the edge of a clipping box and look at their focus ring
   Each issue: {kind, sev, sel, text, rect, info}. sev "bug" fails the run, "warn" goes into the report only.
   kinds: clipped (text cut by an overflow:hidden box), spill (text out of its own box), truncated (an ellipsis cut a
   person's name), word-break / name-break (a word broken in the middle), ring (an outline or a ring cut by a scrolling
   box), offscreen (a dialog or a menu past the window's edge that cannot be scrolled to), hscroll (the page scrolls
   sideways), cut-window (text cut by the window's edge with nothing to scroll), dup-id (one id on two elements),
   over-ring (text that runs onto the coloured band of a ring chart), ring-caps (the segments of a ring with round caps,
   each running into the next one). */
(o) => {
  o = o || {};
  const VW = innerWidth, VH = innerHeight, TOL = 1.5;
  const root = (o.root && document.querySelector(o.root)) || document.body;
  const issues = [], seen = new Set();
  const CS = new Map();
  const cs = el => { let s = CS.get(el); if (!s) { s = getComputedStyle(el); CS.set(el, s); } return s; };
  const shown = el => el.checkVisibility ? el.checkVisibility({opacityProperty: true, visibilityProperty: true}) : el.getClientRects().length > 0;
  const px = v => parseFloat(v) || 0;
  const r4 = r => ({x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.right - r.left), h: Math.round(r.bottom - r.top)});
  const sel = el => {
    const parts = [];
    for (let e = el, i = 0; e && e.nodeType === 1 && i < 4; e = e.parentElement, i++) {
      let s = e.tagName.toLowerCase();
      if (e.id) { parts.unshift(s + "#" + e.id); break; }
      const cls = [...e.classList].filter(c => !/^(on|open|active|has-|is-|fit-)/.test(c)).slice(0, 2);
      if (cls.length) s += "." + cls.join(".");
      parts.unshift(s);
    }
    return parts.join(" > ");
  };
  const add = (kind, sev, el, text, rect, info) => {
    const s = sel(el), t = String(text || "").replace(/\s+/g, " ").trim().slice(0, 90);
    const key = kind + "|" + s + "|" + t;
    if (seen.has(key)) return null;
    seen.add(key);
    const i = {kind, sev, sel: s, text: t, rect: r4(rect), info: info || ""};
    issues.push(i);
    return i;
  };
  const clipBox = a => {
    if (a === document.documentElement || a === document.body) return {l: 0, t: 0, r: VW, b: VH};
    const r = a.getBoundingClientRect(), s = cs(a);
    const l = r.left + px(s.borderLeftWidth), t = r.top + px(s.borderTopWidth);
    return {l, t, r: l + a.clientWidth, b: t + a.clientHeight};
  };
  const scrolls = v => v === "auto" || v === "scroll";
  const chain = (from, to) => { const out = []; for (let e = from; e && e !== to.parentElement; e = e.parentElement) { const x = cs(e);
    if (x.overflowX !== "visible" || x.overflowY !== "visible" || e === to) out.push(`${e.tagName.toLowerCase()}${e.id ? "#" + e.id : ""} ${x.overflowX}/${x.overflowY}`); } return out.join(" < "); };
  const union = rs => rs.reduce((u, r) => ({left: Math.min(u.left, r.left), top: Math.min(u.top, r.top), right: Math.max(u.right, r.right), bottom: Math.max(u.bottom, r.bottom)}),
    {left: Infinity, top: Infinity, right: -Infinity, bottom: -Infinity});
  const hasBox = (el, s) => {
    if (/^(BUTTON|TD|TH|INPUT|LABEL)$/.test(el.tagName) && el.tagName !== "LABEL") return true;
    const bg = s.backgroundColor, img = s.backgroundImage;
    return (bg && bg !== "transparent" && !/rgba\([^)]*,\s*0\)$/.test(bg)) || (img && img !== "none")
      || px(s.borderLeftWidth) + px(s.borderRightWidth) + px(s.borderTopWidth) + px(s.borderBottomWidth) > 0 && s.borderStyle !== "none";
  };
  const SKIP = "script,style,noscript,textarea,select,option,optgroup,template,svg,title,[data-vqa-skip],.sr-only,.visually-hidden";
  // the viewport's own scrolling: the document scrolls when the root lets it and its content is longer
  const docS = cs(document.documentElement), bodyS = cs(document.body);
  const docScrollX = docS.overflowX !== "hidden" && bodyS.overflowX !== "hidden" && document.documentElement.scrollWidth > VW + 1;
  const docScrollY = docS.overflowY !== "hidden" && bodyS.overflowY !== "hidden" && document.documentElement.scrollHeight > VH + 1;

  /* ---------------------------------------------------------------- text: clipped, spilling, broken */
  const NAME = /^[А-ЯЁ][а-яё]+(-[А-ЯЁ][а-яё]+)?$/, INIT = /^[А-ЯЁ]\.([А-ЯЁ]\.)?$/;
  // a person's name: two to four words, each a capitalised Russian word or initials («Белова И. А.»), and nothing else
  const nameLike = t => { const w = t.trim().replace(/[,;]$/, "").split(/\s+/); return w.length >= 2 && w.length <= 4 && w.every(x => NAME.test(x) || INIT.test(x)) && NAME.test(w[0]); };
  const OKBREAK_BEFORE = /[-‐–—\/\\­,;:)\]}…·+=&]/, OKBREAK_AT = /[(\[{\/«]/;
  const range = document.createRange();
  const lineTops = rs => { const tops = []; rs.forEach(r => { if (!tops.some(t => Math.abs(t - r.top) < r.height / 2)) tops.push(r.top); }); return tops; };
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {acceptNode: n => n.data.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT});
  let n, count = 0;
  const TXT = [];  // every text checked, for the rings below
  while ((n = walker.nextNode())) {
    const p = n.parentElement;
    if (!p || p.closest(SKIP) || !shown(p)) continue;
    range.selectNodeContents(n);
    const rects = [...range.getClientRects()].filter(r => r.width > .5 && r.height > .5);
    if (!rects.length) continue;
    count++;
    const bb = union(rects), ps = cs(p), fs = px(ps.fontSize) || 13;
    const text = n.data;
    TXT.push({p, text, bb});
    // 1. cut by a box that hides its overflow, or spilling out of the box it sits in
    let spillChecked = false;
    for (let a = p; a && a !== document.documentElement; a = a.parentElement) {
      const s = cs(a);
      if (a === document.body) {
        const cut = (bb.right > VW + TOL && !docScrollX) || (bb.bottom > VH + TOL && !docScrollY);
        const vis = bb.left < VW && bb.top < VH && bb.right > 0 && bb.bottom > 0;
        if (cut && vis && !p.closest("[data-vqa-edge-ok]")) add("cut-window", "bug", p, text, bb, "text past the window's edge and the page does not scroll");
        break;
      }
      if (s.overflowX === "visible" && s.overflowY === "visible") {
        if (!spillChecked && a !== p && /absolute|fixed/.test(s.position) && !hasBox(a, s)) spillChecked = true;  // a popup's own edge
        if (!spillChecked && hasBox(a, s) && !/^(BODY|HTML|MAIN)$/.test(a.tagName)) {
          spillChecked = true;
          const r = a.getBoundingClientRect(), inline = s.display === "inline";
          const vt = Math.max(TOL, fs * .3);
          const outX = bb.left < r.left - TOL || bb.right > r.right + TOL;
          const outY = !inline && (bb.top < r.top - vt || bb.bottom > r.bottom + vt);
          if ((outX || outY) && r.width > 4 && r.height > 4 && s.position !== "fixed")
            add("spill", "bug", p, text, bb, `${outX ? "sideways" : "down"} out of ${sel(a)} (${Math.round(r.width)}×${Math.round(r.height)})`);
        }
        continue;
      }
      const cb = clipBox(a);
      const outL = bb.left < cb.l - TOL, outR = bb.right > cb.r + TOL, outT = bb.top < cb.t - TOL, outB = bb.bottom > cb.b + TOL;
      const sx = scrolls(s.overflowX), sy = scrolls(s.overflowY);
      const inter = bb.left < cb.r && bb.right > cb.l && bb.top < cb.b && bb.bottom > cb.t;
      if (!inter) break;  // hidden on purpose (a closed panel) or scrolled away
      // at or past the edge of a box that scrolls that way: part of a scrolled list (no tolerance: 1 px past still scrolls)
      if ((sx && (bb.left < cb.l + .5 || bb.right > cb.r - .5)) || (sy && (bb.top < cb.t + .5 || bb.bottom > cb.b - .5))) break;
      if (!(outL || outR || outT || outB)) { spillChecked = true; continue; }  // inside a box that clips or scrolls: that is its box
      {
        // 3.34: a box clamped to N lines (-webkit-line-clamp) ends in «…» on purpose, like text-overflow (a lesson's description)
        const ell = s.textOverflow === "ellipsis" || ps.textOverflow === "ellipsis" || (!(outL || outR) && (s.webkitLineClamp || "none") !== "none");
        if (ell) { if (nameLike(text)) add("truncated", "warn", p, text, bb, `a name cut with «…» by ${sel(a)}`); }
        else add("clipped", "bug", p, text, bb, `${outL || outR ? "sideways" : "top/bottom"} by ${sel(a)} (overflow ${s.overflowX}/${s.overflowY}); boxes: ${chain(p, a)}`);
        break;
      }
    }
    if (rects.length < 2 || lineTops(rects).length < 2) continue;
    // 2. a number on one line and its «₽», «%» or unit on the next («520 / ₽» in a narrow column)
    const U = /\d[ \u00a0\u202f](₽|%|руб\.?|шт\.?|г|кг|мл|л|мм|см|м|карп|пара|уп|упак\.?|набор|мин|ч|дн\.?|мес\.?)(?![а-яёa-z])/gi;
    let um;
    while ((um = U.exec(text))) {
      range.setStart(n, um.index); range.setEnd(n, um.index + 1);
      const a1 = range.getBoundingClientRect();
      range.setStart(n, um.index + 2); range.setEnd(n, um.index + 3);
      const b1 = range.getBoundingClientRect();
      if (a1.width && b1.width && b1.top > a1.top + a1.height / 2) {
        const from = Math.max(0, text.lastIndexOf(" ", um.index - 1) - 6);
        // «₽» and «%» are the program's own formats (a bug); a unit inside a typed name («шприц 4 г») is a warning
        add("unit-break", /[₽%]/.test(um[1]) ? "bug" : "warn", p, text.slice(from, um.index + um[0].length).trim(), {left: Math.min(a1.left, b1.left), top: a1.top, right: Math.max(a1.right, b1.right), bottom: b1.bottom},
          `«${um[0][0]}» and «${um[1]}» on two lines`);
      }
    }
    // 3. a word broken in the middle (on two lines) — names never
    const re = /\S+/g; let m;
    while ((m = re.exec(text))) {
      const w = m[0];
      if (w.length < 3) continue;
      range.setStart(n, m.index); range.setEnd(n, m.index + w.length);
      const wr = [...range.getClientRects()].filter(r => r.width > .5);
      if (wr.length < 2 || lineTops(wr).length < 2) continue;
      let at = -1, top0 = null;
      for (let i = 0; i < w.length; i++) {
        range.setStart(n, m.index + i); range.setEnd(n, m.index + i + 1);
        const cr = range.getBoundingClientRect();
        if (!cr.width) continue;
        if (top0 === null) top0 = cr.top; else if (cr.top > top0 + cr.height / 2) { at = i; break; }
      }
      if (at <= 0) continue;
      if (OKBREAK_BEFORE.test(w[at - 1]) || OKBREAK_AT.test(w[at])) continue;  // after a hyphen, a slash, a comma…
      const name = NAME.test(w.replace(/[.,;:!?»)]+$/, "")) && (nameLike(text) || p.closest(".pt-n,.gh-nm,.sh-p,#ucName,.ev>b") !== null);
      const hy = ps.hyphens === "auto";
      add(name ? "name-break" : "word-break", "bug", p, w, union(wr),
        `«${w.slice(0, at)}|${w.slice(at)}»${hy ? " (hyphens:auto)" : ""} in «${text.trim().slice(0, 60)}»`);
    }
  }

  /* ---------------------------------------------------------------- rings and outlines cut by a clipping box */
  const ringExt = s => {
    let e = 0;
    if (s.outlineStyle !== "none" && px(s.outlineWidth) > 0) e = Math.max(e, px(s.outlineWidth) + px(s.outlineOffset));
    const bs = s.boxShadow;
    if (bs && bs !== "none") {
      for (const sh of bs.split(/,(?![^(]*\))/)) {
        if (/inset/.test(sh)) continue;
        const nums = (sh.replace(/rgba?\([^)]*\)|#[0-9a-f]+|[a-z-]+\([^)]*\)/gi, "").match(/-?[\d.]+px/g) || []).map(px);
        const [x = 0, y = 0, blur = 0, spread = 0] = nums;
        if (spread >= 1 && blur <= 3) e = Math.max(e, spread + Math.max(Math.abs(x), Math.abs(y)) + blur / 2);
      }
    }
    return e;
  };
  const clipAncestor = el => {
    for (let a = el.parentElement; a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
      const s = cs(a);
      if (s.overflowX !== "visible" || s.overflowY !== "visible") return a;
    }
    return null;
  };
  const ringCheck = (el, s, how) => {
    const e = ringExt(s);
    if (e < 1) return;
    const a = clipAncestor(el);
    if (!a) return;
    const r = el.getBoundingClientRect(), cb = clipBox(a);
    if (r.width < 2 || r.height < 2) return;
    const inside = r.left >= cb.l - .5 && r.right <= cb.r + .5 && r.top >= cb.t - .5 && r.bottom <= cb.b + .5;
    if (!inside) return;
    const as = cs(a), sx = scrolls(as.overflowX), sy = scrolls(as.overflowY);
    const more = {left: sx && a.scrollLeft > 0, right: sx && a.scrollLeft + a.clientWidth < a.scrollWidth - 1,
      top: sy && a.scrollTop > 0, bottom: sy && a.scrollTop + a.clientHeight < a.scrollHeight - 1};
    const cut = [r.left - e < cb.l - .5 && "left", r.right + e > cb.r + .5 && "right", r.top - e < cb.t - .5 && "top", r.bottom + e > cb.b + .5 && "bottom"]
      .filter(x => x && !more[x]);
    if (!cut.length) return;
    const i = add("ring", "bug", el, (el.textContent || el.getAttribute("aria-label") || el.title || "").trim(),
      {left: r.left - e, top: r.top - e, right: r.right + e, bottom: r.bottom + e}, `${how} ${Math.round(e)}px cut on the ${cut.join("/")} by ${sel(a)} (outline ${s.outlineStyle} ${s.outlineWidth} ${s.outlineColor} offset ${s.outlineOffset}${el.matches(":focus-visible") ? " :focus-visible" : el.matches(":focus") ? " :focus only" : ""}${s.boxShadow !== "none" ? "; shadow " + s.boxShadow : ""})`);
    if (i && how === "focus ring") { i.focus = document.querySelectorAll("[data-vqa-f]").length; el.setAttribute("data-vqa-f", i.focus); }
  };
  document.querySelectorAll("[data-vqa-f]").forEach(e => e.removeAttribute("data-vqa-f"));
  const all = root.querySelectorAll("*");
  for (const el of all) {
    if (el.closest("svg") && el.tagName !== "svg") continue;
    const s = cs(el);
    if ((s.outlineStyle !== "none" && px(s.outlineWidth) > 0) || (s.boxShadow && s.boxShadow !== "none")) {
      if (!shown(el)) continue;
      ringCheck(el, s, "outline/ring");
    }
  }
  if (o.focus) {
    const F = "button,a[href],input:not([type=hidden]),[tabindex]:not([tabindex='-1']),summary";
    const cand = [...root.querySelectorAll(F)].filter(el => !el.disabled && shown(el) && !el.closest(SKIP)).filter(el => {
      const a = clipAncestor(el); if (!a) return false;
      const r = el.getBoundingClientRect(), cb = clipBox(a);
      if (r.width < 2) return false;
      const inside = r.left >= cb.l - .5 && r.right <= cb.r + .5 && r.top >= cb.t - .5 && r.bottom <= cb.b + .5;
      return inside && Math.min(r.left - cb.l, cb.r - r.right, r.top - cb.t, cb.b - r.bottom) < 5;
    }).slice(0, 60);
    const was = document.activeElement;
    for (const el of cand) {
      try { el.focus({preventScroll: true}); } catch (e) { continue; }
      if (document.activeElement !== el) continue;
      // a control that animates its outline would be measured at the first frame (3 px, offset 0): its end state counts
      for (const an of el.getAnimations()) { try { an.finish(); } catch (e) { /* an endless one */ } }
      ringCheck(el, getComputedStyle(el), "focus ring");
    }
    try { (was && was.focus) ? was.focus({preventScroll: true}) : document.activeElement.blur(); } catch (e) {}
    if (document.activeElement && document.activeElement !== was) document.activeElement.blur();
  }

  /* ---------------------------------------------------------------- ring charts: text on the band, segments over each other */
  // 3.33.1: «4,1 млн ₽ / общая стоимость» in the ring of «Структура стоимости» ran onto its coloured band, and its segments
  // had round caps (a rule for the icons, .eqs svg) that ran into each other. The text sat in its own box, so nothing above saw it.
  // A text and a ring count only on the same layer: the label of a dialog lies above the page's ring (the big drawing of an
  // instrument under «Изменить инструмент»), not on its band.
  const LAYER = ".modal-wrap,.modal,.ask,[role=dialog],[role=alertdialog],[role=menu],[role=listbox],[popover],.dd-menu,.sn-menu,.eqc-menu,.sel-menu,.menu,.pop,.popover,.tabs-more-menu";
  const layer = el => (el && el.closest) ? el.closest(LAYER) : null;
  for (const svg of root.querySelectorAll("svg")) {
    if (svg.closest(SKIP.replace(/(^|,)svg(,|$)/, "$1")) || !shown(svg)) continue;
    const sr = svg.getBoundingClientRect(), vb = svg.viewBox && svg.viewBox.baseVal;
    const k = vb && vb.width ? sr.width / vb.width : 1;
    const bands = [...svg.querySelectorAll("circle")].map(c => ({c, s: cs(c)})).filter(({c, s}) => s.stroke && s.stroke !== "none" && px(s.strokeWidth) > 0 && c.r.baseVal.value * k >= 15);
    if (!bands.length) continue;
    const segs = bands.filter(({s}) => s.strokeDasharray && s.strokeDasharray !== "none");
    const capped = segs.length >= 2 && segs.find(({s}) => s.strokeLinecap !== "butt");
    if (capped) add("ring-caps", "bug", svg.parentElement || svg, (svg.parentElement || svg).textContent, sr,
      `${segs.length} segments of a ring with stroke-linecap: ${capped.s.strokeLinecap} — each cap runs into the next segment`);
    for (const {c, s} of bands) {
      const r = c.getBoundingClientRect(), cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2;
      const R = c.r.baseVal.value * k, w = px(s.strokeWidth) * k / 2, rin = R - w, rout = R + w;
      const ly = layer(svg);
      for (const t of TXT) {
        const b = t.bb;
        if (layer(t.p) !== ly) continue;
        if (b.right < cx - rout || b.left > cx + rout || b.bottom < cy - rout || b.top > cy + rout) continue;
        const near = Math.hypot(Math.max(b.left - cx, 0, cx - b.right), Math.max(b.top - cy, 0, cy - b.bottom));
        const far = Math.hypot(Math.max(Math.abs(b.left - cx), Math.abs(b.right - cx)), Math.max(Math.abs(b.top - cy), Math.abs(b.bottom - cy)));
        if (far > rin + TOL && near < rout - TOL)
          add("over-ring", "bug", t.p, t.text, b, `on the band of a ring (${Math.round(rin)}–${Math.round(rout)} px from its centre; the text reaches ${Math.round(far)} px) in ${sel(svg.parentElement || svg)}`);
      }
    }
  }

  /* ---------------------------------------------------------------- dialogs and menus past the window's edge */
  const POP = ".modal,.ask,[role=dialog],[role=alertdialog],[role=menu],[role=listbox],[popover],.dd-menu,.sn-menu,.eqc-menu,.sel-menu,.menu,.pop,.popover,.tabs-more-menu";
  const reach = el => {  // can the window or a scrolling box bring the part past the edge into view?
    for (let a = el.parentElement; a; a = a.parentElement) {
      if (a === document.body || a === document.documentElement) return docScrollY || docScrollX;
      const s = cs(a);
      if ((scrolls(s.overflowY) && a.scrollHeight > a.clientHeight + 1) || (scrolls(s.overflowX) && a.scrollWidth > a.clientWidth + 1)) return true;
      if (s.position === "fixed") return false;
    }
    return false;
  };
  for (const el of root.querySelectorAll(POP)) {
    if (!shown(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    const out = [r.left < -TOL && "left", r.right > VW + TOL && "right", r.top < -TOL && "top", r.bottom > VH + TOL && "bottom"].filter(Boolean);
    if (out.length && !reach(el)) add("offscreen", "bug", el, (el.querySelector("h2,h3,b,button") || el).textContent, r, `past the ${out.join("/")} edge of ${VW}×${VH}`);
  }
  if (!o.root && document.documentElement.scrollWidth > VW + 1 && docS.overflowX !== "hidden" && bodyS.overflowX !== "hidden") {
    let wide = null;
    for (const el of document.body.querySelectorAll("*")) { const r = el.getBoundingClientRect(); if (r.right > VW + 1 && shown(el) && (!wide || r.right > wide.getBoundingClientRect().right)) wide = el; }
    add("hscroll", "bug", wide || document.body, wide ? (wide.textContent || "").trim() : "", (wide || document.body).getBoundingClientRect(),
      `the page is ${document.documentElement.scrollWidth}px wide in a window of ${VW}px`);
  }
  // 3.24.5: an id used twice in the document — $("#x") gets the first one and a screen changes another screen's element
  // («Помощник» hid the block «Голос и ИИ» of «Настройки», the links to «Касса (ККТ)» led into «Касса»). The layout is right,
  // the behaviour is broken: only this finds it.
  if (!o.root) {
    const byId = new Map();
    for (const el of document.querySelectorAll("[id]")) { if (el.id) byId.set(el.id, [...(byId.get(el.id) || []), el]); }
    for (const [id, els] of byId) {
      if (els.length > 1) add("dup-id", "bug", els[1], `#${id}`, els[1].getBoundingClientRect(),
        `id «${id}» is used ${els.length} times: ${els.map(e => sel(e.parentElement || e) + " > " + e.tagName.toLowerCase()).join(" | ").slice(0, 300)}`);
    }
  }
  return {issues, n: count};
}
