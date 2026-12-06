"use strict";
/* 3.34 «База знаний»: the clinic's lessons (a video, PDFs, WebVTT subtitles) with versions, linked to the cards of materials,
   equipment, instruments and sets and to equipment models. A section of the stock's screen (view «knowledge», host #view-stock):
   tabs Уроки · Ждут утверждения · Журнал · Хранение, the lesson's page (KB.open), and the tab «Обучение и инструкции» of the
   cards (kbCardHtml / kbCardMount), which replaces the 3.33 block «Как обрабатывать». A nurse proposes, a doctor or an
   administrator prepares, the manager uploads and links, only the director approves (app/knowledge.py checks every step).
   The player plays the version by a signed address of this computer (/media/<file>, ranges; «скачивать по запросу» streams it
   from another computer), the subtitles come as text → a Blob → <track>, the position is saved every 10 s and on a pause. */
const KB = {f: {}, open: null, l: null, lib: null, card: {}, up: {}, player: null, back: null};
const KBI = {
  play: '<svg viewBox="0 0 24 24"><path d="M7 4.5v15l12-7.5z"/></svg>',
  book: '<svg viewBox="0 0 24 24"><path d="M4 5.5c2.8-1 5.6-.8 8 1 2.4-1.8 5.2-2 8-1V19c-2.8-1-5.6-.8-8 1-2.4-1.8-5.2-2-8-1z"/><path d="M12 6.5V20"/></svg>',
  video: '<svg viewBox="0 0 24 24"><rect x="3.5" y="6" width="12.5" height="12" rx="2.5"/><path d="m16 10.5 4.5-2.5v8L16 13.5"/></svg>',
  doc: '<svg viewBox="0 0 24 24"><path d="M6.5 3.5h7l4 4v13h-11z"/><path d="M13.5 3.5v4h4M9 12.5h6M9 16h6"/></svg>',
  plus: '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>',
  ok: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="m8 12.3 2.8 2.7L16.2 9.5"/></svg>',
  check: '<svg viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
  clock: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
  list: '<svg viewBox="0 0 24 24"><path d="M9 6.5h11M9 12h11M9 17.5h11M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01"/></svg>',
  hist: '<svg viewBox="0 0 24 24"><path d="M4 12a8 8 0 1 0 2.5-5.8L4 8.5"/><path d="M4 4v4.5h4.5M12 8v4l3 2"/></svg>',
  disk: '<svg viewBox="0 0 24 24"><ellipse cx="12" cy="6.5" rx="7" ry="2.8"/><path d="M5 6.5v11c0 1.5 3.1 2.8 7 2.8s7-1.3 7-2.8v-11M5 12c0 1.5 3.1 2.8 7 2.8s7-1.3 7-2.8"/></svg>',
  cloud: '<svg viewBox="0 0 24 24"><path d="M7 18.5h10a4 4 0 0 0 .6-8 5.5 5.5 0 0 0-10.7 1.3A3.4 3.4 0 0 0 7 18.5z"/></svg>',
  cc: '<svg viewBox="0 0 24 24"><rect x="3.5" y="5.5" width="17" height="13" rx="2.5"/><path d="M10.5 10.3a2.2 2.2 0 1 0 0 3.4M16.5 10.3a2.2 2.2 0 1 0 0 3.4"/></svg>',
  pen: '<svg viewBox="0 0 24 24"><path d="M5 19l1-4L16 5l3 3L9 18z"/></svg>',
  more: '<svg viewBox="0 0 24 24"><circle cx="12" cy="5.5" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="12" cy="18.5" r="1"/></svg>',
  back: '<svg viewBox="0 0 24 24"><path d="m14.5 6-6 6 6 6"/></svg>',
  chev: '<svg viewBox="0 0 24 24"><path d="m9.5 6 6 6-6 6"/></svg>',
  link: '<svg viewBox="0 0 24 24"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>',
  model: '<svg viewBox="0 0 24 24"><rect x="3.5" y="4.5" width="17" height="11.5" rx="2"/><path d="M9 20h6M12 16v4"/></svg>',
  box: '<svg viewBox="0 0 24 24"><path d="M3.5 7.5 12 3.5l8.5 4v9L12 20.5l-8.5-4z"/><path d="M3.5 7.5 12 11.5l8.5-4M12 11.5v9"/></svg>',
  user: '<svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="3.8"/><path d="M4.5 20c1-4 4-6 7.5-6s6.5 2 7.5 6"/></svg>',
  users: '<svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 19.5c.8-3.4 3.3-5.3 6.5-5.3s5.7 1.9 6.5 5.3"/><circle cx="17" cy="9" r="2.6"/><path d="M16.5 14.2c2.6.2 4.3 1.9 5 4.8"/></svg>',
  shield: '<svg viewBox="0 0 24 24"><path d="M12 3.5 19.5 6v5.5c0 4.5-3.2 8-7.5 9-4.3-1-7.5-4.5-7.5-9V6z"/><path d="m8.8 12 2.3 2.3 4.2-4.3"/></svg>',
  ret: '<svg viewBox="0 0 24 24"><path d="M9 14 4.5 9.5 9 5"/><path d="M4.5 9.5H15a4.5 4.5 0 0 1 0 9h-3"/></svg>',
  spark: '<svg viewBox="0 0 24 24"><path d="M12 4v4M12 16v4M4 12h4M16 12h4M6.5 6.5l2.5 2.5M15 15l2.5 2.5M6.5 17.5 9 15M15 9l2.5-2.5"/></svg>',
  info: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.8h.01"/></svg>',
  search: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/></svg>',
  wifi: '<svg viewBox="0 0 24 24"><path d="M2.5 9a14 14 0 0 1 19 0M5.5 12.5a9.5 9.5 0 0 1 13 0M8.6 16a5 5 0 0 1 6.8 0"/><circle cx="12" cy="19" r="1"/></svg>',
  tool: '<svg viewBox="0 0 24 24"><path d="M5 19.5 16.5 6.8c.9-1 2.1-1 2.7-.2"/><path d="M7.2 20.8 18.8 8.2c.8-.9 1-1.9.4-2.4"/><path d="M9.5 15.6l2 1.6"/></svg>',
  x: '<svg viewBox="0 0 24 24"><path d="m6 6 12 12M18 6 6 18"/></svg>',
};
Object.assign(EQN, {kb_les: KBI.list, kb_appr: KBI.shield, kb_log: KBI.hist, kb_store: KBI.disk});
const KB_CATS = {equipment: "Оборудование", instrument: "Инструменты", material: "Материалы", general: "Общее"};
const KB_SRC = {clinic: "Снято в клинике", vendor: "Видео производителя", other: "Другое"};
const KB_ST = {published: ["pub", "Опубликовано", "ok"], review: ["review", "На проверке", "clock"], draft: ["draft", "Черновик", "pen"],
  archived: ["arch", "Архив", ""], old: ["arch", "Прежняя версия", ""]};
const kbCan = () => canAny("kb_view", "kb_propose", "kb_edit", "kb_manage");
const kbSz = n => { const b = +n || 0; return b >= 1073741824 ? `${(b / 1073741824).toLocaleString("ru-RU", {maximumFractionDigits: 1})} ГБ` : b >= 1048576 ? `${Math.round(b / 1048576)} МБ` : `${Math.max(b ? 1 : 0, Math.round(b / 1024))} КБ`; };
const kbD = s => s ? `${s.slice(8, 10)}.${s.slice(5, 7)}` : "";
const kbDY = s => s ? `${s.slice(8, 10)}.${s.slice(5, 7)}.${s.slice(0, 4)}` : "";
const kbT = s => s && s.length > 15 ? s.slice(11, 16) : "";
const kbPct = n => `${Math.round(+n || 0)} %`;
const kbSt = s => { const [c, t, ic] = KB_ST[s] || KB_ST.draft; return `<span class="kb-st ${c}">${ic ? KBI[ic] : ""}${t}</span>`; };
const kbShort = s => typeof howShortName === "function" ? howShortName(s) : s;
const kbPhr = n => `${n} ${plural(n, "фраза", "фразы", "фраз")}`;
/** the cover of a lesson: its poster (or a book on the dark frame), the duration, the progress; o = {cls, pct, done, rb} */
function kbCov(r, o = {}) {
  const rb = {review: "На проверке", draft: "Черновик", archived: "Архив", new: "Новая версия"}[o.rb] || "";
  return `<span class="kb-cov ${o.cls || ""}">${r.thumb ? `<img class="poster" src="${r.thumb}" alt="">` : `<i class="bk">${KBI.book}</i>`}${r.dur_text ? `<span class="pl">${KBI.play}</span>` : ""}
    ${r.dur_text ? `<span class="du">${esc(r.dur_text)}</span>` : ""}${rb ? `<span class="rb ${o.rb}">${rb}</span>` : o.done ? `<span class="done">${KBI.check}</span>` : ""}${o.pct ? `<i class="pg"><u style="width:${Math.min(100, o.pct)}%"></u></i>` : ""}</span>`;
}
const kbFlags = r => { const f = [r.pdf ? `<span class="kb-fl">${KBI.doc}PDF</span>` : "", r.subs ? `<span class="kb-fl">${KBI.cc}Субтитры</span>` : "", r.outside ? `<span class="kb-fl out">${KBI.cloud}Вне клиники</span>` : ""].join("");
  return f ? `<span class="kb-flags">${f}</span>` : ""; };
const kbMeter = (t, v, pct, dim) => `<div class="kb-meter"><span class="row"><span>${t}</span><b>${v}</b></span><i><u class="${dim ? "dim" : ""}" style="width:${Math.max(0, Math.min(100, pct || 0))}%"></u></i></div>`;
const kbLinkIc = x => x.kind === "model" ? KBI.model : x.kind === "material" ? KBI.box : x.kind_title === "Оборудование" ? KBI.model : KBI.tool;
function kbVerSub(r) {
  if (r.status === "archived") return "в архиве";
  if (r.work && r.work.status === "review") return `на проверке с ${kbD(r.work.sent_at)}`;
  if (r.work && r.work.status === "draft") return r.cur ? "новая версия — черновик" : "черновик";
  return r.cur && r.cur.approved_at ? `опубликована ${kbD(r.cur.approved_at)}` : "";
}

/* ------------------------------------------------------------------ the section */
async function kbLoad() {
  if (KB.open) return kbLessonPage();
  return ({kb_les: () => kbLibrary(""), kb_appr: () => kbLibrary("review"), kb_log: kbJournal, kb_store: kbStorage}[S.stockTab] || (() => kbLibrary("")))();
}
function kbOpen(lid, back = null) { kbStop(); KB.open = lid; KB.back = back; if (S.view !== "knowledge") return stockGo("knowledge", S.stockTabs.knowledge); return kbLessonPage(); }
function kbApprN(n) { const el = $("#kbApprN"); if (el) { el.textContent = n || ""; el.hidden = !n; } }

/* ------------------------------------------------------------------ «Уроки» and «Ждут утверждения» */
async function kbLibrary(status) {
  const body = $("#stockBody"), appr = status === "review";
  const r = await api.kb_library({...KB.f, status: appr ? "review" : (KB.f.status || "")});
  KB.lib = r; kbApprN(r.counts.review);
  const fc = r.facets, c = r.counts, st = r.storage || {}, cl = st.cloud || {};
  const sel = (k, lbl, all, opts) => `<label class="eqs-f"><span>${lbl}</span><select class="input" data-kf="${k}"><option value="">${all}</option>${opts.map(([v, t]) => `<option value="${esc(v)}" ${KB.f[k] === v ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
  const n = c.all;
  body.innerHTML = `<div class="eqs kb">
    <div class="eqs-head"><h2>${appr ? "Ждут утверждения" : "Уроки"}</h2><span class="eqs-chip">${appr ? `${c.review} ${plural(c.review, "урок", "урока", "уроков")}` : `${n} ${plural(n, "урок", "урока", "уроков")}`}</span><span class="grow"></span>
      ${r.can_add ? `<button class="btn" id="kbAdd">${KBI.plus}${r.propose_only ? "Предложить видео" : "Добавить урок"}</button>` : ""}</div>
    ${appr ? `<div class="kb-banner"><i>${KBI.shield}</i><span class="tx"><b>${r.director ? (c.review ? `${c.review} ${plural(c.review, "урок ждёт", "урока ждут", "уроков ждут")} вашего утверждения` : "Нет уроков, которые ждут утверждения") : "Утверждает только директор"}</b>
        <small>Откройте урок, посмотрите видео и PDF и нажмите «Утвердить и опубликовать» — версия сразу появится во всех связанных карточках.${r.director ? "" : " Управляющий может вернуть урок на доработку."}</small></span></div>`
      : `<div class="eqs-tiles kb-tiles">
      <div class="eqs-tile ok"><i>${KBI.ok}</i><span>Опубликовано</span><b>${c.published}</b></div>
      <button class="eqs-tile ${c.review ? "warn" : ""}" id="kbTileAppr"><i>${KBI.shield}</i><span>${r.director ? "Ждут вашего утверждения" : "Ждут утверждения"}</span><b>${c.review}</b></button>
      <div class="eqs-tile"><i>${KBI.pen}</i><span>Черновики</span><b>${c.draft}</b></div>
      <div class="eqs-tile"><i>${KBI.disk}</i><span>Видеотека на этом компьютере</span><b>${kbSz(st.here_bytes)}</b></div></div>`}
    <section class="eqs-card eqs-filters"><div class="search-row mini">${KBI.search}<input id="kbQ" placeholder="Название, описание или слова из субтитров" value="${esc(KB.f.q || "")}"></div>
      ${sel("category", "Категория", "Все категории", Object.entries(fc.categories))}${sel("model", "Модель", "Все модели", fc.models.map(m => [m, m]))}
      ${sel("topic", "Тема", "Все темы", fc.topics.map(m => [m, m]))}${sel("position", "Для кого", "Все должности", (r.positions_all || fc.positions).map(m => [m, m]))}
      ${appr ? "" : sel("status", "Статус", "Все статусы", Object.entries(fc.statuses).filter(([k]) => k !== "archived" || r.can_manage))}</section>
    <section class="eqs-card eqs-tcard" id="kbRegW">${kbRegHtml(r, appr)}</section></div>`;
  const add = $("#kbAdd"); if (add) add.onclick = () => kbAdd();
  const ta = $("#kbTileAppr"); if (ta) ta.onclick = () => stockGo("knowledge", "kb_appr");
  let qt;
  $("#kbQ").oninput = e => { clearTimeout(qt); qt = setTimeout(() => { KB.f.q = e.target.value.trim(); kbLibFill(appr); }, 300); };
  $$("[data-kf]", body).forEach(s => s.onchange = () => { KB.f[s.dataset.kf] = s.value; kbLibFill(appr); });
  kbRegWire();
}
async function kbLibFill(appr) {
  const r = await api.kb_library({...KB.f, status: appr ? "review" : (KB.f.status || "")});
  KB.lib = r;
  const w = $("#kbRegW"); if (w) { w.innerHTML = kbRegHtml(r, appr); kbRegWire(); }
}
function kbRegHtml(r, appr) {
  const st = r.storage || {}, cl = st.cloud || {};
  if (!r.rows.length) {
    const none = !r.counts.all;
    return `<div class="empty kb-empty"><b>${appr ? "Ничего не ждёт утверждения" : none ? "Уроков пока нет" : "Ничего не нашлось"}</b><span>${appr ? "Здесь появятся уроки, которые отправили на утверждение." : none
      ? "Урок — это видео (снятое в клинике или видео производителя), PDF и субтитры. Добавьте урок здесь или во вкладке «Обучение и инструкции» карточки оборудования, инструмента или материала." : "Измените поиск или фильтры."}</span></div>`;
  }
  const link = x => x.links.length ? `<span class="kb-link">${esc(x.links[0].title)}<small>${esc(x.links[0].sub || x.links[0].kind_title || "")}${x.links.length > 1 ? ` · ещё ${x.links.length - 1}` : ""}</small></span>` : `<span class="muted kb-nolink">не привязан</span>`;
  return `<table class="tbl eqs-reg kb-reg"><thead><tr><th>Урок</th><th>Категория</th><th>Где показывается</th><th>Для кого</th><th>Версия</th><th>Статус</th></tr></thead><tbody>
    ${r.rows.map(x => `<tr data-l="${esc(x.id)}"><td><div class="kb-lt">${kbCov(x, {cls: "xs"})}<span class="tx"><b>${esc(x.title)}</b><small>${esc(x.number || "")}${x.description ? ` · ${esc(x.description)}` : ""}</small>${kbFlags(x)}</span></div></td>
      <td><span class="kb-cat">${esc(x.category_title)}</span>${x.topic ? `<small class="kb-topic">${esc(x.topic)}</small>` : ""}</td>
      <td>${link(x)}</td><td class="kb-who">${x.positions.length ? esc(x.positions.join(", ")) : `<span class="muted">все</span>`}</td>
      <td><span class="kb-ver">в. ${x.work && x.work.n ? x.work.n : x.n}<small>${esc(kbVerSub(x))}</small></span></td><td>${kbSt(x.work && x.work.status === "review" ? "review" : x.status)}</td></tr>`).join("")}</tbody></table>
    <div class="eqs-foot muted">Показано: ${r.rows.length} из ${r.counts.all}${st.outside != null ? ` · вне клиники ${st.outside} ${plural(st.outside, "урок", "урока", "уроков")}${cl.limit ? `, ${kbSz(cl.used)} из ${kbSz(cl.limit)} облака` : ""}` : ""}</div>`;
}
function kbRegWire() { $$("#kbRegW tr[data-l]").forEach(tr => tr.onclick = () => kbOpen(tr.dataset.l)); }

/** «Добавить урок»: from the library, or from a card (o = {owner, oid, model, name}) — the lesson is linked to it. */
async function kbAdd(o = {}) {
  const lib = KB.lib || {}, propose = o.owner ? !canAny("kb_edit", "kb_manage") : lib.propose_only;
  const model = o.model || "";
  const box = modal(`<div class="m-h"><h3>${propose ? "Предложить видео" : "Новый урок"}</h3><button class="x" data-close>×</button></div>
    <div class="m-b kb-new"><label class="fl">Название<input class="input" id="kbNT" placeholder="Например: «Ежедневный уход и тест Bowie-Dick»" autofocus></label>
      <label class="fl">Описание<textarea class="input" id="kbND" rows="3" placeholder="Что в уроке и кому он нужен"></textarea></label>
      ${o.owner ? `<div class="kb-for">${KBI.link}<span>Урок появится в карточке «${esc(o.name || "")}»</span></div>` : ""}
      ${model ? `<label class="kb-chk"><input type="checkbox" id="kbNM" checked><span><b>Для всех «${esc(model)}»</b><small>Урок увидит каждая карточка этой модели в клинике — и те, что добавят позже</small></span></label>` : ""}
      <p class="muted kb-hint">${propose ? "Видео уйдёт на проверку: его посмотрит управляющий, а опубликует директор." : "Урок сохранится черновиком: загрузите видео, PDF и отправьте на утверждение директору."}</p></div>
    <div class="m-f"><span class="grow"></span><button class="btn ghost" data-close>Отмена</button><button class="btn" id="kbNGo">${propose ? "Дальше — загрузить видео" : "Создать урок"}</button></div>`);
  $("#kbNGo", box).onclick = async () => {
    const title = $("#kbNT", box).value.trim();
    if (!title) { $("#kbNT", box).focus(); return toast("Напишите название урока", true); }
    try {
      const r = await api.kb_create({title, description: $("#kbND", box).value.trim(), owner: o.owner || "", oid: o.oid || "", by_model: !!($("#kbNM", box) || {}).checked});
      closeModal(); toast(propose ? "Видео предложено — загрузите его на странице урока" : "Урок создан");
      KB.card = {};
      kbOpen(r.id, o.owner ? kbHere() : null);
    } catch (e) { toast(errText(e), true); }
  };
}

/* ------------------------------------------------------------------ the lesson's page */
async function kbLessonPage() {
  const body = $("#stockBody");
  let l;
  try { l = await api.kb_lesson(KB.open); } catch (e) { toast(errText(e), true); KB.open = null; return kbLoad(); }
  KB.l = l;
  const work = l.work, cur = l.cur, v = work || cur || {}, ed = l.can_edit;
  const edV = kbEditableV(l);
  body.innerHTML = `<div class="eqc kb">
    <div class="eqc-crumbs"><button class="eqc-back" id="kbBack" title="Назад">${KBI.back}</button><button class="linkbtn" id="kbBack2">База знаний</button>${KBI.chev}<b>Урок</b></div>
    <div class="eqc-head"><h2>Урок</h2><span class="eqc-chip">${esc(l.number || "")}</span>${kbSt(work && work.status === "review" ? "review" : l.status)}<span class="grow"></span>
      ${ed ? `<button class="btn ghost eqc-hb" id="kbSave">${KBI.check}Сохранить</button>` : ""}${kbMoreItems(l).length ? `<button class="icon-btn eqc-more" id="kbMore" title="Ещё">${KBI.more}</button>` : ""}</div>
    ${work && work.return_note && work.status === "draft" ? `<div class="warn-line">Возвращено на доработку: ${esc(work.return_note)}</div>` : ""}
    <div class="eqc-grid"><div class="eqc-main">
      <section class="eqc-card kb-top"><div id="kbPl"></div>
        <div class="kb-top-i"><span class="kb-cat">${esc(l.category_title)}${l.topic ? ` · ${esc(l.topic)}` : ""}</span><h3>${esc(l.title)}</h3>
          <div class="eqc-inv">${esc(l.number || "")} · показана версия ${v.n || 1}${v.status_title ? ` (${esc(v.status_title.toLowerCase())})` : ""}</div>
          <ul>${l.links.slice(0, 2).map(x => `<li>${kbLinkIc(x)}<span>${esc(x.title)}${x.kind === "model" ? ` · ${x.count || 0} шт в клинике` : ""}</span></li>`).join("")}
            <li>${KBI.users}<span>${l.positions.length ? esc(l.positions.join(", ")) : "Для всех сотрудников"}</span></li>
            <li>${KBI.user}<span>${esc(l.source_title || "")}${l.author ? ` · ${esc(l.author)}` : ""}</span></li>
            <li>${l.outside ? KBI.cloud : KBI.wifi}<span>${l.outside ? "Доступно вне клиники · 480p в облаке" : "Только в Wi-Fi клиники"}</span></li></ul></div></section>
      <section class="eqc-card kb-sec"><h3>Описание</h3>${kbFields(l, ed)}</section>
      <section class="eqc-card kb-sec"><h3>Где показывается<span class="grow"></span><span class="muted kb-h3n">один файл — во всех карточках</span></h3><div id="kbLinks">${kbLinksHtml(l)}</div></section>
      <section class="eqc-card kb-sec"><h3>Видео, субтитры и PDF${v.n ? `<span class="muted kb-h3n">· версия ${v.n}</span>` : ""}</h3><div id="kbFiles">${kbFilesHtml(l)}</div></section>
    </div>
    <aside class="eqc-side">${kbApprHtml(l)}
      <section class="eqc-card kb-sec"><h3>Версии</h3>${kbVersHtml(l)}</section>
      <section class="eqc-card kb-sec"><h3>Вне клиники</h3>${kbOutHtml(l)}</section>
    </aside></div></div>`;
  const on = (s, f) => { const el = $(s, body); if (el) el.onclick = f; };
  const back = () => { kbStop(); KB.open = null; const b = KB.back; KB.back = null; if (b && b.view !== "knowledge") return kbBackTo(b); kbLoad(); };
  on("#kbBack", back); on("#kbBack2", back);
  on("#kbSave", () => kbSave());
  on("#kbMore", ev => kbMore(ev.currentTarget, l));
  kbFieldsWire(body);
  kbLinksWire(); kbFilesWire(); kbAsideWire(body, l);
  if (v.id) kbPlayerMount($("#kbPl"), l.id, v.id, {poster: v.thumb});
  else $("#kbPl").innerHTML = kbPlMsg("Видео ещё не загружено");
}
/** the version that can be changed here: a draft, or one waiting (the manager, or a proposal not yet published) */
function kbEditableV(l) {
  const w = l.work;
  return !!(w && l.can_edit && (w.status === "draft" || (w.status === "review" && (l.can_manage || !l.cur))));
}
function kbFields(l, ed) {
  const dis = ed ? "" : "disabled";
  const lib = KB.lib && KB.lib.facets || {};
  const topics = [...new Set([...(lib.topics || []), "Ежедневный уход", "Эксплуатация", "Неисправности", "Обслуживание", "Стерилизация", "Применение", "Дозирование", "Хранение", "Безопасность"])];
  const pos = l.positions_all || [];
  return `<div class="kb-form" id="kbForm">
    <label class="full">Название<input class="input" data-f="title" value="${esc(l.title)}" ${dis}></label>
    <label class="full">Описание<textarea class="input" data-f="description" rows="3" ${dis}>${esc(l.description || "")}</textarea></label>
    <label>Категория<select class="input" data-f="category" ${dis}>${Object.entries(KB_CATS).map(([k, t]) => `<option value="${k}" ${k === l.category ? "selected" : ""}>${t}</option>`).join("")}</select></label>
    <label>Модель<input class="input" data-f="model" list="kbModels" value="${esc(l.model || "")}" placeholder="Если урок про модель оборудования" ${dis}><datalist id="kbModels">${(lib.models || []).map(m => `<option value="${esc(m)}">`).join("")}</datalist></label>
    <label>Тема<input class="input" data-f="topic" list="kbTopics" value="${esc(l.topic || "")}" ${dis}><datalist id="kbTopics">${topics.map(m => `<option value="${esc(m)}">`).join("")}</datalist></label>
    <label>Источник<select class="input" data-f="source" ${dis}>${Object.entries(KB_SRC).map(([k, t]) => `<option value="${k}" ${k === l.source ? "selected" : ""}>${t}</option>`).join("")}</select></label>
    <div class="full kb-posw"><span class="kb-lbl">Для кого</span><span class="kb-tags">${pos.map(p => `<button type="button" class="kb-tag ${l.positions.includes(p) ? "on" : ""}" data-pos="${esc(p)}" ${dis}>${esc(p)}</button>`).join("")}</span>
      <small class="muted">Ничего не выбрано — урок для всех сотрудников</small></div>
    <label class="full">Автор<input class="input" data-f="author" value="${esc(l.author || "")}" ${dis}></label></div>`;
}
function kbFieldsWire(body) { $$("[data-pos]", body).forEach(b => b.onclick = () => b.classList.toggle("on")); }
async function kbSave(quiet) {
  const f = {};
  $$("#kbForm [data-f]").forEach(i => { f[i.dataset.f] = i.value; });
  f.positions = $$("#kbForm [data-pos].on").map(b => b.dataset.pos);
  try { await api.kb_save(KB.open, f); if (!quiet) toast("Урок сохранён"); KB.card = {}; await kbLessonPage(); return true; }
  catch (e) { toast(errText(e), true); return false; }
}
function kbMoreItems(l) {
  const it = [];
  if (l.can_edit && l.cur && !l.work && l.status !== "archived") it.push(["ver", "Новая версия урока"]);
  if (l.can_manage) it.push(l.status === "archived" ? ["unarch", "Вернуть из архива"] : ["arch", "Убрать в архив"]);
  if (l.can_edit && !l.cur) it.push(["del", "Удалить черновик"]);
  return it;
}
function kbMore(btn, l) {
  const old = $(".eqc-menu"); if (old) { old.remove(); return; }
  const m = document.createElement("div"); m.className = "eqc-menu";
  m.innerHTML = kbMoreItems(l).map(([k, t]) => `<button data-m="${k}">${t}</button>`).join("");
  btn.parentElement.appendChild(m); popOpen(m, btn, {align: "end"});
  const close = () => { m.remove(); document.removeEventListener("click", out, true); };
  const out = ev => { if (!m.contains(ev.target) && !btn.contains(ev.target)) close(); };
  setTimeout(() => document.addEventListener("click", out, true));
  $$("[data-m]", m).forEach(b => b.onclick = async () => { close(); await kbAct(b.dataset.m, l); });
}
async function kbAct(k, l) {
  try {
    if (k === "ver") {
      const v = await askInput("Новая версия урока", [{label: "Что меняете", value: "", required: false}], {ok: "Сделать версию", text: "Зрители видят опубликованную версию, пока директор не утвердит новую."});
      if (!v) return;
      await api.kb_version_new(l.id, v[0]); toast("Новая версия — черновик. Замените видео или PDF и отправьте на утверждение");
    } else if (k === "arch" || k === "unarch") {
      if (k === "arch" && !(await ask("Убрать урок в архив?", {ok: "В архив", text: "Урок пропадёт из всех карточек и с телефонов; в архиве его можно вернуть."}))) return;
      await api.kb_archive(l.id, k === "arch"); toast(k === "arch" ? "Урок в архиве" : "Урок возвращён из архива");
    } else if (k === "del") {
      if (!(await ask("Удалить черновик урока?", {danger: true, ok: "Удалить", text: `«${l.title}» удалится на всех компьютерах клиники.`}))) return;
      await api.kb_delete(l.id); toast("Черновик удалён"); KB.open = null; KB.card = {}; return kbLoad();
    } else if (k === "send") {
      await api.kb_send(l.id); toast("Отправлено директору на утверждение");
    } else if (k === "approve") {
      if (!(await ask("Утвердить и опубликовать?", {ok: "Утвердить", text: `Версия ${l.work.n} сразу появится во всех связанных карточках и на телефонах${l.cur ? `, версия ${l.cur.n} уйдёт в историю` : ""}.`}))) return;
      await api.kb_approve(l.id); toast("Урок опубликован");
    } else if (k === "return") {
      const v = await askInput("Вернуть на доработку", [{label: "Что исправить", value: ""}], {ok: "Вернуть", text: "Автор увидит причину на странице урока."});
      if (!v) return;
      await api.kb_return(l.id, v[0]); toast("Урок возвращён на доработку");
    }
    KB.card = {};
    await kbLessonPage();
  } catch (e) { toast(errText(e), true); }
}

/* «Где показывается» */
function kbLinksHtml(l) {
  const may = l.can_edit || l.can_manage;
  return `<div class="kb-links">${l.links.map(x => `<div class="kb-lk"><i>${kbLinkIc(x)}</i><span class="tx"><b>${esc(x.title)}</b><small>${esc(x.sub || x.kind_title || "")}</small></span>
      ${x.owner ? `<button class="linkbtn" data-go="${esc(x.owner)}:${esc(x.target)}" data-kt="${esc(x.kind_title || "")}">открыть</button>` : ""}${may ? `<button class="linkbtn" data-unlink="${esc(x.id)}">убрать</button>` : ""}</div>`).join("")
    || `<p class="muted kb-none">Урок пока не привязан ни к одной карточке — его видно только в базе знаний.</p>`}
    ${may && l.status !== "archived" ? `<button class="linkbtn kb-add" id="kbLinkAdd">${KBI.link}Привязать к модели, материалу или инструменту</button>` : ""}</div>`;
}
function kbLinksWire() {
  const w = $("#kbLinks"); if (!w) return;
  $$("[data-unlink]", w).forEach(b => b.onclick = async () => {
    try { KB.l = await api.kb_link_remove(b.dataset.unlink); KB.card = {}; w.innerHTML = kbLinksHtml(KB.l); kbLinksWire(); } catch (e) { toast(errText(e), true); }
  });
  $$("[data-go]", w).forEach(b => b.onclick = () => { const [owner, id] = b.dataset.go.split(":"); kbStop(); KB.open = null; if (owner === "material") openMaterial(id); else kbOpenEquipment(id, b.dataset.kt); });
  const add = $("#kbLinkAdd", w); if (add) add.onclick = () => kbLinkPick(KB.l.id);
}
/** an equipment row opens as what it is: an instrument, a set or a piece of equipment */
function kbOpenEquipment(id, kindTitle) {
  if (kindTitle === "Инструмент") return openInstrument(id);
  if (kindTitle === "Набор") return openInstrumentSet(id);
  return openEquipment(id, "learn");
}
/** where a lesson was opened from: «Назад» returns to that card */
const kbHere = () => ({view: S.view, tab: S.stockTab, eq: S.eqOpen, mat: S.matOpen, ins: S.insOpen, set: S.insSet});
function kbBackTo(b) {
  if (b.ins) return openInstrument(b.ins);
  if (b.set) return openInstrumentSet(b.set);
  if (b.eq) return openEquipment(b.eq, "learn");
  if (b.mat) return openMaterial(b.mat, "learn");
  return stockGo(b.view, b.tab);
}
async function kbLinkPick(lid) {
  const box = modal(`<div class="m-h"><h3>Где показывать урок</h3><button class="x" data-close>×</button></div>
    <div class="m-b kb-pick"><div class="search-row mini">${KBI.search}<input id="kbPQ" placeholder="Модель, оборудование, инструмент, набор или материал" autofocus></div>
      <div class="kb-pick-l" id="kbPL"><p class="muted">Загружаем…</p></div>
      <p class="muted kb-hint">Модель — урок увидит каждая карточка этой модели, и те, что добавят позже.</p></div>
    <div class="m-f"><span class="grow"></span><button class="btn ghost" data-close>Готово</button></div>`, {wide: true});
  const fill = async () => {
    let rows; try { rows = await api.kb_targets($("#kbPQ", box).value); } catch (e) { $("#kbPL", box).innerHTML = `<p class="muted">${esc(errText(e))}</p>`; return; }
    const have = new Set(((KB.l || {}).links || []).map(x => `${x.kind}:${x.kind === "model" ? x.target.toLowerCase() : x.target}`));
    $("#kbPL", box).innerHTML = rows.length ? rows.map(x => { const k = `${x.kind}:${x.kind === "model" ? String(x.target).toLowerCase() : x.target}`;
      return `<button class="kb-pick-i ${have.has(k) ? "on" : ""}" data-k="${esc(x.kind)}" data-t="${esc(x.target)}" ${have.has(k) ? "disabled" : ""}><i>${kbLinkIc(x)}</i><span class="tx"><b>${esc(x.title)}</b><small>${esc(x.kind_title)}${x.sub ? ` · ${esc(x.sub)}` : ""}</small></span>${have.has(k) ? `<em>${KBI.check}уже</em>` : ""}</button>`; }).join("")
      : `<p class="muted">Ничего не нашлось.</p>`;
    $$("[data-k]", box).forEach(b => b.onclick = async () => {
      try { KB.l = await api.kb_link_add(lid, b.dataset.k, b.dataset.t); KB.card = {}; const w = $("#kbLinks"); if (w) { w.innerHTML = kbLinksHtml(KB.l); kbLinksWire(); }
        b.classList.add("on"); b.disabled = true; b.insertAdjacentHTML("beforeend", `<em>${KBI.check}уже</em>`); toast("Привязано"); }
      catch (e) { toast(errText(e), true); }
    });
  };
  let t; $("#kbPQ", box).oninput = () => { clearTimeout(t); t = setTimeout(fill, 250); };
  fill();
}

/* «Видео, субтитры и PDF» */
function kbFilesHtml(l) {
  const v = l.work || l.cur || {}, edV = kbEditableV(l), up = v.id && KB.up[v.id];
  const subsNote = {auto: "Сделаны из речи автоматически — проверьте и поправьте", edited: "Проверены и исправлены", work: "Делаем из речи видео…",
    nomodel: "На этом компьютере нет модели распознавания речи — напишите субтитры сами", error: "Не удалось сделать из речи — напишите их сами",
    none: "В видео не нашлось речи"}[v.subs_state] || (v.subs ? "" : "Субтитров пока нет");
  const vh = v.w && v.h ? ` · ${v.w > v.h ? "горизонтальное" : "вертикальное"} ${Math.min(v.w, v.h)}p` : "";
  return `<div class="kb-stack">
    ${up ? `<div class="kb-file kb-upf ${up.error ? "bad" : ""}"><i>${KBI.video}</i><span class="tx"><b>${esc(up.stage)}</b>${up.error ? "" : `<span class="kb-bar"><u style="width:${Math.max(2, Math.min(100, up.pct || 0))}%"></u></span>`}<small>${esc(up.error || up.text || "")}</small></span>
      ${up.error ? `<button class="btn ghost small" data-upx>Закрыть</button>` : up.uid ? `<button class="btn ghost small" data-upc>Отменить</button>` : ""}</div>`
    : `<div class="kb-file"><i>${KBI.video}</i><span class="tx"><b>${v.video ? `Видео версии ${v.n} · ${esc(v.dur_text || "")}` : "Видео ещё не загружено"}</b>
        <small>${v.video ? `${kbSz(v.size)}${vh}${v.here === false ? " · на этот компьютер ещё не пришло" : ""}` : "MP4 или MOV, снятое телефоном или от производителя: программа сожмёт его до 720p"}</small></span>
      ${edV ? `<button class="btn ghost small" id="kbUpV">${v.video ? "Заменить видео" : "Загрузить видео"}</button>` : ""}</div>`}
    ${v.video || v.subs ? `<div class="kb-file"><i>${KBI.cc}</i><span class="tx"><b>${v.subs ? `Субтитры · ${kbPhr(v.phrases)}` : "Субтитры"}</b><small>${esc(subsNote)}${v.subs ? " · ищутся в базе знаний" : ""}</small></span>
      ${l.can_edit && edV ? `<button class="btn ghost small" id="kbSubs">${v.subs ? "Править" : "Написать"}</button>` : ""}</div>` : ""}
    ${(v.pdfs || []).map(p => `<div class="kb-file"><i>${KBI.doc}</i><span class="tx"><b>${esc(p.title)}</b><small>PDF${p.pages ? ` · ${p.pages} ${plural(p.pages, "страница", "страницы", "страниц")}` : ""}${p.size ? ` · ${kbSz(p.size)}` : ""}</small></span>
      <button class="btn ghost small" data-pdf="${esc(p.file_id)}">Открыть</button>${edV ? `<button class="linkbtn" data-pdfx="${esc(p.file_id)}">убрать</button>` : ""}</div>`).join("")}
    ${edV ? `<button class="linkbtn kb-add" id="kbUpP">${KBI.plus}Добавить PDF</button>` : ""}
    ${!edV && l.can_edit && l.cur && !l.work && l.status !== "archived" ? `<div class="kb-note">${KBI.info}<span>Опубликованную версию не меняют: сделайте новую версию, замените видео или PDF и отправьте на утверждение.</span><button class="btn ghost small" id="kbNewV">Новая версия</button></div>` : ""}</div>`;
}
function kbFilesWire() {
  const w = $("#kbFiles"); if (!w || !KB.l) return;
  const l = KB.l, v = l.work || l.cur || {};
  const on = (s, f) => { const el = $(s, w); if (el) el.onclick = f; };
  on("#kbUpV", () => kbPick("video/*,.mp4,.mov,.m4v,.3gp", f => kbUpVideo(v.id, f)));
  on("#kbUpP", () => kbPick("application/pdf,.pdf", f => kbUpPdf(v.id, f)));
  on("#kbSubs", () => kbSubsEdit(v.id));
  on("#kbNewV", () => kbAct("ver", l));
  on("[data-upc]", () => { const u = KB.up[v.id]; if (u) u.cancel = true; });
  on("[data-upx]", () => { delete KB.up[v.id]; kbFilesDraw(); });
  $$("[data-pdf]", w).forEach(b => b.onclick = async () => { try { const f = await api.kb_open(b.dataset.pdf); eqDocView({title: (v.pdfs.find(p => p.file_id === b.dataset.pdf) || {}).title || "PDF"}, f); } catch (e) { toast(errText(e), true); } });
  $$("[data-pdfx]", w).forEach(b => b.onclick = async () => {
    if (!(await ask("Убрать PDF из урока?", {ok: "Убрать"}))) return;
    try { KB.l = await api.kb_pdf_remove(v.id, b.dataset.pdfx); KB.card = {}; kbFilesDraw(); } catch (e) { toast(errText(e), true); }
  });
}
function kbFilesDraw() { const w = $("#kbFiles"); if (w && KB.l) { w.innerHTML = kbFilesHtml(KB.l); kbFilesWire(); } }
function kbPick(accept, fn) {
  const inp = document.createElement("input");
  inp.type = "file"; inp.accept = accept;
  inp.onchange = () => { const f = inp.files && inp.files[0]; if (f) fn(f); };
  inp.click();
}
const kbRead = blob => new Promise((ok, bad) => { const rd = new FileReader(); rd.onload = () => ok(rd.result); rd.onerror = () => bad(new Error("Файл не прочитался")); rd.readAsDataURL(blob); });
const kbSleep = ms => new Promise(ok => setTimeout(ok, ms));
/** the video of a version goes up in pieces, then it is made small in the background: «было 214 МБ → станет около 20 МБ» */
async function kbUpVideo(vid, file) {
  if (!/^video\//.test(file.type) && !/\.(mp4|mov|m4v|3gp)$/i.test(file.name)) return toast("Загрузите видео: MP4 или MOV", true);
  if (KB.up[vid] && !KB.up[vid].error) return toast("Подождите, пока загрузится предыдущее видео", true);
  const u = KB.up[vid] = {stage: "Загружаем видео", pct: 0, text: ""};
  const draw = () => { if (KB.l && (KB.l.work || {}).id === vid) kbFilesDraw(); };
  draw();
  try {
    const b = await api.kb_upload_begin(vid, file.name, file.size);
    u.uid = b.id;
    const step = Math.max(256 * 1024, Math.min(b.chunk || 4194304, 4194304));
    for (let off = 0; off < file.size;) {
      if (u.cancel) throw new Error("Загрузка отменена");
      const r = await api.kb_upload_chunk(b.id, off, await kbRead(file.slice(off, off + step)));
      off = r.got || off + step;
      u.pct = Math.round(off / file.size * 100); u.text = `${u.pct} % · ${kbSz(off)} из ${kbSz(file.size)}`; draw();
    }
    const {job} = await api.kb_upload_end(b.id);
    u.uid = null; u.stage = "Сжимаем видео"; u.pct = 0; u.text = "Готовим…"; draw();
    for (;;) {
      await kbSleep(1000);
      const j = await api.kb_job(job);
      if (j.state === "error") throw new Error(j.error || "Видео не удалось сжать");
      if (j.state === "done") break;
      u.pct = j.pct || 0;
      u.text = j.state === "queued" ? "Ждёт очереди…" : `${kbPct(u.pct)}${j.before_mb ? ` · было ${Math.round(j.before_mb)} МБ → станет около ${Math.max(1, Math.round(j.after_mb || 0))} МБ` : ""}`;
      draw();
    }
    delete KB.up[vid]; KB.card = {};
    toast("Видео загружено. Субтитры делаются из речи — это займёт пару минут");
    if (KB.open && KB.l && (KB.l.work || {}).id === vid) kbLessonPage();
  } catch (e) {
    if (u.uid) api.kb_upload_cancel(u.uid).catch(() => {});
    u.uid = null; u.error = errText(e); u.stage = "Видео не загрузилось"; draw();
  }
}
async function kbUpPdf(vid, file) {
  if (file.type !== "application/pdf" && !/\.pdf$/i.test(file.name)) return toast("Добавьте файл PDF", true);
  if (file.size > 15 * 1048576) return toast("PDF больше 15 МБ — сожмите его или оставьте нужные страницы", true);
  const stem = file.name.replace(/\.[^.]+$/, "").replace(/[_]+/g, " ").trim();
  const t = await askInput("PDF урока", [{label: "Название", value: stem}], {ok: "Добавить", text: "Например: «Таблица кодов ошибок»."});
  if (!t) return;
  try { KB.l = await api.kb_pdf_add(vid, file.name, await kbRead(file), t[0]); KB.card = {}; toast("PDF добавлен"); kbFilesDraw(); }
  catch (e) { toast(errText(e), true); }
}
async function kbSubsEdit(vid) {
  let s; try { s = await api.kb_subs(vid); } catch (e) { return toast(errText(e), true); }
  const box = modal(`<div class="m-h"><h3>Субтитры урока</h3><button class="x" data-close>×</button></div>
    <div class="m-b kb-subs"><p class="muted kb-hint">Каждая фраза — время «00:00:01.000 --> 00:00:04.000» и текст под ним. Исправьте слова, которые программа расслышала неверно.</p>
      <textarea class="input" id="kbSubT" spellcheck="true">${esc(s.vtt || "WEBVTT\n\n1\n00:00:00.000 --> 00:00:03.000\n")}</textarea></div>
    <div class="m-f"><button class="btn ghost" id="kbSubM">Сделать заново из речи</button><span class="grow"></span><button class="btn ghost" data-close>Отмена</button><button class="btn" id="kbSubS">Сохранить</button></div>`, {wide: true});
  $("#kbSubS", box).onclick = async () => {
    try { const r = await api.kb_subs_save(vid, $("#kbSubT", box).value); box._dirty = false; closeModal(); toast(`Субтитры сохранены: ${kbPhr(r.phrases)}`); kbLessonPage(); }
    catch (e) { toast(errText(e), true); }
  };
  $("#kbSubM", box).onclick = async () => {
    if (!(await ask("Сделать субтитры заново?", {ok: "Сделать", text: "Исправления в этих субтитрах пропадут: программа распознает речь видео ещё раз."}))) return;
    try { await api.kb_subs_make(vid); box._dirty = false; closeModal(); toast("Делаем субтитры из речи — это займёт пару минут"); kbLessonPage(); }
    catch (e) { toast(errText(e), true); }
  };
}

/* the aside: approval, versions, «вне клиники» */
function kbApprHtml(l) {
  const w = l.work; if (!w) return "";
  if (w.status === "review") {
    return `<div class="kb-appr"><h3>${KBI.shield}Версия ${w.n} ждёт ${l.director ? "вашего " : ""}утверждения</h3>
      <p>${w.sent_by ? `Отправил${/а$|я$/.test((w.sent_by.split(" ")[0] || "")) ? "а" : ""} ${esc(w.sent_by)}, ` : ""}${kbDY(w.sent_at)}${kbT(w.sent_at) ? ` в ${kbT(w.sent_at)}` : ""}.</p>${w.note ? `<p class="m">«${esc(w.note)}»</p>` : ""}
      ${l.can_approve || l.can_return ? `<div class="acts">${l.can_approve ? `<button class="btn" data-ka="approve">${KBI.check}Утвердить и опубликовать</button>` : ""}${l.can_return ? `<button class="btn ghost" data-ka="return">${KBI.ret}Вернуть на доработку</button>` : ""}</div>` : ""}
      <div class="rule">${KBI.info}<span>Утверждает только директор. После утверждения версия ${w.n} сразу появится во всех связанных карточках${l.cur ? `, версия ${l.cur.n} уйдёт в историю` : ""}.</span></div></div>`;
  }
  return `<div class="kb-appr draft"><h3>${KBI.pen}Версия ${w.n} — черновик</h3>
    <p>${l.cur ? `Сотрудники видят версию ${l.cur.n}, пока директор не утвердит эту.` : "Урок ещё не опубликован: его видят только те, кто его готовит."}</p>
    ${l.can_send || l.can_approve ? `<div class="acts">${l.can_send ? `<button class="btn" data-ka="send">${KBI.shield}Отправить на утверждение</button>` : ""}${l.can_approve ? `<button class="btn ${l.can_send ? "ghost" : ""}" data-ka="approve">${KBI.check}Утвердить и опубликовать</button>` : ""}</div>` : ""}</div>`;
}
function kbVersHtml(l) {
  if (!l.versions.length) return `<p class="muted kb-none">Версий пока нет.</p>`;
  return `<div class="kb-tl">${l.versions.map(v => `<div class="${v.status === "published" ? "pub" : v.status === "review" ? "cur" : ""}"><span class="h"><b>Версия ${v.n}</b>${kbSt(v.status)}</span>
    ${v.note ? `<p>${esc(v.note)}</p>` : ""}<small>${v.status === "published" || v.status === "old" ? `Утвердил${/а$|я$/.test((v.approved_by || "").split(" ")[0] || "") ? "а" : ""} ${esc(v.approved_by || "")} ${kbDY(v.approved_at)}${v.status === "published" && l.viewers ? ` · смотрели ${l.viewers} ${plural(l.viewers, "человек", "человека", "человек")}` : ""}`
      : `${esc(v.made_by || "")} · ${kbDY(v.made_at)}${v.dur_text ? ` · ${esc(v.dur_text)}` : ""}`}</small></div>`).join("")}</div>`;
}
function kbOutHtml(l) {
  const cl = l.cloud || {}, may = l.can_manage && l.status !== "archived";
  const sz = l.cur && l.cur.size ? kbSz(l.cur.size * 0.45) : "";
  return `<button class="kb-sw ${may ? "" : "dis"}" id="kbOut" ${may ? "" : "disabled"} role="switch" aria-checked="${l.outside ? "true" : "false"}"><span class="tg ${l.outside ? "" : "off"}"></span><span><b>Доступно вне клиники</b>
      <small>${l.outside ? `Копия 480p${sz ? ` (около ${sz})` : ""} лежит в облаке склада: урок можно смотреть с телефона через интернет.` : "Без отметки урок смотрят только в Wi-Fi клиники; вне клиники видны название, описание и PDF."}</small></span></button>
    ${cl.limit ? `<div class="kb-cl">${kbMeter("Облако склада", `${kbSz(cl.used)} из ${kbSz(cl.limit)}`, cl.used / cl.limit * 100)}</div>` : ""}
    ${l.can_manage ? "" : `<small class="muted kb-swn">Включает управляющий или директор.</small>`}`;
}
function kbAsideWire(body, l) {
  $$("[data-ka]", body).forEach(b => b.onclick = () => kbAct(b.dataset.ka, l));
  const o = $("#kbOut", body);
  if (o && !o.disabled) o.onclick = async () => {
    try { await api.kb_outside(l.id, !l.outside); toast(l.outside ? "Урок теперь только в Wi-Fi клиники" : "Урок доступен вне клиники: копия уйдёт в облако при следующем обмене"); KB.card = {}; kbLessonPage(); }
    catch (e) { await ask("Не получилось открыть урок вне клиники", {icon: "warn", ok: "Понятно", cancel: "Закрыть", text: errText(e)}); }
  };
}

/* ------------------------------------------------------------------ the player */
const kbPlMsg = (t, poster) => `<div class="kb-player">${poster ? `<img class="poster" src="${poster}" alt="">` : ""}<div class="msg">${KBI.info}<span>${esc(t)}</span></div></div>`;
/** saves where the playing video stopped (when another one starts or the screen changes) */
function kbStop() {
  const p = KB.player; KB.player = null;
  if (p && p.video && p.video.currentTime > 1 && !p.video.ended) { p.save(false); try { p.video.pause(); } catch (e) { /* gone */ } }
}
async function kbPlayerMount(el, lid, vid = "", o = {}) {
  if (!el) return;
  kbStop();
  el.innerHTML = `<div class="kb-player"><div class="msg">${KBI.clock}<span>Открываем видео…</span></div></div>`;
  let p;
  try { p = await api.kb_play(lid, vid); } catch (e) { el.innerHTML = kbPlMsg(errText(e), o.poster); return; }
  if (!p.video) { el.innerHTML = kbPlMsg("В этой версии нет видео — только PDF", p.thumb); return; }
  if (!p.url) { el.innerHTML = kbPlMsg(p.wait || "Видео ещё не пришло на этот компьютер", p.thumb); return; }
  const pos = p.progress && !p.progress.done && p.progress.pos > 5 && (!p.dur || p.progress.pos < p.dur - 5) ? p.progress.pos : 0;
  el.innerHTML = `<div class="kb-player real"><video controls playsinline preload="metadata" src="${esc(p.url)}" ${p.thumb ? `poster="${p.thumb}"` : ""}></video>
    ${pos ? `<span class="resume"><button type="button" class="go">${KBI.play}Продолжить с ${esc(p.progress.pos_text)}</button><button type="button" class="st">С начала</button></span>` : ""}</div>`;
  const video = $("video", el), chip = $(".resume", el);
  let last = Date.now(), sent = -1;
  const save = ended => {
    const t = ended ? video.duration || p.dur : video.currentTime;
    if (!ended && Math.abs(t - sent) < 1) return;
    sent = t; last = Date.now();
    api.kb_progress(p.id, t, video.duration || p.dur || 0, !!ended).then(pr => { if (o.onProgress) o.onProgress(pr); }).catch(() => {});
  };
  const me = KB.player = {video, save, lid, vid: p.id};
  if (p.subs) {
    api.kb_subs(p.id).then(s => {
      if (!s.vtt || KB.player !== me) return;
      const tr = document.createElement("track");
      tr.kind = "subtitles"; tr.srclang = "ru"; tr.label = "Русские субтитры"; tr.default = true;
      tr.src = URL.createObjectURL(new Blob([s.vtt], {type: "text/vtt"}));
      video.appendChild(tr);
      tr.addEventListener("load", () => { try { tr.track.mode = "showing"; } catch (e) { /* old engine */ } });
    }).catch(() => {});
  }
  if (pos) video.addEventListener("loadedmetadata", () => { if (video.currentTime < 1) video.currentTime = pos; }, {once: true});
  video.addEventListener("play", () => { if (chip) chip.remove(); });
  video.addEventListener("timeupdate", () => { if (!video.paused && Date.now() - last > 10000) save(false); });
  video.addEventListener("pause", () => { if (!video.ended) save(false); });
  video.addEventListener("ended", () => save(true));
  video.addEventListener("error", () => { if (KB.player === me) el.innerHTML = kbPlMsg("Видео не открылось. Обновите страницу и нажмите ещё раз.", p.thumb); });
  if (chip) {
    $(".go", chip).onclick = () => { video.currentTime = pos; video.play().catch(() => {}); };
    $(".st", chip).onclick = () => { video.currentTime = 0; video.play().catch(() => {}); };
  }
  if (o.autoplay) video.play().catch(() => {});
}

/* ------------------------------------------------------------------ «Журнал» */
async function kbJournal() {
  const body = $("#stockBody");
  let rows; try { rows = await api.kb_journal(); } catch (e) { body.innerHTML = `<div class="empty"><b>${esc(errText(e))}</b></div>`; return; }
  body.innerHTML = `<div class="eqs kb"><div class="eqs-head"><h2>Журнал</h2><span class="eqs-chip">${rows.length} ${plural(rows.length, "запись", "записи", "записей")}</span><span class="grow"></span></div>
    ${rows.length ? `<section class="eqs-card eqs-tcard"><table class="tbl eqs-reg kb-jr"><thead><tr><th>Когда</th><th>Урок</th><th>Что сделано</th><th>Кто</th></tr></thead><tbody>
      ${rows.map(j => `<tr ${j.lesson_id ? `data-l="${esc(j.lesson_id)}"` : ""}><td class="kb-when">${kbDY(j.at)}<small>${kbT(j.at)}</small></td><td><b>${esc(j.title || "Урок удалён")}</b><small class="muted kb-num">${esc(j.number || "")}</small></td>
        <td>${esc(j.action_title)}${j.note ? `<small class="muted kb-jn">${esc(j.note)}</small>` : ""}</td><td>${esc(j.who || "программа")}</td></tr>`).join("")}</tbody></table></section>`
      : `<div class="empty"><b>Записей пока нет</b><span>Здесь видно, кто создал, изменил, отправил и утвердил каждый урок.</span></div>`}</div>`;
  $$("tr[data-l]", body).forEach(tr => tr.onclick = () => kbOpen(tr.dataset.l));
}

/* ------------------------------------------------------------------ «Хранение» */
async function kbStorage() {
  const body = $("#stockBody"), st = await api.kb_storage();
  const cl = st.cloud || {}, ca = st.cache || {}, demand = st.mode === "demand", may = can("settings");
  const used = st.disk_total ? (st.disk_total - st.disk_free) / st.disk_total * 100 : 0;
  body.innerHTML = `<div class="eqs kb"><div class="eqs-head"><h2>Хранение</h2><span class="eqs-chip">${st.files} ${plural(st.files, "файл", "файла", "файлов")} · ${kbSz(st.bytes)}</span><span class="grow"></span></div>
    <div class="eqs-tiles kb-tiles">
      <div class="eqs-tile"><i>${KBI.book}</i><span>Видеотека клиники</span><b>${kbSz(st.bytes)}</b></div>
      <div class="eqs-tile ok"><i>${KBI.disk}</i><span>На этом компьютере</span><b>${kbSz(st.here_bytes)}</b></div>
      <div class="eqs-tile"><i>${KBI.clock}</i><span>Кэш просмотра</span><b>${kbSz(ca.bytes)}</b></div>
      <div class="eqs-tile"><i>${KBI.cloud}</i><span>Вне клиники</span><b>${st.outside} ${plural(st.outside, "урок", "урока", "уроков")}</b></div></div>
    <div class="kb-store2">
      <section class="eqs-card kb-sec"><h3>Видео на этом компьютере</h3>
        <div class="kb-opts" role="radiogroup">
          <button class="kb-opt ${demand ? "" : "on"}" data-mode="all" role="radio" aria-checked="${!demand}" ${may ? "" : "disabled"}><i></i><span><b>Хранить все видео</b>
            <small>Видео каждого урока заранее приходит сюда с других компьютеров клиники: смотреть можно сразу, даже если они выключены.</small></span></button>
          <button class="kb-opt ${demand ? "on" : ""}" data-mode="demand" role="radio" aria-checked="${demand}" ${may ? "" : "disabled"}><i></i><span><b>Скачивать по запросу</b>
            <small>Видео не занимает место заранее: при просмотре нужные части приходят с другого компьютера клиники — он должен быть включён. Досмотренное видео остаётся здесь, недосмотренные — в кэше до ${kbSz(ca.max || 2147483648)}.</small></span></button></div>
        <div class="kb-note">${KBI.info}<span>Уже скачанные видео остаются на компьютере. Настройка — только для этого компьютера${may ? "" : "; меняет тот, у кого есть право «Настройки»"}.</span></div></section>
      <section class="eqs-card kb-sec"><h3>Место</h3><div class="kb-meters">
        ${kbMeter("Видеотека на этом компьютере", `${kbSz(st.here_bytes)} из ${kbSz(st.bytes)}`, st.bytes ? st.here_bytes / st.bytes * 100 : 0, true)}
        ${kbMeter("Кэш просмотра", `${kbSz(ca.bytes)} из ${kbSz(ca.max || 2147483648)}`, (ca.bytes || 0) / (ca.max || 2147483648) * 100, true)}
        ${kbMeter("Диск", `свободно ${kbSz(st.disk_free)} из ${kbSz(st.disk_total)}`, used, true)}
        ${cl.limit ? kbMeter("Облако склада — уроки вне клиники и фото", `${kbSz(cl.used)} из ${kbSz(cl.limit)}`, cl.used / cl.limit * 100) : `<div class="kb-note">${KBI.cloud}<span>Облако склада не подключено или не ответило — уроки смотрят только в Wi-Fi клиники.</span></div>`}</div>
        <small class="muted kb-swn">В облако уходят только копии 480p уроков с отметкой «Вне клиники» и PDF опубликованных уроков; данные пациентов туда не попадают.</small></section></div></div>`;
  $$("[data-mode]", body).forEach(b => b.onclick = async () => {
    if (b.classList.contains("on") || !may) return;
    try { await api.kb_storage_save({mode: b.dataset.mode}); toast(b.dataset.mode === "demand" ? "Новые видео будут приходить при просмотре" : "Все видео уроков придут на этот компьютер при обмене"); kbStorage(); }
    catch (e) { toast(errText(e), true); }
  });
}

/* ------------------------------------------------------------------ the tab «Обучение и инструкции» of a card */
/** the place of the tab's content; kbCardMount(id, owner, oid, o) fills it. o = {name, model, section} */
function kbCardHtml(id, cls = "") { return `<div class="kb kb-card ${cls}" id="${id}"></div>`; }
const kbCardKey = (owner, oid) => `${owner}:${oid}`;
/** the published lessons of a card (the badge of its tab) */
async function kbCardCount(owner, oid, badge) {
  if (!kbCan()) return null;
  try {
    const d = KB.card[kbCardKey(owner, oid)] = await api.kb_card(owner, oid);
    const el = typeof badge === "string" ? $(badge) : badge;
    if (el) { el.textContent = d.count || ""; el.hidden = !d.count; }
    return d;
  } catch (e) { return null; }
}
async function kbCardMount(id, owner, oid, o = {}) {
  const el = document.getElementById(id); if (!el) return;
  let d;  // always read again: the progress changes while one watches
  try { d = KB.card[kbCardKey(owner, oid)] = await api.kb_card(owner, oid); } catch (e) { el.innerHTML = `<p class="muted">${esc(errText(e))}</p>`; return; }
  if (!document.getElementById(id)) return;
  const sel = (o.sel && d.rows.find(r => r.id === o.sel)) || d.rows.find(r => r.id === d.next) || d.rows.find(r => r.status === "published") || null;
  const pdfs = d.pdfs || [];
  const note = d.model ? `Уроки модели «${esc(d.model)}» и этой карточки: их видит каждая единица этой модели в клинике` : owner === "material" ? "Уроки этого материала: как хранить, готовить и применять" : "Уроки этой карточки: как работать, ухаживать и обрабатывать";
  const add = d.can_add ? `<button class="btn ghost small" data-kbadd>${KBI.plus}${canAny("kb_edit", "kb_manage") ? "Добавить урок" : "Предложить видео"}</button>` : "";
  const doc = p => `<button class="kb-doc" data-did="${esc(p.id)}"><span class="kb-pdf">${KBI.doc}<em>PDF</em></span><span class="tx"><b>${esc(p.title)}</b><small>PDF${p.pages ? ` · ${p.pages} ${plural(p.pages, "страница", "страницы", "страниц")}` : ""}${p.size ? ` · ${kbSz(p.size)}` : ""}</small></span></button>`;
  const head = `<div class="kb-ph"><span class="tx"><h3>Обучение и инструкции</h3><small>${note}</small></span>${add}</div>`;
  if (!d.rows.length) {
    el.innerHTML = `${head}<div class="kb-empty-c"><i>${KBI.book}</i><span><b>Уроков пока нет</b><small>${d.can_add ? "Снимите на телефон, как работать с этим предметом и как его обрабатывать (30 секунд – 3 минуты), и добавьте урок: его опубликует директор." : "Когда в базе знаний появятся уроки для этой карточки, они будут здесь."}</small></span></div>
      ${pdfs.length ? `<span class="kb-sub">Инструкции производителя · ${pdfs.length}</span><div class="kb-docs">${pdfs.map(doc).join("")}</div>` : ""}`;
    kbCardWire(el, id, owner, oid, o, d, null);
    return;
  }
  const st = r => r.status !== "published" ? `<small>${r.status === "review" ? "Ждёт утверждения директора" : "Черновик — откройте, чтобы загрузить видео"}</small>`
    : r.progress.done ? `<small class="ok">${KBI.ok}Изучено ${kbD(r.progress.finished_at)}</small>`
    : r.progress.pct ? `<small class="go">${KBI.clock}Остановились на ${esc(r.progress.pos_text || "0:00")} · ${kbPct(r.progress.pct)}</small>` : `<small>Не начато</small>`;
  const row = r => `<button class="kb-les ${sel && r.id === sel.id ? "on" : ""}" data-les="${esc(r.id)}">${kbCov(r, {cls: "s", pct: r.status === "published" && !r.progress.done ? r.progress.pct : 0, done: r.progress.done, rb: r.status !== "published" ? r.status : ""})}
    <span class="tx"><b>${esc(r.title)}</b>${st(r)}</span></button>`;
  const cv = sel && sel.cur || {};
  el.innerHTML = `${head}<div class="kb-tab1"><div class="kb-tp"><div id="${id}P"></div>
      ${sel ? `<h4>${esc(sel.title)}</h4><div class="kb-meta">${[cv.n ? `в. ${cv.n}${cv.approved_at ? ` от ${kbDY(cv.approved_at)}` : ""}` : "", cv.dur_text, sel.positions.join(", "), (sel.source_title || "").toLowerCase()].filter(Boolean).map(m => `<span>${esc(m)}</span>`).join("")}</div>
      ${sel.description ? `<p class="kb-desc">${esc(sel.description)}</p>` : ""}${(cv.pdfs || []).length ? `<div class="kb-docs kb-lpdf">${cv.pdfs.map(p => `<button class="kb-doc" data-kpdf="${esc(p.file_id)}"><span class="kb-pdf">${KBI.doc}<em>PDF</em></span><span class="tx"><b>${esc(p.title)}</b><small>PDF урока${p.pages ? ` · ${p.pages} стр.` : ""}</small></span></button>`).join("")}</div>` : ""}
      ${canAny("kb_edit", "kb_manage") || sel.can_edit ? `<button class="linkbtn kb-open" data-open="${esc(sel.id)}">Открыть урок в базе знаний${KBI.chev}</button>` : ""}` : ""}</div>
    <div class="kb-list"><span class="kb-sub">Уроки · ${d.rows.length}</span>${d.rows.map(row).join("")}
      ${pdfs.length ? `<span class="kb-sub kb-sub2">Инструкции производителя · ${pdfs.length}</span>${pdfs.map(doc).join("")}` : ""}</div></div>
    <div class="kb-foot">${KBI.info}<small>Урок продолжится с того места, где вы остановились, — на этом компьютере и в телефоне. Субтитры включаются кнопкой в плеере.</small></div>`;
  kbCardWire(el, id, owner, oid, o, d, sel);
  const pl = document.getElementById(id + "P");
  if (sel && sel.status === "published") kbPlayerMount(pl, sel.id, "", {poster: sel.thumb, onProgress: pr => { sel.progress = pr; }});
  else if (pl) pl.innerHTML = kbPlMsg(sel ? "Урок ещё не опубликован" : "Выберите урок");
}
function kbCardWire(el, id, owner, oid, o, d, sel) {
  const add = $("[data-kbadd]", el);
  if (add) add.onclick = () => kbAdd({owner, oid, model: owner === "material" ? "" : (d.model || o.model || ""), name: o.name || ""});
  $$("[data-les]", el).forEach(b => b.onclick = () => {
    const r = d.rows.find(x => x.id === b.dataset.les); if (!r) return;
    if (r.status !== "published") return kbOpen(r.id, kbHere());
    kbStop();
    kbCardMount(id, owner, oid, {...o, sel: r.id});
  });
  $$("[data-did]", el).forEach(b => b.onclick = async () => { try { const f = await api.media_open(owner, b.dataset.did); eqDocView({title: (d.pdfs.find(p => p.id === b.dataset.did) || {}).title || "Инструкция"}, f); } catch (e) { toast(errText(e), true); } });
  $$("[data-kpdf]", el).forEach(b => b.onclick = async () => { try { const f = await api.kb_open(b.dataset.kpdf); eqDocView({title: $("b", b).textContent}, f); } catch (e) { toast(errText(e), true); } });
  $$("[data-open]", el).forEach(b => b.onclick = () => kbOpen(b.dataset.open, kbHere()));
}
