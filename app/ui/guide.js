/* 3.19.1: «Руководство» — the user guide inside the program (the same text as its PDF, app/guide.py): chapters on the
   left, the text on the right, a search over the text, and the PDF to open in any PDF program or save.
   Opened from the menu with the name, Ctrl K and Настройки → Помощь. */
(() => {
  let G = null, back = null, hits = [], hit = -1, findT = 0;
  const pw = () => window.pywebview && window.pywebview.api && window.pywebview.api.guide_pdf ? window.pywebview.api : null;
  const doc = () => $("#guideDoc");

  let pending = null;
  async function loadGuide() {
    if (!G) {
      pending = pending || api.guide().catch(e => ({ok: false, message: e.message || String(e)}));
      const g = await pending; pending = null;
      if (!g.ok) {  // not kept: the next opening asks again
        doc().innerHTML = `<div class="warn-line">${esc(g.message || "Руководство не загрузилось")}</div>`;
        $("#guideNav").innerHTML = ""; return;
      }
      G = G || g;
    }
    $("#guideVer").textContent = `${G.title} · версия ${G.version}`;
    $("#guidePdfBtns").hidden = !G.pdf;
    if (doc().dataset.ready) return;
    $("#guideNav").innerHTML = G.toc.map((c, i) => `<button type="button" data-g="${esc(c.id)}"><span>${i + 1}</span>${esc(c.title.replace(/^\d+\.\s*/, ""))}</button>`).join("");
    paint();
    doc().dataset.ready = "1";
    $$("#guideNav [data-g]").forEach(b => b.onclick = () => go(b.dataset.g));
  }
  function paint() {
    doc().innerHTML = G.html;
    doc().querySelectorAll('a[href^="#g-"]').forEach(a => a.onclick = e => { e.preventDefault(); go(a.getAttribute("href").slice(1)); });
    doc().querySelectorAll("img").forEach(img => { img.loading = "lazy"; img.decoding = "async"; });
  }
  function go(id) {
    const el = document.getElementById(id);
    if (el) doc().scrollTo({top: doc().scrollTop + el.getBoundingClientRect().top - doc().getBoundingClientRect().top - 8, behavior: "smooth"});
  }
  // the chapter in view is lit in the list on the left
  function markChapter() {
    const top = doc().getBoundingClientRect().top + 40;
    let cur = null;
    doc().querySelectorAll("h2[id]").forEach(h => { if (h.getBoundingClientRect().top <= top) cur = h.id; });
    $$("#guideNav [data-g]").forEach(b => b.classList.toggle("on", b.dataset.g === cur));
  }

  /* ------------------------------------------------------------ search */
  function find(q) {
    if (!G || !G.ok) return;
    paint(); hits = []; hit = -1;
    const words = q.trim().toLowerCase();
    $("#guideHits").textContent = "";
    if (words.length < 2) return;
    const walk = document.createTreeWalker(doc(), NodeFilter.SHOW_TEXT), nodes = [];
    let n; while ((n = walk.nextNode())) if (n.nodeValue.toLowerCase().includes(words)) nodes.push(n);
    nodes.forEach(node => {
      const text = node.nodeValue, low = text.toLowerCase(), frag = document.createDocumentFragment();
      let at = 0, i;
      while ((i = low.indexOf(words, at)) >= 0) {
        if (i > at) frag.append(text.slice(at, i));
        const m = document.createElement("mark"); m.className = "g-hit"; m.textContent = text.slice(i, i + words.length);
        frag.append(m); hits.push(m); at = i + words.length;
      }
      frag.append(text.slice(at));
      node.replaceWith(frag);
    });
    $("#guideHits").textContent = hits.length ? "" : "Не найдено";
    step(1);
  }
  function step(d) {
    if (!hits.length) return;
    if (hit >= 0) hits[hit].classList.remove("cur");
    hit = (hit + d + hits.length) % hits.length;
    const m = hits[hit]; m.classList.add("cur");
    const r = m.getBoundingClientRect(), box = doc().getBoundingClientRect();
    doc().scrollTo({top: doc().scrollTop + r.top - box.top - box.height / 3, behavior: "smooth"});
    $("#guideHits").textContent = `${hit + 1} из ${hits.length}`;
  }

  /* --------------------------------------------------------------- PDF */
  async function pdf(action) {
    const host = pw();
    if (!host) { window.open("/guide/guide.pdf", "_blank", "noopener"); return; }  // a browser on another device
    const r = await host.guide_pdf(action);
    if (!r || r.cancelled) return;
    if (!r.ok) { toast(r.message || "Не получилось", true); return; }
    if (action === "open" || action === "open_last") {
      if (r.opened) { toast("Руководство открыто в программе для PDF"); return; }
      return saved(r, "На этом компьютере не назначена программа для PDF. Файл сохранён — откройте его любой программой для PDF.");
    }
    if (action === "save") saved(r, "Файл можно открыть в любой программе для PDF, переслать или распечатать.");
  }
  function saved(r, text) {
    modal(`<div class="m-h"><h3>PDF руководства сохранён</h3><button class="x" data-close>×</button></div><div class="m-b">
      <p class="hint">${esc(text)}</p><p class="mono guide-path">${esc(r.path)}</p></div>
      <div class="m-f"><button class="btn ghost" id="gpFolder">Показать в папке</button><button class="btn ghost" id="gpOpen">Открыть</button><button class="btn" data-close>Готово</button></div>`);
    $("#gpFolder").onclick = () => pdf("folder");
    $("#gpOpen").onclick = () => { closeModal(); pdf("open_last"); };
  }

  /* -------------------------------------------------------------- open */
  function openGuide(chapter) {
    if (S.view !== "guide") back = S.view;
    $("#ucMenu").hidden = true;
    show("guide");
    if (chapter) loadGuide().then(() => go("g-" + chapter));
  }
  window.openGuide = openGuide;
  window.loadGuide = loadGuide;

  const on = (sel, fn) => { const el = $(sel); if (el) el.onclick = fn; };
  on("#ucGuide", () => openGuide());
  on("#helpGuide", () => openGuide());
  on("#helpGuidePdf", () => pdf("save"));
  on("#guideOpenPdf", () => pdf("open"));
  on("#guideSavePdf", () => pdf("save"));
  on("#guideBack", () => show(back && back !== "guide" && canView(back) ? back : firstView()));
  const f = $("#guideFind");
  if (f) {
    f.oninput = () => { clearTimeout(findT); findT = setTimeout(() => find(f.value), 250); };
    f.onkeydown = e => {
      if (e.key === "Enter") { e.preventDefault(); if (hits.length) step(e.shiftKey ? -1 : 1); else find(f.value); }
      if (e.key === "Escape" && f.value) { e.stopPropagation(); f.value = ""; find(""); }
    };
  }
  const d = doc();
  if (d) d.addEventListener("scroll", () => requestAnimationFrame(markChapter), {passive: true});
})();
