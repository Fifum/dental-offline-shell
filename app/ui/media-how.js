"use strict";
/* 3.33 «Как обрабатывать»: the clinic's own videos (filmed on a phone, 30 s – 2 min) and the instructions (PDF) of a card —
   an instrument, a set, a piece of equipment or a material. One block for all of them: the big vertical player on the left,
   the list on the right, «Загрузить видео или инструкцию» (a video goes up in pieces and is made small on this computer in
   the background: «Сжимаем видео… 46 % · было 214 МБ → станет около 20 МБ»), rename and remove. The player plays the file by
   a short-lived signed address of this computer (/media/<file>?e&s, Range); a PDF opens in the viewer of the program.
   howHtml(id) is put where the block goes, howMount(id, owner, oid, opts) fills it. owner: "equipment" | "material". */
const HOW = {};      // the blocks on the screen: id → {owner, oid, rows, sel, can, opts}
const HOW_UP = {};   // uploads in progress: upload key → {key, title, stage, pct, text, error, uid}
const HOWI = {
  play: '<svg viewBox="0 0 24 24"><path d="M7 4.5v15l12-7.5z"/></svg>',
  video: '<svg viewBox="0 0 24 24"><rect x="3.5" y="6" width="12.5" height="12" rx="2.5"/><path d="m16 10.5 4.5-2.5v8L16 13.5"/></svg>',
  doc: '<svg viewBox="0 0 24 24"><path d="M6.5 3.5h7l4 4v13h-11z"/><path d="M13.5 3.5v4h4M9 12.5h6M9 16h6"/></svg>',
  up: '<svg viewBox="0 0 24 24"><path d="M12 16V5M7.5 9.5 12 5l4.5 4.5M5 19.5h14"/></svg>',
  pen: '<svg viewBox="0 0 24 24"><path d="M5 19l1-4L16 5l3 3L9 18z"/></svg>',
  trash: '<svg viewBox="0 0 24 24"><path d="M5 7h14M10 7V4.5h4V7M7 7l1 13h8l1-13"/></svg>',
  x: '<svg viewBox="0 0 24 24"><path d="m6 6 12 12M18 6 6 18"/></svg>',
  info: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.8h.01"/></svg>',
};
const howMb = n => { const mb = (+n || 0) / 1048576; return mb >= 10 ? `${Math.round(mb)} МБ` : mb >= 0.1 ? `${mb.toLocaleString("ru-RU", {maximumFractionDigits: 1})} МБ` : `${Math.max(1, Math.round((+n || 0) / 1024))} КБ`; };
const howPages = n => n ? `${n} ${plural(n, "страница", "страницы", "страниц")}` : "";
const howShortName = s => { const p = String(s || "").trim().split(/\s+/); return p.length > 1 ? `${p[0]} ${p.slice(1).map(x => x[0] + ".").join(" ")}` : (p[0] || ""); };
const howUpKey = (owner, oid) => `${owner}:${oid}`;

/** The place of the block in a card. */
function howHtml(id, cls = "") { return `<section class="eqc-card ins-how-w ${cls}" id="${id}" hidden></section>`; }

/** Fills the block: opts.data — the rows already sent with the card ({rows, can_edit}); opts.hideEmpty — no block while there is
 *  nothing and nothing may be added; opts.slim — a one-line invitation while there is nothing (the equipment and material cards). */
async function howMount(id, owner, oid, opts = {}) {
  const box = document.getElementById(id); if (!box) return;
  let d = opts.data;
  if (!d) { try { d = await api.media_docs(owner, oid); } catch (e) { box.hidden = true; return; } }
  const old = HOW[id];
  const st = HOW[id] = {owner, oid, rows: d.rows || [], can: !!d.can_edit, opts, sel: old && old.oid === oid ? old.sel : null};
  if (!st.rows.some(r => r.id === st.sel)) st.sel = (st.rows.find(r => r.video) || {}).id || null;
  howRender(id);
}
async function howReload(id) { const st = HOW[id]; if (st) await howMount(id, st.owner, st.oid, {...st.opts, data: null}); }

function howVideoTile(r, size, title = "") {
  const vertical = !(r.w && r.h && r.w > r.h);
  return `<span class="ins-v ${size} ${vertical ? "" : "wide"}">${r.thumb ? `<img class="poster" src="${r.thumb}" alt="">` : ""}<span class="pl">${HOWI.play}</span>${r.dur_text ? `<span class="du">${esc(r.dur_text)}</span>` : ""}${title ? `<span class="ti">${esc(title)}</span>` : ""}</span>`;
}
const howPdfIcon = () => `<span class="ins-pdf">${HOWI.doc}<em>PDF</em></span>`;
function howMeta(r) {
  if (!r.video) return ["PDF", howPages(r.pages), r.size ? howMb(r.size) : ""].filter(Boolean).join(" · ");
  return [r.created_at ? fmtDate(r.created_at.slice(0, 10)) : "", howShortName(r.created_by), r.size ? howMb(r.size) : ""].filter(Boolean).join(" · ");
}
function howUploadsHtml(st) {
  const u = HOW_UP[howUpKey(st.owner, st.oid)];
  if (!u) return "";
  return `<div class="ins-up ${u.error ? "bad" : ""}" data-upk="${esc(u.key)}"><div class="ins-up-h"><b>${esc(u.stage)} «${esc(u.title)}»</b>${u.error || u.done ? `<button class="icon-btn ins-up-x" data-upx title="Закрыть">${HOWI.x}</button>` : u.uid ? `<button class="linkbtn" data-upc>Отменить</button>` : ""}</div>
    ${u.error ? "" : `<div class="ins-bar"><i style="width:${Math.max(2, Math.min(100, u.pct || 0))}%"></i></div>`}<small>${esc(u.error || u.text || "")}</small></div>`;
}

function howRender(id) {
  const box = document.getElementById(id), st = HOW[id]; if (!box || !st) return;
  const vids = st.rows.filter(r => r.video), docs = st.rows.filter(r => !r.video), up = HOW_UP[howUpKey(st.owner, st.oid)];
  const upBtn = st.can ? `<button class="btn ghost ins-upb" data-up>${HOWI.up}<span>Загрузить видео или инструкцию</span></button>` : "";
  box.hidden = false;
  box.classList.remove("ins-how-empty", "slim");
  if (!st.rows.length && !up) {
    if (!st.can && st.opts.hideEmpty) { box.hidden = true; return; }
    box.classList.add("ins-how-empty");
    if (st.opts.slim) box.classList.add("slim");
    box.innerHTML = `<i class="ins-how-ic">${HOWI.video}</i><div class="tx"><h3>Как обрабатывать</h3><p>${st.can
        ? "Видео и инструкций пока нет. Снимите на телефон, как обрабатывать, — от 30 секунд до 2 минут — и загрузите сюда; PDF производителя тоже."
        : "Видео и инструкций пока нет. Их загружает тот, у кого есть право «Оборудование»."}</p></div>${upBtn}`;
    return howWire(id);
  }
  const sel = st.rows.find(r => r.id === st.sel && r.video) || vids[0];
  const item = r => `<div class="ins-it ${sel && r.id === sel.id ? "on" : ""}" data-d="${esc(r.id)}" role="button" tabindex="0" title="${r.video ? "Смотреть" : "Открыть инструкцию"}">
      ${r.video ? howVideoTile(r, "s") : howPdfIcon()}<span class="tx"><b>${esc(r.title || (r.video ? "Видео" : "Инструкция"))}</b><small>${esc(howMeta(r))}</small></span>
      ${st.can ? `<span class="ins-ia"><button class="icon-btn" data-ren="${esc(r.id)}" title="Переименовать">${HOWI.pen}</button><button class="icon-btn" data-del="${esc(r.id)}" title="Убрать из карточки">${HOWI.trash}</button></span>` : ""}</div>`;
  box.innerHTML = `<div class="ins-how ${sel ? "" : "nov"}">
    ${sel ? `<div class="ins-player" id="${id}P" data-play="${esc(sel.id)}" role="button" tabindex="0" title="Смотреть">${howVideoTile(sel, "l", sel.title)}</div>` : ""}
    <div class="lst"><div class="hd"><h3>Как обрабатывать</h3><span class="grow"></span>${upBtn}</div>
      ${howUploadsHtml(st)}
      ${vids.length ? `<span class="ins-sub">Видео клиники · ${vids.length}</span>${vids.map(item).join("")}` : ""}
      ${docs.length ? `<span class="ins-sub">Инструкции · ${docs.length}</span>${docs.map(item).join("")}` : ""}
      ${!vids.length && st.can ? `<div class="ins-drop">${HOWI.up}<span>Перетащите сюда видео (до 2 минут) или PDF. Видео сожмётся до 720p — около 20 МБ</span></div>` : ""}</div></div>`;
  howWire(id);
}

function howWire(id) {
  const box = document.getElementById(id), st = HOW[id];
  const b = $("[data-up]", box); if (b) b.onclick = () => howPick(id);
  $$("[data-d]", box).forEach(el => {
    const open = () => { const r = st.rows.find(x => x.id === el.dataset.d); if (!r) return; if (r.video) { st.sel = r.id; howRender(id); howPlay(id); } else howOpenPdf(st, r); };
    el.onclick = ev => { if (ev.target.closest("[data-ren],[data-del]")) return; open(); };
    el.onkeydown = ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); open(); } };
  });
  const p = $("[data-play]", box); if (p) { p.onclick = () => howPlay(id); p.onkeydown = ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); howPlay(id); } }; }
  $$("[data-ren]", box).forEach(el => el.onclick = () => howRename(id, el.dataset.ren));
  $$("[data-del]", box).forEach(el => el.onclick = () => howDelete(id, el.dataset.del));
  const ux = $("[data-upx]", box); if (ux) ux.onclick = () => { delete HOW_UP[howUpKey(st.owner, st.oid)]; howRender(id); };
  const uc = $("[data-upc]", box); if (uc) uc.onclick = () => howCancel(st);
  if (st.can && !box.dataset.drop) {  // a file dropped on the block
    box.dataset.drop = "1";
    box.addEventListener("dragover", ev => { if ([...(ev.dataTransfer.types || [])].includes("Files")) { ev.preventDefault(); box.classList.add("drag"); } });
    box.addEventListener("dragleave", () => box.classList.remove("drag"));
    box.addEventListener("drop", ev => { box.classList.remove("drag"); const f = ev.dataTransfer.files && ev.dataTransfer.files[0]; if (!f) return; ev.preventDefault(); ev.stopPropagation(); howUpload(id, f); });
  }
}

/** The selected video plays in place of its poster (the address is asked each time: it lives a few hours). */
async function howPlay(id) {
  const st = HOW[id], p = document.getElementById(id + "P"); if (!st || !p) return;
  const r = st.rows.find(x => x.id === p.dataset.play); if (!r) return;
  let v;
  try { v = await api.media_open(st.owner, r.id); }
  catch (e) { p.innerHTML = `<span class="ins-v l ${r.w && r.h && r.w > r.h ? "wide" : ""} msg"><span class="ins-v-msg">${HOWI.info}<span>${esc(errText(e))}</span></span></span>`; return; }
  const wide = v.w && v.h ? v.w > v.h : r.w && r.h && r.w > r.h;
  p.onclick = null; p.removeAttribute("role"); p.removeAttribute("title");
  p.innerHTML = `<span class="ins-v l play ${wide ? "wide" : ""}"><video controls autoplay playsinline preload="metadata" src="${esc(v.url)}" ${v.poster ? `poster="${v.poster}"` : ""}></video></span>`;
  const el = $("video", p);
  el.onerror = () => { p.innerHTML = `<span class="ins-v l msg"><span class="ins-v-msg">${HOWI.info}<span>Видео не открылось. Обновите карточку и нажмите ещё раз.</span></span></span>`; };
}

async function howOpenPdf(st, r) {
  try { const f = await api.media_open(st.owner, r.id); eqDocView({title: r.title || "Инструкция"}, f); }
  catch (e) { toast(errText(e), true); }
}

async function howRename(id, did) {
  const st = HOW[id], r = st && st.rows.find(x => x.id === did); if (!r) return;
  const v = await askInput(r.video ? "Название видео" : "Название инструкции", [{label: "Название", value: r.title || ""}]);
  if (!v) return;
  try { const d = await api.media_doc_rename(st.owner, did, v[0]); await howMount(id, st.owner, st.oid, {...st.opts, data: d}); }
  catch (e) { toast(errText(e), true); }
}
async function howDelete(id, did) {
  const st = HOW[id], r = st && st.rows.find(x => x.id === did); if (!r) return;
  if (!(await ask(r.video ? "Убрать видео из карточки?" : "Убрать инструкцию из карточки?", {danger: true, ok: "Убрать",
    text: `«${r.title}» пропадёт из «Как обрабатывать» на всех компьютерах и телефонах клиники.`}))) return;
  try { const d = await api.media_doc_delete(st.owner, did); toast("Убрано"); await howMount(id, st.owner, st.oid, {...st.opts, data: d}); }
  catch (e) { toast(errText(e), true); }
}

function howPick(id) {
  const inp = document.createElement("input");
  inp.type = "file"; inp.accept = "video/*,.mp4,.mov,.m4v,.3gp,application/pdf,.pdf";
  inp.onchange = () => { const f = inp.files && inp.files[0]; if (f) howUpload(id, f); };
  inp.click();
}

const howRead = blob => new Promise((ok, bad) => { const rd = new FileReader(); rd.onload = () => ok(rd.result); rd.onerror = () => bad(new Error("Файл не прочитался")); rd.readAsDataURL(blob); });
const howSleep = ms => new Promise(ok => setTimeout(ok, ms));
/** Draws the progress of an upload in every block of that card that is on the screen. */
function howUpDraw(key) {
  Object.keys(HOW).forEach(id => { const st = HOW[id]; if (howUpKey(st.owner, st.oid) === key && document.getElementById(id)) howRender(id); });
}

async function howUpload(id, file) {
  const st = HOW[id]; if (!st || !st.can) return;
  const key = howUpKey(st.owner, st.oid);
  if (HOW_UP[key] && !HOW_UP[key].error && !HOW_UP[key].done) return toast("Подождите, пока загрузится предыдущее видео", true);
  const pdf = file.type === "application/pdf" || /\.pdf$/i.test(file.name);
  const video = !pdf && (/^video\//.test(file.type) || /\.(mp4|mov|m4v|3gp)$/i.test(file.name));
  if (!pdf && !video) return toast("Загрузите видео (MP4 или MOV, снятое телефоном) или инструкцию в PDF", true);
  if (pdf && file.size > 15 * 1048576) return toast("PDF больше 15 МБ — сожмите его или загрузите нужные страницы", true);
  const stem = file.name.replace(/\.[^.]+$/, "").replace(/[_]+/g, " ").trim();
  const asked = await askInput(pdf ? "Инструкция в PDF" : "Видео: как обрабатывать", [{label: "Название", value: /^(IMG|VID|MOV|PXL|DSC)[\s_-]?\d/i.test(stem) ? "" : stem}],
    {ok: "Загрузить", text: pdf ? "Например: «Инструкция производителя по обработке»." : "Например: «Предстерилизационная очистка: замочить, щётка, промыть». Видео сожмётся до 720p — около 20 МБ за 2 минуты."});
  if (!asked) return;
  const title = asked[0].trim() || stem || (pdf ? "Инструкция" : "Видео");
  const u = HOW_UP[key] = {key, title, stage: pdf ? "Загружаем инструкцию" : "Загружаем видео", pct: 0, text: ""};
  howUpDraw(key);
  try {
    if (pdf) {
      const data = await howRead(file); u.pct = 60; howUpDraw(key);
      const d = await api.media_pdf_add(st.owner, st.oid, file.name, data, title);
      delete HOW_UP[key]; toast("Инструкция добавлена");
      Object.keys(HOW).forEach(x => { const s = HOW[x]; if (howUpKey(s.owner, s.oid) === key) howMount(x, s.owner, s.oid, {...s.opts, data: d}); });
      return;
    }
    const b = await api.media_upload_begin(st.owner, st.oid, file.name, file.size, title);
    u.uid = b.id;
    const step = Math.max(256 * 1024, Math.min(b.chunk || 4194304, 4194304));
    for (let off = 0; off < file.size;) {
      if (u.cancel) throw new Error("Загрузка отменена");
      const data = await howRead(file.slice(off, off + step));
      const r = await api.media_upload_chunk(b.id, off, data);
      off = r.got || off + step;
      u.pct = Math.round(off / file.size * 100);
      u.text = `${u.pct} % · ${howMb(off)} из ${howMb(file.size)}`;
      howUpDraw(key);
    }
    const {job} = await api.media_upload_end(b.id);
    u.uid = null; u.stage = "Сжимаем видео"; u.pct = 0; u.text = "Готовим…"; howUpDraw(key);
    for (;;) {
      await howSleep(1000);
      const j = await api.media_job(job);
      if (j.state === "error") throw new Error(j.error || "Видео не удалось сжать");
      if (j.state === "done") break;
      u.pct = j.pct || 0;
      u.text = j.state === "queued" ? "Ждёт очереди…" : `${u.pct} %${j.before_mb ? ` · было ${Math.round(j.before_mb)} МБ → станет около ${Math.max(1, Math.round(j.after_mb || 0))} МБ` : ""}`;
      howUpDraw(key);
    }
    delete HOW_UP[key]; toast("Видео добавлено в «Как обрабатывать»");
    Object.keys(HOW).forEach(x => { const s = HOW[x]; if (howUpKey(s.owner, s.oid) === key) { s.sel = null; howReload(x); } });
  } catch (e) {
    if (u.uid) api.media_upload_cancel(u.uid).catch(() => {});
    u.uid = null; u.error = errText(e); u.stage = "Не загрузилось"; howUpDraw(key);
  }
}
function howCancel(st) {
  const u = HOW_UP[howUpKey(st.owner, st.oid)]; if (!u) return;
  u.cancel = true;
}
