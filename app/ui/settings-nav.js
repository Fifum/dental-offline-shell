"use strict";
/* 2.13: settings by sections — a list on the left shows one section at a time; the search above finds a setting
   in any section by its words. The chosen section is remembered on this computer.
   3.24: a director spent long looking for settings. Now «Обзор» comes first (what is set up and what is not; a card leads to its
   block), the sections are named by what is inside, the owner's reports have a section of their own; the search knows synonyms
   («бот» → the report in Telegram, «флешка» → the backups, a word typed in the English layout) and the settings kept on other
   screens («права» → «Сотрудники»), lists what it found under the field (↑ ↓ Enter) and takes you to the block, which lights up.
   A red message or warning that leads to a setting gets a button to that block (settingsLinkFor, setLink, toast in app.js). */
const SET_SECS = [
  ["overview", "Обзор", "Что настроено, а что нет"],
  ["dp", "Dentist Plus", "Вход в API, обмен, перенос, что хранить"],
  ["reports", "Отчёты владельцу", "Telegram-бот и почта: день, неделя, месяц"],
  ["money", "Касса и оплаты", "Касса (ККТ), бонусы, сертификаты, СБП"],
  ["patients", "Снимки и планшет", "Визиограф, планшет для анкет и подписей"],
  ["ai", "Голос и ИИ", "Диктовка, голоса сотрудников, ИИ"],
  ["net", "Компьютеры и сеть", "Сеть клиники, облако, обновления"],
  ["phone", "Телефоны", "Подключить телефон, QR-код клиники"],
  ["data", "Данные и защита", "Резервные копии, шифрование, перенос базы"],
  ["general", "Вид и помощь", "Тема, подсказки, руководство"],
];
const SET_ICON = {
  overview: '<svg viewBox="0 0 24 24"><rect x="3.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.8"/><path d="m14 17 2 2 4-4.5"/></svg>',
  dp: '<svg viewBox="0 0 24 24"><path d="M20 11a8 8 0 0 0-14.6-4.4M4 4v3.5h3.5M4 13a8 8 0 0 0 14.6 4.4M20 20v-3.5h-3.5"/></svg>',
  reports: '<svg viewBox="0 0 24 24"><path d="M21 3.5 3 10.6l6.6 2.6L21 3.5zM9.6 13.2l2.6 6.8L21 3.5"/></svg>',
  money: '<svg viewBox="0 0 24 24"><rect x="3" y="6" width="18" height="13" rx="2.5"/><path d="M3 10.5h18M7 15h3"/></svg>',
  patients: '<svg viewBox="0 0 24 24"><rect x="5" y="3" width="14" height="18" rx="2.5"/><path d="M10 18h4"/></svg>',
  ai: '<svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/></svg>',
  net: '<svg viewBox="0 0 24 24"><rect x="3" y="4" width="11" height="8" rx="1.5"/><rect x="10" y="12" width="11" height="8" rx="1.5"/><path d="M6 12v3.5h4M18 12V8.5h-4"/></svg>',
  phone: '<svg viewBox="0 0 24 24"><rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M10.5 18.5h3"/></svg>',
  data: '<svg viewBox="0 0 24 24"><path d="M12 3.5 5 6v5.5c0 4.2 3 7.6 7 9 4-1.4 7-4.8 7-9V6z"/><path d="m9 12 2 2 4-4"/></svg>',
  general: '<svg viewBox="0 0 24 24"><path d="M4 7h10M18 7h2M4 12h4M12 12h8M4 17h12M20 17h0"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="17" r="2"/></svg>',
};
const SET_ICON_MORE = {
  backup: '<svg viewBox="0 0 24 24"><ellipse cx="12" cy="6" rx="7" ry="2.8"/><path d="M5 6v6c0 1.5 3.1 2.8 7 2.8s7-1.3 7-2.8V6M5 12v6c0 1.5 3.1 2.8 7 2.8s7-1.3 7-2.8v-6"/></svg>',
  fiscal: '<svg viewBox="0 0 24 24"><path d="M6 3.5h12v17l-2-1.4-2 1.4-2-1.4-2 1.4-2-1.4-2 1.4z"/><path d="M9 8h6M9 11.5h6M9 15h3"/></svg>',
  cloud: '<svg viewBox="0 0 24 24"><path d="M7 18.5a4.5 4.5 0 0 1-.6-9 6 6 0 0 1 11.5 1.6A3.8 3.8 0 0 1 17.5 18.5z"/></svg>',
  update: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5v8M8.5 12.5 12 16l3.5-3.5"/></svg>',
  files: '<svg viewBox="0 0 24 24"><rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><circle cx="9" cy="10" r="1.8"/><path d="m4 17.5 5-4.5 4 3.5 3-2.5 4 3.5"/></svg>',
  go: '<svg viewBox="0 0 24 24"><path d="M5 12h13M13 6.5l5.5 5.5-5.5 5.5"/></svg>',
};
const OV_ICON = {dp: SET_ICON.dp, reports: SET_ICON.reports, backup: SET_ICON_MORE.backup, security: SET_ICON.data, fiscal: SET_ICON_MORE.fiscal,
  net: SET_ICON.net, cloud: SET_ICON_MORE.cloud, update: SET_ICON_MORE.update, tablet: SET_ICON.patients, files: SET_ICON_MORE.files, voice: SET_ICON.ai};
const OV_TONE = {ok: "in", warn: "out", off: "off", info: "move"};
const OV_ORDER = {warn: 0, info: 1, ok: 2, off: 3};
/* what is set up on other screens — the search finds it too and opens that screen */
const SET_ELSEWHERE = [
  {view: "staff", title: "Сотрудники, должности и права", where: "экран «Сотрудники»",
    keys: "права доступ доступа роль роли должность должности сотрудник сотрудники логин пароль сотрудника учетная запись пин pin уволить"},
  {view: "shifts", title: "Графики работы персонала", where: "экран «Графики работы»", keys: "график графики смены расписание врачей рабочие часы табель выходные"},
  {view: "refs", title: "Шаблоны документов, прайс, реквизиты", where: "экран «Шаблоны и прайс»",
    keys: "шаблоны документов договор согласие прайс услуги цены реквизиты инн огрн название клиники печать лицензия"},
  {view: "accounting", title: "Зарплата: схемы оплаты и мотивация", where: "экран «Бухгалтерия»", keys: "зарплата оклад процент схема оплаты мотивация премия"},
  {view: "director", title: "План клиники на месяц", where: "экран «Директор»", keys: "план выручки план приемов цель kpi прогноз"},
  {view: "stock", title: "Склад: остатки, поставщики, списание", where: "экран «Склад и материалы»",
    keys: "склад минимальный остаток поставщики списание материалы автосписание"},
  {view: "equipment", title: "Оборудование: ТО и напоминания", where: "экран «Оборудование»", keys: "то техобслуживание обслуживание оборудование сроки напоминания амортизация"},
  {view: "marketing", title: "CRM: правила задач и рассылки", where: "экран «CRM»", keys: "crm срм рассылки смс sms whatsapp ватсап напоминания пациентам задачи обзвон"},
  {view: "lab", title: "Лаборатории и техники", where: "экран «Лаборатория»", keys: "лаборатория лаборатории зуботехническая заказ-наряд техник"},
];
const SET_OFTEN = [["themePanel", "Тема"], ["dpConnPanel", "Логин и пароль API"], ["dayRepPanel", "Telegram-бот и получатели"],
  ["backupPanel", "Копия на флешку"], ["fiscalPanel", "Касса (ККТ)"], ["tabletPanel", "Планшет"], ["updatePanel", "Обновление программы"]];
/* a red message that leads to a setting → its block (first match; only messages that speak of a setting) */
const SET_LINKS = [
  [/компьютере-сервере|настройках (оборудования|склада)/i, null],
  [/отч[её]т|telegram|телеграм|токен бота|почт[аы] не|пароль почты|пароль приложения/i, "dayRepPanel", "Настроить отчёт"],
  [/резервн/i, "backupPanel", "Открыть резервные копии"],
  [/планшет/i, "tabletPanel", "Подключить планшет"],
  [/сбп|бонус|сертификат/i, "loyalPanel", "Открыть «Бонусы и СБП»"],
  [/облак|подписк/i, "cloudPanel", "Открыть облако"],
  [/настройках переноса|перенос[а-яё]* медкарт/i, "dpSetPanel", "Открыть перенос в Dentist Plus"],
  [/dentist plus|логин[а-яё]* и парол|\bapi\b/i, "dpConnPanel", "Открыть подключение к Dentist Plus"],
  [/сет[ьи] клиники|брандмауэр/i, "netPanel", "Открыть «Сеть клиники»"],
  [/(^|[^а-яё])ии([^а-яё]|$)|ollama|модел|голос|диктов|реч[иь]/i, "aiPanel", "Открыть «Голос и ИИ»"],
  [/ккт|фискал|чек/i, "fiscalPanel", "Открыть кассу (ККТ)"],
  [/визиограф|снимк/i, "filesPanel", "Открыть «Снимки»"],
  [/обновлени/i, "updatePanel", "Открыть обновления"],
];
const SET_LINK_TRIGGER = /настро|токен бота|пароль приложения|логин или пароль|«старт»/i;
let setSec = "overview", setOvWarn = 0, setFoundAt = -1;
try { setSec = localStorage.getItem("dd.setSec") || setSec; } catch (e) { /* private mode */ }
if (!SET_SECS.some(s => s[0] === setSec)) setSec = "overview";

const setNorm = s => String(s || "").toLowerCase().replace(/ё/g, "е");
const SET_EN = "qwertyuiop[]asdfghjkl;'zxcvbnm,.`", SET_RU = "йцукенгшщзхъфывапролджэячсмитьбюё";
const setLayout = q => [...q].map(c => { const i = SET_EN.indexOf(c); return i < 0 ? c : SET_RU[i]; }).join("");
/* words, not letters inside words: «бот» finds «бота», «ботом», not «работы» or «разработчика» */
const SET_SPLIT = /[^a-z0-9а-я]+/;
const setWords = q => setNorm(q).split(SET_SPLIT).filter(Boolean);
const setToks = s => setNorm(s).split(SET_SPLIT).filter(Boolean);
const setHas = (toks, w) => toks.some(x => x.startsWith(w));

function setPanels() {  // 3.2: hidden SaaS panels are not found by the search either
  const addon = document.body.classList.contains("addon");
  return $$("#view-settings .settings > [data-sec]").filter(p => !(addon && p.matches("[data-saas]:not(.saas-keep)")));
}
function setTitle(p) { const h = p.querySelector(":scope > h3, :scope > summary"); return h ? h.textContent.trim() : ""; }
const setSecName = k => (SET_SECS.find(s => s[0] === k) || [k, k])[1];
function setHay(p) {
  return setToks(p.textContent + " " + [...p.querySelectorAll("input,select,textarea")].map(x => x.placeholder || "").join(" ") + " " + (p.dataset.keys || ""));
}
/** What the words find: the blocks of «Настройки» (best first: the words in the title, then in the synonyms) and other screens. */
function setFind(words) {
  if (!words.length) return {panels: [], other: []};
  const score = p => { const t = setToks(setTitle(p)), k = setToks(p.dataset.keys); return words.reduce((n, w) => n + (setHas(t, w) ? 3 : setHas(k, w) ? 2 : 1), 0); };
  const panels = setPanels().filter(p => p.dataset.sec !== "overview").map(p => [p, setHay(p)]).filter(([, h]) => words.every(w => setHas(h, w)))
    .map(([p]) => [p, score(p)]).sort((a, b) => b[1] - a[1]).map(x => x[0]);
  const other = SET_ELSEWHERE.filter(e => canView(e.view) && words.every(w => setHas(setToks(e.title + " " + e.keys), w)));
  return {panels, other};
}
function setQuery() {
  const raw = $("#setSearch").value;
  let words = setWords(raw), r = setFind(words), fixed = "";
  if (words.length && !r.panels.length && !r.other.length) {  // typed in the English layout: «,jn» → «бот»
    const w2 = setWords(setLayout(setNorm(raw))), r2 = setFind(w2);
    if (r2.panels.length || r2.other.length) { words = w2; r = r2; fixed = w2.join(" "); }
  }
  return {words, fixed, ...r};
}
function setDraw() {
  const q = setQuery(), words = q.words, hit = {};
  setPanels().forEach(p => {
    const show = words.length ? q.panels.includes(p) : p.dataset.sec === setSec;
    p.classList.toggle("set-off", !show);
    if (words.length && show) hit[p.dataset.sec] = (hit[p.dataset.sec] || 0) + 1;
  });
  $("#setNav").innerHTML = SET_SECS.map(([k, t, sub]) => `<button type="button" data-sec="${k}" class="${!words.length && k === setSec ? "on" : ""}${words.length && !hit[k] ? " dim" : ""}"${!words.length && k === setSec ? ' aria-current="page"' : ""}>
      ${SET_ICON[k]}<span><b>${esc(t)}</b><small>${esc(sub)}</small></span>${words.length && hit[k] ? `<i class="cnt">${hit[k]}</i>`
      : k === "overview" && setOvWarn ? `<i class="cnt bad" title="Требуют внимания: ${setOvWarn}">${setOvWarn}</i>` : ""}</button>`).join("");
  $$("#setNav button").forEach(b => b.onclick = () => settingsGo(b.dataset.sec));
  let none = $("#setNone");
  if (!none) { none = document.createElement("div"); none.id = "setNone"; none.className = "empty"; $("#view-settings .settings").appendChild(none); }
  none.hidden = !words.length || q.panels.length > 0;
  none.innerHTML = q.other.length ? `<b>В «Настройках» этого нет</b><span>Это настраивается на другом экране — выберите его в списке под полем поиска</span>`
    : `<b>Ничего не нашлось</b><span>Попробуйте другое слово: бот, пароль, флешка, касса, планшет — или выберите раздел слева</span>`;
  setFoundDraw(q);
}
/** The list under the search field: the blocks it found and the other screens; ↑ ↓ Enter, a click. */
function setFoundDraw(q) {
  const box = $("#setFound"), inp = $("#setSearch");
  if (!q.words.length) { box.hidden = true; inp.setAttribute("aria-expanded", "false"); setFoundAt = -1; return; }
  const items = q.panels.slice(0, 8).map(p => `<button type="button" role="option" class="sf-item" data-go="${esc(p.id)}"><i>${SET_ICON[p.dataset.sec] || ""}</i>`
      + `<span><b>${esc(setTitle(p))}</b><small>${esc(setSecName(p.dataset.sec))}</small></span></button>`)
    .concat(q.other.slice(0, 4).map(e => `<button type="button" role="option" class="sf-item sf-other" data-view="${esc(e.view)}"><i>${SET_ICON_MORE.go}</i>`
      + `<span><b>${esc(e.title)}</b><small>${esc(e.where)}</small></span></button>`));
  box.innerHTML = (q.fixed ? `<div class="sf-note">Показано для «${esc(q.fixed)}»</div>` : "")
    + (items.length ? items.join("") : `<div class="sf-note">Ничего не нашлось. Попробуйте: бот, пароль, флешка, касса</div>`);
  box.hidden = false; inp.setAttribute("aria-expanded", "true");
  setFoundAt = items.length ? 0 : -1;
  setFoundMark();
  $$(".sf-item", box).forEach(b => b.onmousedown = e => { e.preventDefault(); setFoundOpen(b); });
}
function setFoundMark() { $$("#setFound .sf-item").forEach((b, i) => { b.classList.toggle("on", i === setFoundAt); b.setAttribute("aria-selected", i === setFoundAt ? "true" : "false"); }); }
function setFoundOpen(b) {
  if (!b) return;
  if (b.dataset.view) { $("#setSearch").value = ""; setDraw(); show(b.dataset.view); return; }
  settingsGo(b.dataset.go);
}
/** Light up a block for a moment (after a jump from the search, the overview, a red message). */
function setFlash(el) {
  if (!el) return;
  el.classList.remove("set-flash"); void el.offsetWidth; el.classList.add("set-flash");
  clearTimeout(el._flashT); el._flashT = setTimeout(() => el.classList.remove("set-flash"), 2400);
}
/** Open a section (or the section of a panel: settingsGo("updatePanel")), scroll to the panel and light it up.
 *  `o.focus` — a selector inside the panel to scroll to instead (drawn later: tried for a second). */
function settingsGo(secOrPanel, o = {}) {
  const panel = document.getElementById(secOrPanel);
  setSec = panel && panel.dataset.sec ? panel.dataset.sec : SET_SECS.some(s => s[0] === secOrPanel) ? secOrPanel : setSec;
  try { localStorage.setItem("dd.setSec", setSec); } catch (e) { /* ignore */ }
  $("#setSearch").value = "";
  setDraw();
  const box = $("#view-settings .settings");
  if (!panel) { if (box) box.scrollTop = 0; return; }
  if (panel.tagName === "DETAILS") panel.open = true;
  const smooth = !(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  let tries = 0;
  const go = () => {
    const el = o.focus ? panel.querySelector(o.focus) : null;
    if (o.focus && !el && ++tries < 10) { setTimeout(go, 100); return; }
    (el || panel).scrollIntoView({behavior: smooth ? "smooth" : "auto", block: el ? "center" : "start"});
    if (o.flash !== false) setFlash(el || panel);
  };
  setTimeout(go, 60);
}
/** From any screen: «Настройки» at that block (or another screen: {view}). A dialog with typed data asks first. */
async function settingsOpen(target, o) {
  const tv = target && typeof target === "object" ? target.view : "";
  if (!canView(tv || "settings")) return false;
  if (!$("#modal").hidden && !$("#modal").classList.contains("leaving")) {
    await requestCloseModal();
    if (!$("#modal").hidden && !$("#modal").classList.contains("leaving")) return false;
  }
  if (tv) { show(tv); return true; }
  if (S.view !== "settings") show("settings");
  setTimeout(() => settingsGo(target || "overview", o), 80);
  return true;
}
/** The block of «Настройки» a message speaks of: {go, label} or null (only a message that speaks of a setting). */
function settingsLinkFor(text) {
  const t = String(text || "");
  if (!SET_LINK_TRIGGER.test(t)) return null;
  for (const [re, go, label] of SET_LINKS) if (re.test(t)) return go ? {go, label} : null;
  return {go: "overview", label: "Открыть настройки"};
}
/** A button to a block of «Настройки» inside a warning (HTML); without the right «Настройки» — who sets it up. */
function setLink(go, label = "Открыть настройки") {
  return canView("settings") ? `<button type="button" class="btn small ghost set-go" data-set-go="${esc(go)}">${esc(label)}</button>`
    : `<span class="set-who">Настраивает директор</span>`;
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-set-go]");
  if (b) { e.preventDefault(); settingsOpen(b.dataset.setGo); }
});

/* ------------------------------------------------------------- «Обзор» */
async function loadSettingsOverview() {
  const box = $("#ovBody"); if (!box) return;
  let r;
  try { r = await api.settings_overview(); } catch (e) { box.innerHTML = `<div class="warn-line bad">${esc(errText(e))}</div>`; return; }
  const seen = new Set(setPanels().map(p => p.id));
  const items = r.items.filter(x => seen.has(x.panel)).sort((a, b) => OV_ORDER[a.state] - OV_ORDER[b.state]);
  setOvWarn = items.filter(x => x.state === "warn").length;
  box.innerHTML = actTiles(items.map(x => actTile({icon: OV_ICON[x.key] || SET_ICON.general, title: esc(x.title), sub: esc(x.text),
    tone: OV_TONE[x.state] || "off", data: {ov: x.panel, state: x.state}})), "Что настроено", "status");
  $$("[data-ov]", box).forEach(b => b.onclick = () => settingsGo(b.dataset.ov));
  if (!$("#setSearch").value.trim()) setDraw();
}
function drawSettingsOften() {
  const host = $("#ovOften"); if (!host) return;
  const seen = new Set(setPanels().map(p => p.id));
  host.innerHTML = SET_OFTEN.filter(([id]) => seen.has(id)).map(([id, t]) => `<button type="button" class="set-chip" data-often="${id}">${esc(t)}</button>`).join("");
  $$("[data-often]", host).forEach(b => b.onclick = () => settingsGo(b.dataset.often));
}

const setInp = $("#setSearch");
setInp.addEventListener("input", setDraw);
setInp.addEventListener("focus", () => { if (setInp.value.trim()) setDraw(); });
setInp.addEventListener("blur", () => setTimeout(() => { $("#setFound").hidden = true; setInp.setAttribute("aria-expanded", "false"); }, 120));
setInp.addEventListener("keydown", e => {
  const items = $$("#setFound .sf-item");
  if (e.key === "Escape") { e.target.value = ""; setDraw(); return; }
  if (!items.length || $("#setFound").hidden) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    setFoundAt = (setFoundAt + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
    setFoundMark(); items[setFoundAt].scrollIntoView({block: "nearest"});
  } else if (e.key === "Enter") { e.preventDefault(); setFoundOpen(items[Math.max(0, setFoundAt)]); }
});
drawSettingsOften();
setDraw();
