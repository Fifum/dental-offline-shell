"use strict";
/* 3.33 «Инструменты» (variant 1 «Наборы и стерилизация» of the mockups of 2026-12-05): hand and surgical instruments,
   handpieces and the sets they are packed in — how many and where, how each is cleaned (the clinic's videos and instructions),
   the sterility of the sets. A section of the menu after «Оборудование» on the screen of the stock (#stockBody), with the tabs
   Инструменты · Наборы · Стерилизация (the journal, steril.js) · Инструкции и видео · Списание. An instrument and a set are
   rows of `equipment` (app/instruments.py): their sticker with the QR, documents and history are those of equipment.
   The block «Как обрабатывать» is media-how.js. */
const INS = {q: "", f: {}, kinds: [], rows: [], setQ: "", offYear: null};
S.insOpen = null;  // the instrument whose card is open (the tab «Инструменты»)
S.insSet = null;   // the set whose card is open (the tab «Наборы»)
const INSI = {
  list: EQX.list, box: EQX.box, video: HOWI.video, trash: HOWI.trash, plus: EQX.plus, down: EQX.down, chev: EQX.chev, qr: EQX.qr, x: EQX.x,
  steam: '<svg viewBox="0 0 24 24"><path d="M7 20h10M8 16h8l1-6H7z"/><path d="M10 7c0-1.5 1-2 1-3.5M14 7c0-1.5 1-2 1-3.5"/></svg>',
  ok: EQX.ok, clock: EQX.clock, warn: EQX.warn,
  swap: '<svg viewBox="0 0 24 24"><path d="M4 8.5h15l-3.5-3.5M20 15.5H5l3.5 3.5"/></svg>',
  layers: '<svg viewBox="0 0 24 24"><path d="m12 4 8.5 4.5L12 13 3.5 8.5z"/><path d="m3.5 12.5 8.5 4.5 8.5-4.5M3.5 16.5 12 21l8.5-4.5"/></svg>',
  pin: '<svg viewBox="0 0 24 24"><path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/></svg>',
  check: '<svg viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
  back: '<svg viewBox="0 0 24 24"><path d="m14.5 6-6 6 6 6"/></svg>',
  print: '<svg viewBox="0 0 24 24"><path d="M7 9V4h10v5M7 17H5a1.5 1.5 0 0 1-1.5-1.5v-5A1.5 1.5 0 0 1 5 9h14a1.5 1.5 0 0 1 1.5 1.5v5A1.5 1.5 0 0 1 19 17h-2"/><path d="M7 14h10v6H7z"/></svg>',
  pen: HOWI.pen, more: '<svg viewBox="0 0 24 24"><circle cx="12" cy="5.5" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="12" cy="18.5" r="1"/></svg>',
  nav: '<svg viewBox="0 0 24 24"><circle cx="5.2" cy="5" r="2.5"/><path d="M5.2 7.5v3"/><rect x="3.8" y="10.5" width="2.8" height="10" rx="1.4"/><path d="M12 9.2V5.4l1.9-1.6"/><rect x="10.6" y="9.2" width="2.8" height="8.4" rx="1.4"/><path d="M12 17.6v1.7c0 1.2-1.1 1.7-2 1"/><path d="M18.9 20.6 17.6 8.3l2.2-4.6"/><path d="M18.9 20.6l1.4-12 1.5-3.2"/></svg>',
};
Object.assign(EQN, {ins_list: INSI.list, ins_sets: INSI.box, steril: INSI.steam, ins_media: INSI.video, ins_off: INSI.trash});

/* ------------------------------------------------------------ pictures: the program has photos of equipment only */
const INS_P = d => `<svg viewBox="0 0 64 64">${d}</svg>`;
const INS_PIC = {
  mirror: INS_P('<circle cx="45" cy="17" r="10"/><circle cx="45" cy="17" r="6.5"/><path d="M38 24 12 54"/><path d="M14 50l-3 4 3 2 3-3"/>'),
  probe: INS_P('<path d="M8 56 40 24"/><path d="M40 24c4-4 9-6 13-4 3 2 2 6-1 8"/><path d="M8 56l-2 2"/><rect x="18" y="38" width="10" height="5" rx="2" transform="rotate(-45 23 40)"/>'),
  tweezers: INS_P('<path d="M10 54 46 12c2-2 5-2 6 0"/><path d="M14 56 50 18c2-2 3-4 2-6"/><path d="M22 40l6 4"/>'),
  forceps: INS_P('<path d="M20 58c-4-10 2-22 10-30l12-14"/><path d="M44 58c4-10-2-22-10-30L22 14"/><circle cx="32" cy="34" r="3"/><path d="M38 12l6-4M26 12l-6-4"/>'),
  excavator: INS_P('<path d="M12 52 44 20"/><path d="M44 20c2-6 8-8 10-4s-2 8-6 6"/><path d="M12 52c-2 4-6 4-6 0s4-6 6-4"/>'),
  set: INS_P('<rect x="6" y="18" width="52" height="30" rx="5"/><path d="M14 26l14 14M22 26l14 14M36 26l12 14"/><path d="M6 24h52"/>'),
};
const INS_PIC_RULES = [["img:handpiece", ["наконечник", "турбин", "микромотор"]], ["img:scaler", ["скалер", "насадк"]], ["mirror", ["зеркал"]],
  ["probe", ["зонд"]], ["tweezers", ["пинцет"]], ["forceps", ["щипц", "элеватор", "кусачк", "иглодерж", "ножниц"]],
  ["excavator", ["экскаватор", "гладилк", "штопфер", "кюрет", "распатор", "шпател"]], ["set", ["набор", "лоток", "кассет"]]];
function insPicKey(e) {
  if (e.section === "set") return "set";
  const n = String(e.name || "").toLowerCase().replace(/ё/g, "е");
  const r = INS_PIC_RULES.find(([, w]) => w.some(x => n.includes(x)));
  return r ? r[0] : "probe";
}
/** A small picture of the register: the photo of the card, else a drawing by the name. */
const insNm = v => esc(v).replace(/№ (?=\S)/g, "№&nbsp;");  // «Зеркало … №&nbsp;5»: the sign stays with its number
function insPic(e, big = false) {
  if (e.photo_id && !big) return `<span class="ins-pic ph">${phHtml(e.photo_id)}</span>`;
  const k = insPicKey(e);
  const art = k.startsWith("img:") ? `<img src="img/stock/${k.slice(4)}.webp" alt="">` : INS_PIC[k];
  return big ? `<span class="ins-big">${art}</span>` : `<span class="ins-pic">${art}</span>`;
}
const insShortPlace = s => String(s || "").replace(/^Кабинет\s+/i, "Каб. ").replace(/^Основной склад$/i, "Склад");
const insDM = d => d ? `${d.slice(8, 10)}.${d.slice(5, 7)}` : "";
function insSoon(d) { if (!d) return false; const t = new Date(); t.setDate(t.getDate() + 3); return d <= iso(t); }
/** The state of a set as a chip: «Стерилен до 24.12», «Истекает 07.12», «На обработке», «В работе», «Брак — повторно». */
function insStateChip(s) {
  const st = s.state, until = s.sterile_until || "";
  if (st === "sterile" && insSoon(until)) return `<span class="ins-st warn">${INSI.clock}Истекает ${insDM(until)}</span>`;
  if (st === "sterile") return `<span class="ins-st ok">${INSI.ok}Стерилен до ${insDM(until)}</span>`;
  if (st === "processing") return `<span class="ins-st mut">${INSI.steam}На обработке</span>`;
  if (st === "defect") return `<span class="ins-st bad">${INSI.warn}Брак — повторно</span>`;
  if (st === "expired") return `<span class="ins-st bad">${INSI.clock}Срок истёк ${insDM(until)}</span>`;
  return `<span class="ins-st mut">${INSI.box}В работе</span>`;
}
function insMediaBadges(e) {
  return `<span class="ins-media">${e.videos ? `<span class="ins-mb v" title="${e.videos} ${plural(e.videos, "видео", "видео", "видео")}">${HOWI.play}${esc(e.video_dur || String(e.videos))}</span>` : ""}${e.docs ? `<span class="ins-mb d">${HOWI.doc}PDF</span>` : ""}${!e.videos && !e.docs ? `<span class="ins-mb no">нет инструкции</span>` : ""}</span>`;
}
const insQty = (n, u) => `${(+n || 0).toLocaleString("ru-RU")} ${esc(u || "шт")}`;
const insPlaces = list => list && list.length ? `<span class="ins-where">${list.map(p => `<span>${esc(insShortPlace(p.name))}: ${p.qty}</span>`).join("")}</span>` : `<span class="muted">нет в наличии</span>`;

/* ------------------------------------------------------------ opening */
function insCloseModal() { if ($("#modal") && !$("#modal").hidden) closeModal(); }
async function openInstrument(id) {
  insCloseModal();
  S.insOpen = id; S.insSet = null; S.eqOpen = null; S.matOpen = null;
  if (S.view !== "instruments" || $("#view-stock").hidden || S.stockTab !== "ins_list") return stockGo("instruments", "ins_list");
  return insCard();
}
async function openInstrumentSet(id) {
  insCloseModal();
  S.insSet = id; S.insOpen = null; S.eqOpen = null; S.matOpen = null;
  if (S.view !== "instruments" || $("#view-stock").hidden || S.stockTab !== "ins_sets") return stockGo("instruments", "ins_sets");
  return insSetCard();
}
const insOpenAny = (id, section) => section === "set" ? openInstrumentSet(id) : openInstrument(id);

/* ------------------------------------------------------------ «Инструменты» — the register */
async function insList() {
  if (S.insOpen) return insCard();
  const f = INS.f, body = $("#stockBody");
  const r = await api.instruments(INS.q, f.kind || "", f.place || "", f.media || "");
  INS.kinds = r.kinds || INS.kinds; INS.rows = r.rows;
  const edit = can("equipment"), T = r.tiles;
  const sel = (id, label, opts, cur) => `<label class="eqs-f"><span>${label}</span><select class="input" id="${id}">${opts.map(([v, t]) => `<option value="${esc(v)}" ${String(v) === String(cur || "") ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
  const filtered = !!(INS.q || f.kind || f.place || f.media);
  body.innerHTML = `<div class="eqs ins">
    <div class="eqs-head"><h2>Инструменты</h2><span class="eqs-chip">${r.all} ${plural(r.all, "наименование", "наименования", "наименований")}</span><span class="grow"></span>
      ${edit ? `<button class="btn" id="insNew">${INSI.plus}Добавить инструмент</button><button class="btn ghost" id="insIn" ${r.all ? "" : "hidden"}>${INSI.down}Поступление</button>` : ""}</div>
    <div class="eqs-tiles">
      <div class="eqs-tile"><i>${INSI.box}</i><span>Всего инструментов</span><b>${insQty(T.total, "шт")}</b></div>
      <button class="eqs-tile eqs-tbtn ${T.sets ? "ok" : ""}" id="insTS"><i>${INSI.steam}</i><span>Наборов стерильно</span><b>${T.sets_sterile} из ${T.sets}</b></button>
      <button class="eqs-tile eqs-tbtn ${T.expiring ? "warn" : ""}" id="insTE"><i>${INSI.clock}</i><span>Стерильность истекает за 3 дня</span><b>${T.expiring} ${plural(T.expiring, "набор", "набора", "наборов")}</b></button>
      <button class="eqs-tile eqs-tbtn ${T.no_media ? "bad" : ""} ${f.media === "none" ? "on" : ""}" id="insTM"><i>${INSI.video}</i><span>Без инструкции и видео</span><b>${T.no_media}</b></button></div>
    <section class="eqs-card eqs-filters">
      <div class="search-row mini"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/></svg><input id="insQ" placeholder="Название, номер ИН-, набор или QR" value="${esc(INS.q)}"></div>
      ${sel("insFk", "Вид", [["", "Все виды"], ...r.kinds.map(k => [k, k])], f.kind)}
      ${sel("insFp", "Где", [["", "Все места"], ...r.places.map(p => [p.id, p.name])], f.place)}
      ${sel("insFm", "Инструкция", [["", "Все"], ["video", "Есть видео"], ["pdf", "Есть PDF"], ["none", "Нет инструкции и видео"]], f.media)}
      <button class="linkbtn eqs-reset" id="insFx" ${filtered ? "" : "hidden"}>${INSI.x}Сбросить</button></section>
    ${!r.rows.length ? `<div class="empty"><b>${r.all ? "Ничего не найдено" : "Инструментов пока нет"}</b><span>${r.all ? "Измените поиск или фильтры." : edit ? "Добавьте зеркала, зонды, пинцеты, щипцы и наконечники — с количеством и местом. Оборудование категории «Медицинские инструменты» переносится сюда само." : "Инструменты заносит тот, у кого есть право «Оборудование»."}</span></div>`
    : `<section class="eqs-card eqs-tcard"><table class="tbl eqs-reg ins-reg" id="insReg"><thead><tr><th>Номер</th><th>Наименование</th><th>Вид</th><th>Количество</th><th>Где сейчас</th><th>Наборы</th><th>Как обрабатывать</th></tr></thead><tbody>
      ${r.rows.map(e => `<tr data-i="${esc(e.id)}"><td><b class="ins-num">${esc(e.inv_number || "—")}</b></td>
        <td class="lnk"><div class="ins-row">${insPic(e)}<span class="tx"><b>${insNm(e.name)}</b>${insSub(e) ? `<small>${esc(insSub(e))}</small>` : ""}</span></div></td>
        <td><span class="eqs-cat">${esc(e.ins_kind)}</span></td><td class="ins-qty"><b>${insQty(e.total, e.unit)}</b></td><td>${insPlaces(e.places)}</td>
        <td class="muted ins-insets">${e.sets ? `в ${e.sets} ${plural(e.sets, "наборе", "наборах", "наборах")}` : "—"}</td><td>${insMediaBadges(e)}</td></tr>`).join("")}</tbody></table>
      <div class="eqs-foot muted"><span>Показано: ${r.rows.length} из ${r.all}</span><span class="grow"></span><button class="linkbtn" id="insStk">${INSI.qr}Печать наклеек</button><button class="linkbtn" data-xls="#insReg" data-xls-name="Инструменты">${INSI.down}Экспорт</button></div></section>`}</div>`;
  const q = $("#insQ");
  let t; q.oninput = ev => { clearTimeout(t); t = setTimeout(() => { INS.q = ev.target.value; insList().then(() => { const i = $("#insQ"); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }); }, 220); };
  q.onkeydown = async ev => {  // the QR of a sticker opens the card
    if (ev.key !== "Enter" || !q.value.trim()) return;
    try { const s = await api.stock_scan(q.value.trim()); if (s.equipment_id) { clearTimeout(t); INS.q = ""; openEquipment(s.equipment_id); } } catch (x) { /* a word to search */ }
  };
  const on = (id, fn) => { const el = $(id, body); if (el) el.onchange = fn; };
  on("#insFk", ev => { f.kind = ev.target.value; insList(); }); on("#insFp", ev => { f.place = ev.target.value; insList(); });
  on("#insFm", ev => { f.media = ev.target.value; insList(); });
  const click = (id, fn) => { const el = $(id, body); if (el) el.onclick = fn; };
  click("#insFx", () => { INS.f = {}; INS.q = ""; insList(); });
  click("#insNew", () => insEdit({}));
  click("#insIn", () => insReceipt(null));
  click("#insTS", () => stockGo("instruments", "ins_sets")); click("#insTE", () => stockGo("instruments", "ins_sets"));
  click("#insTM", () => { f.media = f.media === "none" ? "" : "none"; insList(); });
  click("#insStk", () => printListStickers("equipment", r.rows));
  $$("[data-i]", body).forEach(tr => tr.onclick = () => openInstrument(tr.dataset.i));
  loadThumbs(body);
}
const insSub = e => e.model || e.manufacturer || e.comment || "";

/* ------------------------------------------------------------ the card of an instrument */
async function insCard() {
  const body = $("#stockBody");
  let e;
  try { e = await api.instrument(S.insOpen); } catch (x) { toast(errText(x), true); S.insOpen = null; return insList(); }
  INS.card = e; INS.kinds = e.kinds || INS.kinds;
  const edit = !!e.can_edit, off = e.status === "written_off";
  const loose = Math.max(0, e.total - e.in_sets);
  const badge = off ? `<span class="eqc-badge off">${INSI.warn}Списан</span>` : e.total ? `<span class="eqc-badge ok">${INSI.ok}В работе</span>` : `<span class="eqc-badge warn">${INSI.warn}Нет в наличии</span>`;
  const steril = [e.steril_mode, e.steril_pack, `стерилен ${e.steril_days || e.default_days} ${plural(e.steril_days || e.default_days, "сутки", "суток", "суток")}`].filter(Boolean).join(" · ");
  const max = Math.max(1, ...e.places.map(p => p.qty));
  const lc = e.last_cycle;
  const acts = edit && !off ? [["in", INSI.down, "Поступление"], ["move", INSI.swap, "Переместить"], ["set", INSI.box, "Добавить в набор"], ["off", INSI.trash, "Списать (сломан, затупился)"]] : [];
  body.innerHTML = `<div class="eqc ins">
    <div class="eqc-crumbs"><button class="eqc-back" id="insBack" title="К списку инструментов">${INSI.back}</button><button class="linkbtn" id="insBack2">Инструменты</button>${INSI.chev}<b>Карточка инструмента</b></div>
    <div class="eqc-head"><h2>Карточка инструмента</h2><span class="eqc-chip">${esc(e.inv_number || "—")}</span><span class="grow"></span>
      <button class="btn ghost eqc-hb" id="insQr">${INSI.print}Печать QR</button>${edit && !off ? `<button class="btn ghost eqc-hb" id="insEd">${INSI.pen}Редактировать</button>` : ""}
      <button class="icon-btn eqc-more" id="insMore" title="Ещё">${INSI.more}</button></div>
    ${off ? `<div class="warn-line">Инструмент списан${e.writeoff_date ? ` ${fmtDate(e.writeoff_date)}` : ""}${e.writeoff_reason ? `: ${esc(e.writeoff_reason)}` : ""}. Карточка только для просмотра.</div>` : ""}
    <div class="eqc-grid"><div class="eqc-main">
      <section class="eqc-card eqc-top no-money ins-top"><div class="eqc-gal"><div class="eqc-photo ins-photo">${e.photo_id ? phHtml(e.photo_id, "ins-ph") : insPic(e, true)}</div></div>
        <div class="eqc-id">${badge}<h3>${insNm(e.name)}</h3><div class="eqc-inv">Номер: ${esc(e.inv_number || "—")}${insSub(e) ? ` · ${esc(insSub(e))}` : ""}</div>
          <ul><li>${INSI.layers}<span>${esc(e.ins_kind)} инструменты${e.manufacturer && e.manufacturer !== insSub(e) ? ` · ${esc(e.manufacturer)}` : ""}</span></li>
            <li>${INSI.steam}<span>${esc(steril)}</span></li>
            <li>${INSI.box}<span>Всего ${insQty(e.total, e.unit)}${e.in_sets ? `: в наборах ${e.in_sets}, отдельно ${loose}` : ""}</span></li></ul></div></section>
      ${kbCan() ? `<section class="eqc-card kb-sec kb-cardw">${kbCardHtml("insKb")}</section>` : ""}
      <section class="eqc-card ins-pad"><h3>Входит в наборы <span class="muted">(${e.sets.length})</span>${edit && !off ? `<button class="linkbtn ins-h3b" id="insAddSet">${INSI.plus}Добавить в набор</button>` : ""}</h3>
        ${e.sets.length ? `<div class="ins-sets">${e.sets.map(s => `<button class="ins-set" data-set="${esc(s.id)}"><b>${insNm(s.name)}</b><small>${esc(s.place)}${s.qty > 1 ? ` · ${s.qty} шт` : ""}</small>${insStateChip(s)}</button>`).join("")}</div>`
          : `<p class="muted ins-none">Ни в одном наборе. ${edit && !off ? "«Добавить в набор» — и стерильность набора будет видна здесь и на телефоне." : ""}</p>`}</section>
      <section class="eqc-card ins-pad"><h3>Движение</h3>${e.moves.length ? `<div class="ins-moves">${e.moves.map(insMoveRow).join("")}</div>` : `<p class="muted ins-none">Движений пока нет.</p>`}</section>
    </div>
    <aside class="eqc-side">
      ${acts.length ? `<section class="eqc-card"><h3>Быстрые действия</h3><div class="eqc-acts">${acts.map(([k, ic, t]) => `<button data-act="${k}">${ic}<span>${t}</span>${INSI.chev}</button>`).join("")}</div></section>` : ""}
      <section class="eqc-card ins-pad"><h3>Где сейчас</h3>${e.places.length ? `<div class="ins-places">${e.places.map(p => `<div class="ins-place"><span>${insNm(p.name)}</span><i><u style="width:${Math.round(p.qty / max * 100)}%"></u></i><b>${insQty(p.qty, e.unit)}</b></div>`).join("")}</div>` : `<p class="muted ins-none">Нет в наличии</p>`}</section>
      <section class="eqc-card ins-pad"><h3>Последняя стерилизация</h3>${lc ? insCycleHtml(lc) : `<p class="muted ins-none">${e.sets.length ? "Наборов с этим инструментом в журнале стерилизации пока нет." : "Стерилизация видна у инструментов в наборах: отметьте наборы загрузки в журнале стерилизации."}</p>`}</section>
    </aside></div></div>`;
  const click = (id, fn) => { const el = $(id, body); if (el) el.onclick = fn; };
  const back = () => { S.insOpen = null; insList(); };
  click("#insBack", back); click("#insBack2", back);
  click("#insQr", () => eqPrintLabel(e)); click("#insEd", () => insEdit(e));
  click("#insMore", ev => insMoreMenu(ev.currentTarget, e));
  click("#insAddSet", () => insAddToSet(e));
  $$("[data-set]", body).forEach(b => b.onclick = () => openInstrumentSet(b.dataset.set));
  $$("[data-act]", body).forEach(b => b.onclick = () => ({in: () => insReceipt(e), move: () => insMove(e), set: () => insAddToSet(e), off: () => insWriteoff(e)})[b.dataset.act]());
  loadThumbs(body);
  kbCardMount("insKb", "equipment", e.id, {name: e.name, model: e.model});  // 3.34 «Обучение и инструкции» (was «Как обрабатывать»)
}
function insMoveRow(m) {
  const where = m.kind === "move" ? `${esc(m.from_name)} → ${esc(m.to_name)}` : m.kind === "writeoff" ? `${esc(m.from_name)}${m.reason ? ` · ${esc(m.reason)}` : ""}` : `${esc(m.to_name)}${m.reason && m.kind === "receipt" ? ` · ${esc(m.reason)}` : ""}`;
  return `<div class="ev-row"><span class="mv mv-${m.kind === "init" ? "receipt" : esc(m.kind)}">${esc(m.kind_title)}</span><b>${fmtDate(m.at)}</b><span class="grow">${insQty(m.qty, m.unit)} · ${where}</span><small class="muted">${esc(howShortName(m.user_name))}</small></div>`;
}
function insCycleHtml(lc) {
  const good = lc.result !== "брак";
  return `<div class="ins-chk"><div>${good ? INSI.check : INSI.warn}<span>${insDM(String(lc.at || "").slice(0, 10))}, цикл № ${esc(lc.cycle_no ?? "")}${lc.sterilizer ? `, ${esc(lc.sterilizer)}` : ""}</span></div>
    <div class="${good ? "" : "bad"}">${good ? INSI.check : INSI.warn}<span>${good ? "Индикаторы: соответствует" : "Брак — стерилизовать повторно"}</span></div>
    ${lc.sets && lc.sets.length ? `<div class="muted ins-chk-n">Из журнала стерилизации: ${esc(lc.sets.filter(Boolean).join(", "))} в закладке</div>` : ""}</div>`;
}
function insMoreMenu(btn, e) {
  const items = [["qr", "Скачать QR (PNG)"], ["label", "Печать наклейки 40×30 мм"]];
  if (e.can_edit && e.status !== "written_off") items.push(["back", "Вернуть в оборудование"]);
  const old = $(".eqc-menu"); if (old) { old.remove(); return; }
  const m = document.createElement("div"); m.className = "eqc-menu";
  m.innerHTML = items.map(([k, t]) => `<button data-m="${k}">${t}</button>`).join("");
  btn.parentElement.appendChild(m); popOpen(m, btn, {align: "end"});
  const close = () => { m.remove(); document.removeEventListener("click", out, true); };
  const out = ev => { if (!m.contains(ev.target) && !btn.contains(ev.target)) close(); };
  setTimeout(() => document.addEventListener("click", out, true));
  $$("[data-m]", m).forEach(b => b.onclick = () => { close(); ({qr: () => eqQrDownload(e), label: () => eqPrintLabel(e), back: () => insToEquipment(e)})[b.dataset.m](); });
}
async function insToEquipment(e) {
  if (!(await ask("Вернуть в оборудование?", {ok: "Вернуть", text: `«${e.name}» снова будет карточкой раздела «Оборудование» (количество — ${e.total} ${e.unit}). Номер, наклейка с QR, документы и история останутся.`}))) return;
  try { const r = await api.instrument_to_equipment(e.id); toast("Карточка в «Оборудовании»"); S.insOpen = null; openEquipment(r.id); } catch (x) { toast(errText(x), true); }
}
/** «⋮ → Перенести в инструменты» of an equipment card (stock-eqcard.js). */
async function eqToInstruments(e) {
  if (!(await ask("Перенести в инструменты?", {ok: "Перенести", text: `«${e.name}» станет инструментом раздела «Инструменты»: с количеством по местам, наборами, видео и инструкциями обработки. Номер, наклейка с QR, документы и история останутся.`}))) return;
  try { const r = await api.equipment_to_instruments(e.id); toast("Перенесено в «Инструменты»"); S.eqOpen = null; openInstrument(r.id); } catch (x) { toast(errText(x), true); }
}

/* ------------------------------------------------------------ forms */
async function insLocations() { INS.locs = INS.locs || await api.stock_locations(); return INS.locs.filter(l => l.id === "" || l.active !== 0); }
const insLocOpts = (locs, cur = "", skip = null) => locs.filter(l => l.id !== skip).map(l => `<option value="${esc(l.id)}" ${l.id === (cur || "") ? "selected" : ""}>${insNm(l.name)}</option>`).join("");
function insModal(title, inner, ok, onSave) {
  const box = modal(`<div class="m-h"><h3>${title}</h3><button class="x" data-close>×</button></div><div class="m-b ins-form">${inner}<div class="auth-err" id="insErr"></div></div>
    <div class="m-f"><span class="grow"></span><button class="btn ghost" data-close>Отмена</button><button class="btn" id="insOk">${ok}</button></div>`);
  const b = $("#insOk", box);
  b.onclick = async () => { b.disabled = true; try { await onSave(box); } catch (x) { $("#insErr", box).textContent = errText(x); } finally { b.disabled = false; } };
  return box;
}
const insVal = (box, id) => ($(id, box) || {}).value ?? "";

async function insEdit(e) {
  const isNew = !e.id, locs = isNew ? await insLocations() : [];
  const kinds = INS.kinds.length ? INS.kinds : ["Ручные", "Хирургические", "Эндодонтия", "Наконечники", "Насадки", "Ортопедические", "Прочие"];
  const units = e.units || ["шт", "компл.", "пара"];
  const opt = (list, cur) => list.map(k => `<option ${k === cur ? "selected" : ""}>${esc(k)}</option>`).join("");
  insModal(isNew ? "Новый инструмент" : "Инструмент", `
    <label class="fl">Наименование<input class="input" id="ifN" value="${esc(e.name || "")}" placeholder="Зеркало стоматологическое № 5, плоское" maxlength="200"></label>
    <div class="grid3"><label class="fl">Вид<select class="input" id="ifK"><option value="">Определить по названию</option>${opt(kinds, e.ins_kind)}</select></label>
      <label class="fl">Единица<select class="input" id="ifU">${opt(units, e.unit || "шт")}</select></label>
      <label class="fl">Номер<input class="input" id="ifI" value="${esc(e.inv_number || "")}" placeholder="${isNew ? "ИН-… — сам" : ""}"></label></div>
    <div class="grid2"><label class="fl">Производитель<input class="input" id="ifM" value="${esc(e.manufacturer || "")}" placeholder="Hu-Friedy"></label>
      <label class="fl">Модель, размер<input class="input" id="ifMo" value="${esc(e.model || "")}" placeholder="Двусторонний, № 23/6"></label></div>
    <div class="grid3"><label class="fl">Как стерилизовать<input class="input" id="ifS" value="${esc(e.steril_mode || "")}" placeholder="Автоклав 134 °C, 5 мин"></label>
      <label class="fl">Упаковка<input class="input" id="ifP" value="${esc(e.steril_pack || "")}" placeholder="Крафт-пакет"></label>
      <label class="fl">Стерилен, суток<input class="input" id="ifD" type="number" min="1" max="365" value="${esc(e.steril_days || "")}" placeholder="${esc(e.default_days || 20)}"></label></div>
    ${isNew ? `<div class="grid2"><label class="fl">Количество<input class="input" id="ifQ" type="number" min="0" value="1"></label><label class="fl">Где<select class="input" id="ifL">${insLocOpts(locs, "")}</select></label></div>` : ""}
    <label class="fl">Комментарий<input class="input" id="ifC" value="${esc(e.comment || "")}"></label>`, "Сохранить", async box => {
    const f = {name: insVal(box, "#ifN"), ins_kind: insVal(box, "#ifK"), unit: insVal(box, "#ifU"), inv_number: insVal(box, "#ifI"), manufacturer: insVal(box, "#ifM"),
      model: insVal(box, "#ifMo"), steril_mode: insVal(box, "#ifS"), steril_pack: insVal(box, "#ifP"), steril_days: insVal(box, "#ifD"), comment: insVal(box, "#ifC")};
    if (!f.name.trim()) throw new Error("Напишите наименование");
    if (isNew) { f.qty = insVal(box, "#ifQ"); f.location_id = insVal(box, "#ifL"); } else f.id = e.id;
    const r = await api.instrument_save(f);
    closeModal(); toast(isNew ? "Инструмент добавлен" : "Сохранено"); openInstrument(r.id);
  });
}
async function insReceipt(e) {
  const locs = await insLocations(), rows = e ? [e] : INS.rows;
  insModal("Поступление инструментов", `
    ${e ? `<div class="ins-what">${insPic(e)}<span><b>${insNm(e.name)}</b><small class="muted">${esc(e.inv_number || "")} · сейчас ${insQty(e.total, e.unit)}</small></span></div>`
      : `<label class="fl">Инструмент<select class="input" id="irE">${rows.map(x => `<option value="${esc(x.id)}">${esc(`${x.inv_number || ""} ${x.name}`.trim())}</option>`).join("")}</select></label>`}
    <div class="grid3"><label class="fl">Количество<input class="input" id="irQ" type="number" min="1" value="1"></label><label class="fl">Куда<select class="input" id="irL">${insLocOpts(locs, "")}</select></label>
      <label class="fl">Дата<input class="input" id="irD" type="date" value="${iso(new Date())}"></label></div>
    <label class="fl">Основание<input class="input" id="irR" placeholder="Накладная № 4512 от поставщика"></label>`, "Принять", async box => {
    const id = e ? e.id : insVal(box, "#irE");
    if (!id) throw new Error("Выберите инструмент");
    await api.instrument_receipt({id, qty: insVal(box, "#irQ"), to: insVal(box, "#irL"), date: insVal(box, "#irD"), reason: insVal(box, "#irR") || "Поступление"});
    closeModal(); toast("Поступление записано"); S.insOpen ? insCard() : insList();
  });
}
async function insMove(e) {
  if (!e.places.length) return toast("Перемещать нечего: инструмента нет в наличии", true);
  const locs = await insLocations(), from = e.places[0].id;
  const box = insModal("Переместить", `<div class="ins-what">${insPic(e)}<span><b>${insNm(e.name)}</b><small class="muted">${esc(e.inv_number || "")}</small></span></div>
    <div class="grid3"><label class="fl">Откуда<select class="input" id="imF">${e.places.map(p => `<option value="${esc(p.id)}">${insNm(p.name)} — ${p.qty}</option>`).join("")}</select></label>
      <label class="fl">Куда<select class="input" id="imT">${insLocOpts(locs, "", from)}</select></label><label class="fl">Количество<input class="input" id="imQ" type="number" min="1" value="1"></label></div>
    <label class="fl">Дата<input class="input" id="imD" type="date" value="${iso(new Date())}"></label>`, "Переместить", async b => {
    await api.instrument_move({id: e.id, qty: insVal(b, "#imQ"), from: insVal(b, "#imF"), to: insVal(b, "#imT"), date: insVal(b, "#imD")});
    closeModal(); toast("Перемещено"); insCard();
  });
  $("#imF", box).onchange = ev => { $("#imT", box).innerHTML = insLocOpts(locs, "", ev.target.value); };
}
function insWriteoff(e) {
  if (!e.places.length) return toast("Списывать нечего: инструмента нет в наличии", true);
  insModal("Списать инструмент", `<div class="ins-what">${insPic(e)}<span><b>${insNm(e.name)}</b><small class="muted">${esc(e.inv_number || "")} · всего ${insQty(e.total, e.unit)}</small></span></div>
    <div class="grid3"><label class="fl">Количество<input class="input" id="iwQ" type="number" min="1" value="1"></label>
      <label class="fl">Откуда<select class="input" id="iwF">${e.places.map(p => `<option value="${esc(p.id)}">${insNm(p.name)} — ${p.qty}</option>`).join("")}</select></label>
      <label class="fl">Причина<select class="input" id="iwR">${(e.reasons || ["Сломан", "Затупился"]).map(x => `<option>${esc(x)}</option>`).join("")}</select></label></div>
    <label class="fl">Подробности<input class="input" id="iwT" placeholder="Сломан шип клюва"></label>
    <label class="fl">Дата<input class="input" id="iwD" type="date" value="${iso(new Date())}"></label>`, "Списать", async b => {
    const t = insVal(b, "#iwT").trim();
    await api.instrument_writeoff({id: e.id, qty: insVal(b, "#iwQ"), from: insVal(b, "#iwF"), reason: insVal(b, "#iwR") + (t ? `: ${t}` : ""), date: insVal(b, "#iwD")});
    closeModal(); toast("Списано"); insCard();
  });
}
async function insAddToSet(e) {
  const sets = (await api.instrument_sets("")).rows;
  if (!sets.length) return insSetEdit(null, [{id: e.id, qty: 1}]);
  insModal("Добавить в набор", `<div class="ins-what">${insPic(e)}<span><b>${insNm(e.name)}</b><small class="muted">${esc(e.inv_number || "")}</small></span></div>
    <div class="grid2"><label class="fl">Набор<select class="input" id="iaS">${sets.map(s => `<option value="${esc(s.id)}">${esc(`${s.inv_number} ${s.name}`)}</option>`).join("")}<option value="_new">+ Новый набор…</option></select></label>
      <label class="fl">Сколько в наборе<input class="input" id="iaQ" type="number" min="1" max="100" value="1"></label></div>`, "Добавить", async b => {
    const sid = insVal(b, "#iaS"), qty = +insVal(b, "#iaQ") || 1;
    if (sid === "_new") { closeModal(); return insSetEdit(null, [{id: e.id, qty}]); }
    const s = sets.find(x => x.id === sid);
    await api.instrument_set_save({id: s.id, name: s.name, comment: s.comment || "", items: [...s.items, {id: e.id, qty}]});
    closeModal(); toast(`Добавлено в «${s.name}»`); insCard();
  });
}

/* ------------------------------------------------------------ «Наборы» */
async function insSets() {
  if (S.insSet) return insSetCard();
  const body = $("#stockBody"), edit = can("equipment");
  const r = await api.instrument_sets(INS.setQ);
  const bad = r.rows.filter(s => s.state === "defect" || s.state === "expired").length, proc = r.rows.filter(s => s.state === "processing").length;
  body.innerHTML = `<div class="eqs ins">
    <div class="eqs-head"><h2>Наборы инструментов</h2><span class="eqs-chip">${r.count} ${plural(r.count, "набор", "набора", "наборов")}</span><span class="grow"></span>
      ${edit ? `<button class="btn" id="isNew">${INSI.plus}Новый набор</button>` : ""}</div>
    <div class="eqs-tiles">
      <div class="eqs-tile ${r.count ? "ok" : ""}"><i>${INSI.steam}</i><span>Стерильно</span><b>${r.sterile} из ${r.count}</b></div>
      <div class="eqs-tile ${r.expiring ? "warn" : ""}"><i>${INSI.clock}</i><span>Стерильность истекает за 3 дня</span><b>${r.expiring}</b></div>
      <div class="eqs-tile"><i>${INSI.steam}</i><span>На обработке</span><b>${proc}</b></div>
      <div class="eqs-tile ${bad ? "bad" : ""}"><i>${INSI.warn}</i><span>Брак или срок истёк</span><b>${bad}</b></div></div>
    <section class="eqs-card eqs-filters ins-sf"><div class="search-row mini"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/></svg><input id="isQ" placeholder="Номер ИН-Н, название или место" value="${esc(INS.setQ)}"></div>
      <span class="grow"></span><span class="muted ins-days">Срок стерильности после цикла: <b>${r.default_days} ${plural(r.default_days, "сутки", "суток", "суток")}</b>${edit ? ` <button class="linkbtn" id="isDays">изменить</button>` : ""}</span></section>
    ${!r.rows.length ? `<div class="empty"><b>${INS.setQ ? "Ничего не найдено" : "Наборов пока нет"}</b><span>${edit && !INS.setQ ? "Соберите набор (зеркало, зонд, пинцет…), наклейте его QR на кассету или пакет и отмечайте наборы загрузки в журнале стерилизации — «Стерилен до…» посчитается сам." : ""}</span></div>`
    : `<section class="eqs-card eqs-tcard"><table class="tbl eqs-reg ins-reg" id="isReg"><thead><tr><th>Номер</th><th>Набор</th><th>Где</th><th>Состав</th><th>Состояние</th></tr></thead><tbody>
      ${r.rows.map(s => `<tr data-s="${esc(s.id)}"><td><b class="ins-num">${esc(s.inv_number || "—")}</b></td><td class="lnk"><div class="ins-row">${insPic({section: "set"})}<span class="tx"><b>${insNm(s.name)}</b>${s.lines.length ? `<small>${esc(s.lines.slice(0, 4).map(l => l.name.split(/[ ,]/)[0]).join(", "))}${s.lines.length > 4 ? "…" : ""}</small>` : ""}</span></div></td>
        <td>${esc(s.place)}</td><td class="ins-qty"><b>${s.count} ${plural(s.count, "предмет", "предмета", "предметов")}</b></td><td>${insStateChip(s)}</td></tr>`).join("")}</tbody></table>
      <div class="eqs-foot muted"><span>Показано: ${r.rows.length}</span><span class="grow"></span><button class="linkbtn" id="isStk">${INSI.qr}Печать наклеек</button></div></section>`}</div>`;
  const q = $("#isQ");
  let t; q.oninput = ev => { clearTimeout(t); t = setTimeout(() => { INS.setQ = ev.target.value; insSets().then(() => { const i = $("#isQ"); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }); }, 220); };
  q.onkeydown = async ev => { if (ev.key !== "Enter" || !q.value.trim()) return; try { const s = await api.stock_scan(q.value.trim()); if (s.equipment_id) { clearTimeout(t); INS.setQ = ""; openEquipment(s.equipment_id); } } catch (x) { /* a word */ } };
  const click = (id, fn) => { const el = $(id, body); if (el) el.onclick = fn; };
  click("#isNew", () => insSetEdit(null, []));
  click("#isStk", () => printListStickers("equipment", r.rows));
  click("#isDays", async () => {
    const v = await askInput("Срок стерильности наборов", [{label: "Суток после цикла стерилизации", value: String(r.default_days), type: "number"}], {text: "Для набора можно задать свой срок в его карточке. Крафт-пакет после автоклава — обычно 20 суток."});
    if (!v) return;
    try { await api.instrument_settings_save({sterile_days: v[0]}); toast("Сохранено"); insSets(); } catch (x) { toast(errText(x), true); }
  });
  $$("[data-s]", body).forEach(tr => tr.onclick = () => openInstrumentSet(tr.dataset.s));
}

async function insSetCard() {
  const body = $("#stockBody");
  let s;
  try { s = await api.instrument_set(S.insSet); } catch (x) { toast(errText(x), true); S.insSet = null; return insSets(); }
  INS.setCard = s;
  const edit = !!s.can_edit, off = s.status === "written_off", mark = edit || can("sterilization");
  const days = s.steril_days || s.default_days;
  const acts = off ? [] : [...(mark ? [["processing", INSI.steam, "Отправить на стерилизацию"], ["in_use", INSI.box, "Вскрыт — в работе"], ["defect", INSI.warn, "Брак — стерилизовать повторно"]] : []),
    ...(edit ? [["edit", INSI.pen, "Изменить состав"], ["del", INSI.trash, "Разобрать набор"]] : [])];
  const evTitle = {status: "Состояние", note: "Заметка", writeoff: "Разобран", move: "Перемещение", created: "Создан"};
  body.innerHTML = `<div class="eqc ins">
    <div class="eqc-crumbs"><button class="eqc-back" id="isBack" title="К списку наборов">${INSI.back}</button><button class="linkbtn" id="isBack2">Наборы</button>${INSI.chev}<b>Карточка набора</b></div>
    <div class="eqc-head"><h2>Карточка набора</h2><span class="eqc-chip">${esc(s.inv_number || "—")}</span><span class="grow"></span>
      <button class="btn ghost eqc-hb" id="isQr">${INSI.print}Печать QR</button>${edit && !off ? `<button class="btn ghost eqc-hb" id="isEd">${INSI.pen}Редактировать</button>` : ""}</div>
    ${off ? `<div class="warn-line">Набор разобран${s.writeoff_date ? ` ${fmtDate(s.writeoff_date)}` : ""}. Карточка только для просмотра.</div>` : ""}
    <div class="eqc-grid"><div class="eqc-main">
      <section class="eqc-card eqc-top no-money ins-top"><div class="eqc-gal"><div class="eqc-photo ins-photo">${insPic({section: "set"}, true)}</div></div>
        <div class="eqc-id">${insStateChip(s)}<h3>${insNm(s.name)}</h3><div class="eqc-inv">Номер: ${esc(s.inv_number || "—")} · ${esc(s.place)}</div>
          <ul><li>${INSI.layers}<span>${s.count} ${plural(s.count, "предмет", "предмета", "предметов")} в наборе</span></li>
            <li>${INSI.steam}<span>Стерилен ${days} ${plural(days, "сутки", "суток", "суток")} после цикла${s.steril_days ? "" : " (срок клиники)"}</span></li>
            <li>${INSI.pin}<span>${esc(s.place)}</span></li></ul></div></section>
      <section class="eqc-card ins-pad"><h3>Состав набора</h3>${s.lines.length ? `<table class="tbl compact ins-lines"><thead><tr><th>Номер</th><th>Инструмент</th><th class="num">Количество</th></tr></thead><tbody>
        ${s.lines.map(l => `<tr data-i="${esc(l.id)}"><td><b class="ins-num">${esc(l.number || "—")}</b></td><td class="lnk">${insNm(l.name)}</td><td class="num">${insQty(l.qty, l.unit)}</td></tr>`).join("")}</tbody></table>`
        : `<p class="muted ins-none">Набор пустой. ${edit ? "«Изменить состав» — и добавьте инструменты." : ""}</p>`}</section>
      ${kbCan() ? `<section class="eqc-card kb-sec kb-cardw">${kbCardHtml("isKb")}</section>` : ""}
      <section class="eqc-card ins-pad"><h3>История</h3>${s.events.length ? `<div class="ins-moves">${s.events.map(x => `<div class="ev-row"><span class="mv mv-${x.kind === "writeoff" ? "writeoff" : x.kind === "note" ? "inventory" : "status"}">${esc(evTitle[x.kind] || x.kind)}</span><b>${fmtDate(x.date)}</b><span class="grow">${esc(x.text || "")}</span><small class="muted">${esc(howShortName(x.user_name))}</small></div>`).join("")}</div>` : `<p class="muted ins-none">Записей пока нет.</p>`}</section>
    </div>
    <aside class="eqc-side">
      ${acts.length ? `<section class="eqc-card"><h3>Быстрые действия</h3><div class="eqc-acts">${acts.map(([k, ic, t]) => `<button data-act="${k}">${ic}<span>${t}</span>${INSI.chev}</button>`).join("")}</div></section>` : ""}
      <section class="eqc-card ins-pad"><h3>Последняя стерилизация</h3>${s.last_cycle ? insCycleHtml(s.last_cycle) : `<p class="muted ins-none">В журнале стерилизации этого набора ещё нет: при записи цикла отметьте его в «Наборы в закладке».</p>`}</section>
    </aside></div></div>`;
  const click = (id, fn) => { const el = $(id, body); if (el) el.onclick = fn; };
  const back = () => { S.insSet = null; insSets(); };
  click("#isBack", back); click("#isBack2", back);
  click("#isQr", () => eqPrintLabel(s)); click("#isEd", () => insSetEdit(s, s.items));
  $$("[data-i]", body).forEach(tr => tr.onclick = () => openInstrument(tr.dataset.i));
  $$("[data-act]", body).forEach(b => b.onclick = () => insSetAct(s, b.dataset.act));
  kbCardMount("isKb", "equipment", s.id, {name: s.name, model: s.model});  // 3.34
}
async function insSetAct(s, k) {
  if (k === "edit") return insSetEdit(s, s.items);
  if (k === "del") {
    if (!(await ask("Разобрать набор?", {danger: true, ok: "Разобрать", text: `«${s.name}» пропадёт из наборов; его инструменты останутся на своих местах.`}))) return;
    try { await api.instrument_set_delete(s.id); toast("Набор разобран"); S.insSet = null; return insSets(); } catch (x) { return toast(errText(x), true); }
  }
  let note = "";
  if (k === "defect") { const v = await askInput("Брак — стерилизовать повторно", [{label: "Что случилось", value: ""}], {ok: "Отметить"}); if (!v) return; note = v[0]; }
  try { await api.instrument_set_mark(s.id, k, note); toast({processing: "Отправлен на стерилизацию", in_use: "Набор в работе", defect: "Отмечен брак"}[k]); insSetCard(); }
  catch (x) { toast(errText(x), true); }
}
async function insSetEdit(s, items) {
  const [locs, all] = await Promise.all([insLocations(), api.instruments("", "", "", "")]);
  const ins = all.rows;
  if (!ins.length) return toast("Сначала добавьте инструменты — набор собирается из них", true);
  let lines = (items || []).map(i => ({id: i.id, qty: i.qty || 1}));
  const box = insModal(s ? "Набор инструментов" : "Новый набор", `
    <div class="grid2"><label class="fl">Название<input class="input" id="isN" value="${esc(s ? s.name : "")}" placeholder="Набор терапевтический № 3"></label>
      <label class="fl">Где хранится<select class="input" id="isL">${insLocOpts(locs, s ? s.location_id || "" : "")}</select></label></div>
    <div class="grid2"><label class="fl">Стерилен, суток<input class="input" id="isD" type="number" min="1" max="365" value="${esc(s && s.steril_days || "")}" placeholder="${esc((s && s.default_days) || 20)} — срок клиники"></label>
      <label class="fl">Комментарий<input class="input" id="isC" value="${esc(s ? s.comment || "" : "")}"></label></div>
    <h4 class="ins-h4">Состав</h4><div class="ins-items" id="isItems"></div>
    <button class="linkbtn" id="isAdd">${INSI.plus}Добавить инструмент</button>`, "Сохранить", async b => {
    const f = {name: insVal(b, "#isN"), location_id: insVal(b, "#isL"), steril_days: insVal(b, "#isD"), comment: insVal(b, "#isC"), items: lines.filter(l => l.id)};
    if (s) f.id = s.id;
    if (!f.name.trim()) throw new Error("Напишите название набора");
    const r = await api.instrument_set_save(f);
    closeModal(); toast(s ? "Набор сохранён" : "Набор создан"); openInstrumentSet(r.id);
  });
  const draw = () => {
    $("#isItems", box).innerHTML = lines.length ? lines.map((l, i) => `<div class="ins-item"><select class="input" data-li="${i}"><option value="">— инструмент —</option>${ins.map(x => `<option value="${esc(x.id)}" ${x.id === l.id ? "selected" : ""}>${esc(`${x.inv_number || ""} ${x.name}`.trim())}</option>`).join("")}</select>
      <input class="input" type="number" min="1" max="100" value="${l.qty}" data-lq="${i}" title="Количество"><button class="icon-btn" data-lx="${i}" title="Убрать">${INSI.x}</button></div>`).join("") : `<p class="muted ins-none">Пока пусто.</p>`;
    $$("[data-li]", box).forEach(el => el.onchange = () => { lines[+el.dataset.li].id = el.value; });
    $$("[data-lq]", box).forEach(el => el.oninput = () => { lines[+el.dataset.lq].qty = Math.max(1, +el.value || 1); });
    $$("[data-lx]", box).forEach(el => el.onclick = () => { lines.splice(+el.dataset.lx, 1); draw(); });
  };
  $("#isAdd", box).onclick = () => { lines.push({id: "", qty: 1}); draw(); const sels = $$("[data-li]", box); if (sels.length) sels[sels.length - 1].focus(); };
  draw();
}

/* ------------------------------------------------------------ «Инструкции и видео» */
async function insMedia() {
  const body = $("#stockBody"), r = await api.instrument_media();
  const total = r.rows.length;
  body.innerHTML = `<div class="eqs ins">
    <div class="eqs-head"><h2>Инструкции и видео</h2><span class="eqs-chip">${total - r.without} из ${total} с инструкцией</span><span class="grow"></span></div>
    <div class="ins-note-line">${HOWI.info}<span>Видео снимают на телефон (30 секунд – 2 минуты) и добавляют уроком в карточку инструмента, набора, оборудования или материала — «Обучение и инструкции»; урок публикует директор в «Базе знаний». На телефоне его открывают после сканирования наклейки: «Смотреть обучение».</span></div>
    ${r.latest.length ? `<section class="eqs-card ins-pad"><h3>Новые видео</h3><div class="ins-latest">${r.latest.slice(0, 12).map(v => `<button class="ins-it" data-e="${esc(v.equipment_id)}">${howVideoTile(v, "s")}<span class="tx"><b>${esc(v.title)}</b><small>${esc([v.item, v.created_at ? fmtDate(v.created_at.slice(0, 10)) : ""].filter(Boolean).join(" · "))}</small></span></button>`).join("")}</div></section>` : ""}
    ${total ? `<section class="eqs-card eqs-tcard"><table class="tbl eqs-reg ins-reg" id="imReg"><thead><tr><th>Номер</th><th>Наименование</th><th>Видео</th><th>Инструкции</th><th>Как обрабатывать</th></tr></thead><tbody>
      ${r.rows.map(x => `<tr data-e="${esc(x.id)}" data-sec="${esc(x.section)}"><td><b class="ins-num">${esc(x.inv_number || "—")}</b></td><td class="lnk"><div class="ins-row">${insPic(x)}<span class="tx"><b>${insNm(x.name)}</b><small>${x.section === "set" ? "Набор" : esc(x.ins_kind || "Инструмент")}</small></span></div></td>
        <td>${x.videos || "—"}</td><td>${x.docs || "—"}</td><td>${insMediaBadges({videos: x.videos, docs: x.docs, video_dur: x.videos ? String(x.videos) + " видео" : ""})}</td></tr>`).join("")}</tbody></table></section>`
      : `<div class="empty"><b>Инструментов пока нет</b><span>Видео и инструкции добавляются в карточки инструментов и наборов.</span></div>`}</div>`;
  $$("[data-e]", body).forEach(b => b.onclick = () => insOpenAny(b.dataset.e, b.dataset.sec || (r.rows.find(x => x.id === b.dataset.e) || {}).section));
  loadThumbs(body);
}

/* ------------------------------------------------------------ «Списание» */
async function insOff() {
  const body = $("#stockBody");
  INS.offYear = INS.offYear || new Date().getFullYear();
  const rows = await api.instrument_moves("writeoff", INS.offYear);
  const n = rows.reduce((a, m) => a + (+m.qty || 0), 0), names = new Set(rows.map(m => m.equipment_id)).size;
  body.innerHTML = `<div class="eqs ins">
    <div class="eqs-head"><div><h2>Списание инструментов</h2><span class="muted">Сломанные, затупившиеся и утерянные — с телефона («Сломан или затупился») и из карточки</span></div><span class="grow"></span>${eqYearSel("ioYear", INS.offYear)}</div>
    <div class="eqs-tiles ins-t2"><div class="eqs-tile ${n ? "bad" : ""}"><i>${INSI.trash}</i><span>Списано за ${INS.offYear} год</span><b>${insQty(n, "шт")}</b></div>
      <div class="eqs-tile"><i>${INSI.list}</i><span>Наименований</span><b>${names}</b></div></div>
    ${rows.length ? `<section class="eqs-card eqs-tcard"><table class="tbl eqs-reg ins-reg" id="ioReg"><thead><tr><th>Дата</th><th>Номер</th><th>Инструмент</th><th>Откуда</th><th class="num">Количество</th><th>Причина</th><th>Кто</th></tr></thead><tbody>
      ${rows.map(m => `<tr data-i="${esc(m.equipment_id)}"><td class="nowrap">${fmtDate(m.at)}</td><td><b class="ins-num">${esc(m.inv_number || "—")}</b></td><td class="lnk">${esc(m.name || "")}</td><td>${esc(m.from_name)}</td>
        <td class="num"><b>${insQty(m.qty, m.unit)}</b></td><td>${esc(m.reason || "")}</td><td>${esc(howShortName(m.user_name))}</td></tr>`).join("")}</tbody></table>
      <div class="eqs-foot muted"><span>Записей: ${rows.length}</span><span class="grow"></span><button class="linkbtn" data-xls="#ioReg" data-xls-name="Списание инструментов ${INS.offYear}">${INSI.down}Экспорт</button></div></section>`
      : `<div class="empty"><b>За ${INS.offYear} год списаний нет</b><span>Списать инструмент можно в его карточке или с телефона после сканирования наклейки.</span></div>`}</div>`;
  $("#ioYear", body).onchange = ev => { INS.offYear = +ev.target.value; insOff(); };
  $$("[data-i]", body).forEach(tr => tr.onclick = () => openInstrument(tr.dataset.i));
}
