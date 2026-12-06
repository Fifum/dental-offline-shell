"use strict";
/* Dental Desk — склад в телефоне. A static PWA over the cloud of the stock (cloud/stock/functions/stock/index.ts):
   the clinic code once → who are you → a personal 6-digit PIN; rows of the stock live in IndexedDB (works offline),
   operations go to a queue with their own id (`op`), so a repeat after a lost answer is done once.
   3.18.3: the personal QR («Подключить мой телефон» at the computer, /j#<20 letters>): the person makes up a PIN of their own,
   the phone is bound to them (S.device.login) and later opens by that PIN alone, with their name shown.
   3.19: the same files work on the clinic's Wi-Fi without the internet, straight from the computer of the clinic (LOCAL, at
   /s/ of its address; its API is app/phone_lan.py): the app through the internet hands the phone over there by a link
   (#/link/<the device>), on http without the camera scanner, on https (the clinic's certificate) with it; photos of materials.
   3.25: every active employee signs in — by the PIN or by the login and password of the program (#/pw) — with every right
   of their position (S.user.perms); a position the phone has no screens for yet gets «скоро появится» (viewSoon).
   3.27: «Задачи» — tasks set by an employee with the right «Задачи сотрудникам: ставить» (rows of staff_tasks): the bell and
   the first task on the nurse's home (the design «Д»), the tab «Задачи» grouped by the due with a big «Сделано» for everyone
   (also a position with no screens yet: everyone pulls, its own rows only), «Поставить задачу» with the right.
   3.28: the stock manager's home (the design «Д», variant 1 «Плитки и решения»): the shift, the first task, «Ждут вашего
   решения» — the first write-off in full with «Согласовать» / «Отклонить» (only with the right to approve: the position's, or
   the tick «Может утверждать списания» the director sets per employee), six tiles and «Все разделы»; the work screen
   «Заявки медсестёр» — a card per cabinet, «Выдать всё · N позиций», or «Выдать K из N» when the stock is short (when every
   position is there but some not whole: «Выдать, что есть»).
   3.29: «Моя смена» — the card on top of the nurse's home and the screen #/shift (the status with a ticking timer, «Перерыв»,
   the current task, the plan of the shift, «Задачи на смену», the results, the history of the shifts): her own rows of
   shift_days (the plan and the fact the computers work out) and shift_checks (the ticks), «break» / «back» marks.
   3.30: the управляющий's and the director's homes (variant 1 of each: «Плитки и решения», «Сводка и плитки») and «Ждут
   решения» — purchases, write-offs and shortages with their buttons; a purchase or a shortage dearer than the limit the director
   sets is his («Передать директору»); the tiles of the stock's places, cabinets, counts, norms, budget, losses and reports.
   3.31: the doctor's home (variant 1 «Крупные плитки», as the nurse's): his hours of today and the nurse of his cabinet on the
   card «Моя смена», «Заказать материалы» (the frequent ones with «−» / «+» in the row, one «Отправить заявку»), «Мои заявки»,
   «Нормы расхода» without money, «Материалы кабинета», «Испорчено или просрочено»; no prices anywhere. «Что сделать?» after a
   scan for everyone (#/w/<m|e>/<id>): what was found and the actions this person's rights allow, the likeliest one red.
   3.32.2: the phone remembers its person. On one's own phone the session lasts 30 days since the last use (the cloud and the
   computer move it on), so the workplace opens at once; the storage asks the browser to keep it (navigator.storage.persist).
   The personal QR of someone who has a PIN asks only for that PIN (no «придумайте» / «повторите»; «Не помню ПИН — придумать
   новый» is still there); on a phone of theirs already signed in it just opens. The app reads the QR itself («Сканировать
   QR-код»): on an iPhone the app on the home screen keeps its data apart from Safari, where the camera opens a link.
   3.33: «Инструменты» (rows of equipment with section «instrument» / «set», how many and where from instrument_moves) and «Как
   обрабатывать» — the videos and instructions of a card are rows of «Что сделать?» (variant «Б»: «Смотреть видео» red for an
   instrument; «Сломан или затупился», «Отправить на стерилизацию», «Не хватает инструмента»); the player #/media/<e|m>/<doc>
   by a fresh signed address (on the Wi-Fi from the computer, outside from the cloud of the stock); on the Wi-Fi a clip filmed
   by the phone or a PDF goes into the card (the computer makes the clip small). */
const API = window.DD_API;
const BASE = window.DD_BASE || "/", LOCAL = !!window.DD_LOCAL, CLOUD_APP = window.DD_CLOUD_APP || (LOCAL ? "https://dental-desk-stock.vercel.app" : location.origin);
// the camera is given only to a secure page: on http of the clinic's Wi-Fi there is no live scanner
const CAM = !!(window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
const MAIN = "Основной склад", SOON = 30, DAY = 864e5;
const $ = (s, el = document) => el.querySelector(s), $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const app = $("#app");
const LS = {
  get: (k) => { try { return JSON.parse(localStorage.getItem("dd." + k)); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem("dd." + k, JSON.stringify(v)); } catch { /* private mode */ } },
  del: (k) => { try { localStorage.removeItem("dd." + k); } catch { /* private mode */ } },
};
const S = { device: LS.get("device"), session: LS.get("session"), user: LS.get("user"), clinic: LS.get("clinic") || "",
  staff: LS.get("staff") || [], since: LS.get("since") || 0, last: LS.get("last") || 0, rows: new Map(), queue: [],
  syncing: false, stopCam: null, code: "", form: null, photos: [], pair: null };
let D = {};

/* ------------------------------------------------------------------------------------------------ small helpers */
const ICON = {
  back: '<path d="M15 5l-7 7 7 7"/>', home: '<path d="M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6h-6v6H5a1 1 0 0 1-1-1z"/>',
  box: '<path d="M4 8l8-4 8 4v8l-8 4-8-4z"/><path d="M4 8l8 4 8-4M12 12v8"/>',
  scan: '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3M7 12h10"/>',
  tool: '<path d="M14.5 6.5a4 4 0 0 0-5.3 5L4 16.7 7.3 20l5.2-5.2a4 4 0 0 0 5-5.3l-2.5 2.5-2.6-.6-.6-2.6z"/>',
  me: '<circle cx="12" cy="8" r="4"/><path d="M4 20c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
  cam: '<path d="M4 8h3.5l1.8-2.5h5.4L16.5 8H20v11H4z"/><circle cx="12" cy="13" r="3.6"/>',
  pic: '<rect x="4" y="5" width="16" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="M20 16l-5-5-8 8"/>',
  // 3.26: the nurse's home and «Записать расход»
  chevr: '<path d="M9.5 6l6 6-6 6"/>', check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>', plus: '<path d="M12 5v14M5 12h14"/>', minus: '<path d="M5 12h14"/>',
  cart: '<path d="M3 4h2.2l2.2 10.3a1 1 0 0 0 1 .7h8.4a1 1 0 0 0 1-.7L20 7.5H6"/><circle cx="9.5" cy="19.3" r="1.3"/><circle cx="16.5" cy="19.3" r="1.3"/>',
  truck: '<path d="M3 6.5h11v10H3zM14 10h3.8l3.2 3.3v3.2h-7"/><circle cx="7" cy="17.5" r="1.8"/><circle cx="17.5" cy="17.5" r="1.8"/>',
  drop: '<path d="M12 3.5s6 6.3 6 10.6a6 6 0 0 1-12 0C6 9.8 12 3.5 12 3.5z"/><path d="M9.5 14.5a2.6 2.6 0 0 0 2.5 2.4"/>',
  broken: '<path d="M4 8l8-4 8 4v8l-8 4-8-4z"/><path d="M12 4l-1.5 4 3 2.5-2 3.5"/>', undo: '<path d="M4 5v5h5"/><path d="M4.6 10A8 8 0 1 1 6 16.5"/>',
  phone: '<rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M10.5 18.5h3"/><path d="M9.5 9.5l2 2 3.5-4"/>',
  // 3.27: «Задачи»
  bell: '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.6 1.8H4.4z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
  tasks: '<path d="M4 6.5l1.7 1.7L9 5M4 12.5l1.7 1.7L9 11M4 18.5l1.7 1.7L9 17M12.5 7h7.5M12.5 13h7.5M12.5 19h7.5"/>',
  // 3.28: the stock manager
  x: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>', info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8v.01"/>',
  alert: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17v.01"/>',
  grid: '<rect x="4" y="4" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.6"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.6"/>',
  hour: '<path d="M7 4h10M7 20h10"/><path d="M8 4v2.6a4 4 0 0 0 1.5 3.1L12 12l2.5-2.3A4 4 0 0 0 16 6.6V4M8 20v-2.6a4 4 0 0 1 1.5-3.1L12 12l2.5 2.3a4 4 0 0 1 1.5 3.1V20"/>',
  inbox: '<path d="M4 13.5l2.2-7.3a1 1 0 0 1 1-.7h9.6a1 1 0 0 1 1 .7l2.2 7.3V18a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z"/><path d="M4 13.5h4.5l1 2h5l1-2H20"/>',
  down: '<path d="M12 4v10M8 10l4 4 4-4"/><path d="M4 15v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
  up: '<path d="M12 14V4M8 8l4-4 4 4"/><path d="M4 15v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
  low: '<rect x="3" y="7.5" width="16" height="9" rx="2"/><path d="M21.5 10.5v3M6.5 10.5v3"/>',
  door: '<path d="M6 20V5a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v15M4 20h16"/><path d="M14.5 12.5v.01"/>',
  clip: '<rect x="5.5" y="5" width="13" height="16" rx="2"/><path d="M9 5V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v1M9 13l2 2 4-4"/>',
  swap: '<path d="M4 8h13l-3.5-3.5M20 16H7l3.5 3.5"/>',
  // 3.29: «Моя смена»
  coffee: '<path d="M5 9.5h11v4.5a5 5 0 0 1-5 5h-1a5 5 0 0 1-5-5z"/><path d="M16 10.5h1.3a2.6 2.6 0 0 1 0 5.2H16M8.5 3.5v2.5M12 3.5v2.5"/>',
  stop: '<circle cx="12" cy="12" r="8.5"/><rect x="9.3" y="9.3" width="5.4" height="5.4" rx="1"/>',
  play: '<circle cx="12" cy="12" r="8.5"/><path d="M10.3 8.8l4.8 3.2-4.8 3.2z"/>',
  cal: '<rect x="4" y="5.5" width="16" height="14.5" rx="2.5"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4"/>',
  target: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4"/>',
  chart: '<path d="M6 19v-6M12 19V6M18 19v-9"/>',
  hist: '<path d="M4 5v5h5"/><path d="M4.6 10A8 8 0 1 1 6 16.5"/><path d="M12 8v4.5l3 1.8"/>',
  user: '<circle cx="12" cy="8.5" r="3.8"/><path d="M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5"/>',
  // 3.30: the управляющий's and the director's tiles
  store: '<path d="M3 9.5L12 4l9 5.5V20H3z"/><path d="M7 20v-7h10v7M7 16.5h10"/>',
  gauge: '<path d="M4.5 17a8 8 0 1 1 15 0"/><path d="M12 13l3.5-4"/><circle cx="12" cy="13" r="1.3"/>',
  pen: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
  rub: '<path d="M8.5 20V4.5h5a4 4 0 0 1 0 8H6.5M6.5 16h8"/>',
  wallet: '<path d="M4 7.5a2 2 0 0 1 2-2h11v2"/><rect x="4" y="7.5" width="16" height="12" rx="2"/><path d="M16 13.5h.01"/>',
  docu: '<circle cx="10" cy="8" r="3.5"/><path d="M4 20a6 6 0 0 1 12 0M18.5 8v6M15.5 11h6"/>', minusc: '<circle cx="12" cy="12" r="8.5"/><path d="M8 12h8"/>',
  tooth: '<path d="M7.5 4C5.5 4 4 5.6 4 8c0 3 1.4 4.4 2 7l1 4.5c.2.8 1.3.8 1.6 0L10 15c.3-.9 1.2-1.4 2-1.4s1.7.5 2 1.4l1.4 4.5c.3.8 1.4.8 1.6 0l1-4.5c.6-2.6 2-4 2-7 0-2.4-1.5-4-3.5-4-1.8 0-2.7 1-4.5 1S9.3 4 7.5 4z"/>',
  fwd: '<path d="M13 5l7 7-7 7M20 12H4"/>', send: '<path d="M20.5 3.5L10.2 13.8"/><path d="M20.5 3.5l-6.6 17-3.7-7.7-7.7-3.7z"/>', clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  // 3.33: «Инструменты» and the videos of the cards
  vid: '<path d="M7.5 5.2v13.6L18.5 12z"/>', doc: '<path d="M6.5 3.5h7l4 4v13h-11z"/><path d="M13.5 3.5v4h4M9 12.5h6M9 16h6"/>',
  film: '<rect x="3.5" y="6" width="12.5" height="12" rx="2.5"/><path d="M16 10.5l4.5-2.5v8L16 13.5"/>',
  steam: '<path d="M7 20h10M8 16h8l1-6H7z"/><path d="M10 7c0-1.5 1-2 1-3.5M14 7c0-1.5 1-2 1-3.5"/>', out: '<path d="M5 19L19 5M8 5h11v11"/>',
  wifi: '<path d="M2.5 9a14 14 0 0 1 19 0M5.5 12.5a9.5 9.5 0 0 1 13 0M8.6 16a5 5 0 0 1 6.8 0M12 19.2v.01"/>',
  cloud: '<path d="M7 18.5a4.5 4.5 0 0 1-.6-9 6 6 0 0 1 11.4 1.6 3.8 3.8 0 0 1-.3 7.4z"/>',
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',  // 3.34 «Обучение»
  book: '<path d="M4 5.5c2.8-1 5.6-.8 8 1 2.4-1.8 5.2-2 8-1V19c-2.8-1-5.6-.8-8 1-2.4-1.8-5.2-2-8-1z"/><path d="M12 6.5V20"/>',
  cc: '<rect x="3.5" y="5.5" width="17" height="13" rx="2.5"/><path d="M10.5 10.3a2.2 2.2 0 1 0 0 3.4M16.5 10.3a2.2 2.2 0 1 0 0 3.4"/>',
};
const ico = (n) => `<svg class="ico" viewBox="0 0 24 24">${ICON[n]}</svg>`;
const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };
const fmtDate = (s) => (s && /^\d{4}-\d\d-\d\d/.test(s) ? `${s.slice(8, 10)}.${s.slice(5, 7)}.${s.slice(0, 4)}` : s || "");
const days = (s) => Math.round((Date.parse(s) - Date.parse(today())) / DAY);
const q3 = (x) => Math.round((Number(x) || 0) * 1000) / 1000;
const qty = (x, unit) => `${q3(x).toLocaleString("ru-RU", { maximumFractionDigits: 3 })}${unit ? " " + esc(unit) : ""}`;
const money = (x) => `${(Math.round((Number(x) || 0) * 100) / 100).toLocaleString("ru-RU", { maximumFractionDigits: 2 })} ₽`;
const plural = (n, a, b, c) => { const m = Math.abs(n) % 100, k = m % 10; return m > 10 && m < 20 ? c : k === 1 ? a : k > 1 && k < 5 ? b : c; };
// crypto.randomUUID is only on a secure page; getRandomValues is everywhere (the http page of the clinic's Wi-Fi too)
const opId = () => (crypto.randomUUID ? crypto.randomUUID()
  : Date.now().toString(36) + [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join(""))
  .replace(/[^A-Za-z0-9]/g, "").slice(0, 40);
const can = (k) => !!(S.user && S.user.can && S.user.can[k]);
// 3.25: the phone has something for this position (today: the stock or the equipment); everyone else gets «скоро появится»
const desk = () => can("stock") || can("equipment");

function toast(msg, bad) {
  $$(".toast").forEach((t) => t.remove());
  const t = document.createElement("div");
  t.className = "toast" + (bad ? " bad" : "");
  t.textContent = msg;
  document.body.append(t);
  setTimeout(() => t.remove(), bad ? 5200 : 3200);
}

/* ------------------------------------------------------------------------------------------------ IndexedDB */
let dbp;
function idb() {
  return dbp ||= new Promise((ok, no) => {
    const r = indexedDB.open("dd-stock", 2);
    r.onupgradeneeded = () => {
      const db = r.result, have = (n) => db.objectStoreNames.contains(n);
      if (!have("rows")) db.createObjectStore("rows", { keyPath: "id" });
      if (!have("queue")) db.createObjectStore("queue", { keyPath: "op" });
      if (!have("photos")) db.createObjectStore("photos", { keyPath: "op" });  // 3.16: previews of the photos sent from here
    };
    r.onsuccess = () => ok(r.result);
    r.onerror = () => no(r.error);
  });
}
async function tx(store, fn) {
  const db = await idb();
  return new Promise((ok, no) => {
    const t = db.transaction(store, "readwrite"), st = t.objectStore(store), out = fn(st);
    t.oncomplete = () => ok(out && out.result);
    t.onerror = () => no(t.error);
  });
}
const idbAll = (s) => tx(s, (st) => st.getAll());
const idbPut = (s, items) => tx(s, (st) => items.forEach((x) => st.put(x)));
const idbDel = (s, keys) => tx(s, (st) => keys.forEach((k) => st.delete(k)));
const idbClear = (s) => tx(s, (st) => st.clear());

/* ------------------------------------------------------------------------------------------------ the cloud */
async function call(path, body, auth) {
  const h = { "Content-Type": "application/json" };
  if (auth === "device") h["X-DD-Device"] = (S.device || {}).token || "";
  if (auth === "session") h["X-DD-Session"] = S.session || "";
  let r;
  try { r = await fetch(API + path, { method: "POST", headers: h, body: JSON.stringify(body || {}) }); }
  catch {
    if (!S.down) { S.down = true; badge(); }  // 3.19: the banner to the other way (Wi-Fi of the clinic ↔ the internet)
    throw Object.assign(new Error(LOCAL ? "Нет связи с компьютером клиники" : "Нет связи с облаком склада"), { net: true });
  }
  if (S.down) { S.down = false; badge(); }
  let j = {};
  try { j = await r.json(); } catch { /* not JSON */ }
  if (!r.ok) throw Object.assign(new Error(j.error || `Ошибка ${r.status}`), { status: r.status, auth });
  return j;
}

function signedOut(e) {  // 401: the session is over → the PIN; the phone was disconnected → the clinic code
  if (e.status !== 401) return false;
  if (e.auth === "device" || /Телефон отключён|не подключён/.test(e.message)) { forget(); route(); }
  else { S.session = null; LS.del("session"); go("#/pin"); }
  toast(e.message, true);
  return true;
}

async function forget() {
  for (const k of ["device", "session", "user", "clinic", "staff", "since", "last", "owner", "pcode", "scope"]) LS.del(k);
  Object.assign(S, { device: null, session: null, user: null, clinic: "", staff: [], since: 0, last: 0, rows: new Map(), queue: [], photos: [] });
  await idbClear("rows").catch(() => {}); await idbClear("queue").catch(() => {}); await idbClear("photos").catch(() => {});
  index();
}

async function sync(loud) {
  if (S.syncing || !S.session) return;
  S.syncing = true; badge();
  try {
    await flush();
    // 3.27: everyone pulls — a position without the stock gets only its own rows (the marks, the tasks)
    for (let more = true, n = 0; more && n < 60; n++) {
      const r = await call("/p/pull", { since: S.since }, "session");
      if (r.rows.length) {
        const put = [], del = [];
        for (const x of r.rows) {
          const id = x.t + "|" + x.k;
          if (x.row) { S.rows.set(id, { id, t: x.t, k: x.k, row: x.row }); put.push(S.rows.get(id)); }
          else { S.rows.delete(id); del.push(id); }
        }
        await idbPut("rows", put); if (del.length) await idbDel("rows", del);
      }
      S.since = r.next; S.user = r.user; more = r.more;
      LS.set("since", S.since); LS.set("user", S.user);
      if (await scopeTo(S.user)) more = true;  // the rights changed meanwhile: the rows of the new scope, from the start
    }
    S.last = Date.now(); LS.set("last", S.last);
    index(); render();
    if (loud) toast("Данные обновлены");
  } catch (e) {
    // 3.25: the rights of the stock were taken away at the computer — the person stays signed in, the screen follows the rights
    if (e.status === 403 && await whoAmI().then(() => true, () => false)) { index(); render(); return; }
    if (!signedOut(e) && loud) toast(e.message, true);
  } finally { S.syncing = false; badge(); }
}
async function whoAmI() {
  const r = await call("/p/me", {}, "session");
  S.user = r.user; LS.set("user", S.user);
  if (await scopeTo(S.user)) index();
}
/* 3.27: what a phone pulls follows the rights — the stock and the person's own rows («desk»), or only the own ones («own»: the
   marks and the tasks). A change pulls again from the start; what the stock gave before the rights were taken away does not stay. */
const PERSONAL = new Set(["shift_marks", "staff_tasks", "shift_days", "shift_checks"]);  // 3.29: «Моя смена»
async function scopeTo(user) {
  const sc = user && user.can && (user.can.stock || user.can.equipment) ? "desk" : "own";
  const was = LS.get("scope") ?? ([...S.rows.values()].some((x) => !PERSONAL.has(x.t)) ? "desk" : "own");  // (a phone from before 3.27)
  LS.set("scope", sc);
  if (was === sc) return false;
  S.since = 0; LS.set("since", 0);
  if (sc === "own") {
    const gone = [...S.rows.values()].filter((x) => !PERSONAL.has(x.t)).map((x) => x.id);
    gone.forEach((id) => S.rows.delete(id));
    if (gone.length) await idbDel("rows", gone).catch(() => {});
  }
  return true;
}

const busy = new Set();  // ops on their way right now: a sync started meanwhile must not send them a second time
async function flush() {
  for (const q of [...S.queue].sort((a, b) => a.at - b.at)) {
    if (q.error || busy.has(q.op)) continue;
    busy.add(q.op);
    try { await call("/p/op", q.body, "session"); await dropQ(q.op); }
    catch (e) {
      if (e.net || e.status === 401 || e.status >= 500) throw e;
      q.error = e.message; await idbPut("queue", [q]);
      toast(`«${q.title}» не прошло: ${e.message}`, true);
    } finally { busy.delete(q.op); }
  }
}
async function dropQ(op) { S.queue = S.queue.filter((q) => q.op !== op); await idbDel("queue", [op]); badge(); }

/* an operation: into the queue first, then to the cloud; without the network it waits there.
   quiet: no «Готово»; 2 — not a word at all and no exchange after it (3.34: where one stopped in a lesson) */
async function doOp(body, title, quiet) {
  const mute = quiet === 2;
  body.op = body.op || opId();
  const q = { op: body.op, body, title, at: Date.now() };
  S.queue.push(q); busy.add(q.op); await idbPut("queue", [q]); badge();
  try {
    const r = await call("/p/op", body, "session");
    await dropQ(q.op);
    if (!quiet) toast(r.message || "Готово");
    if (!mute) sync();
    return r;
  } catch (e) {
    // no answer: it stays in the queue with the same id, so a repeat is done once even if the cloud already did it
    if (e.net) { if (!mute) toast(LOCAL ? "Нет связи с компьютером клиники — операция сохранена и уйдёт сама, когда он ответит" : "Нет связи — операция сохранена и уйдёт сама, когда появится сеть"); return { queued: true }; }
    if (e.status >= 500) { if (!mute) toast(e.status === 507 ? e.message : LOCAL ? "Компьютер клиники не ответил — операция в очереди и повторится сама" : "Облако склада не ответило — операция в очереди и повторится сама"); return { queued: true }; }
    await dropQ(q.op);
    if (!signedOut(e)) throw e;
    return null;
  } finally { busy.delete(q.op); }
}

/* ------------------------------------------------------------------------------------------------ the data */
const idOf = (k) => { try { return JSON.parse(k)[0]; } catch { return k; } };
/* 3.33: a video («video», MP4 made small by the computer) or an instruction («manual», PDF) of a card → D.media «e:<id>» / «m:<id>» */
function addMedia(t, oid, id, row) {
  if (!oid || !["video", "manual"].includes(row.kind) || Number(row.archived || 0)) return;
  if (row.kind === "video" && kbOn()) return;  // 3.34: a card's video is a lesson now («Смотреть обучение»)
  let m = {};
  try { m = JSON.parse(row.media || "{}") || {}; } catch { /* an older row: no length, no pages */ }
  const k = t + ":" + oid;
  if (!D.media.has(k)) D.media.set(k, []);
  D.media.get(k).push({ id: row.id || id, t, oid, video: row.kind === "video", title: row.title || "", dur: Number(m.dur) || 0,
    pages: Number(m.pages) || 0, size: Number(m.size) || 0, at: row.created_at || "" });
}
function index() {
  D = { mats: new Map(), bar: new Map(), num: new Map(), eq: new Map(), inv: new Map(), locs: new Map(), sups: new Map(), docs: new Map(),
    moves: [], mv: new Map(), lots: [], reqs: [], aps: [], ev: new Map(), set: new Map(), bal: new Map(), edocs: new Set(), mdocs: new Set(), marks: [],
    tasks: [], days: new Map(), checks: [], media: new Map(), ins: new Map(), kbL: new Map(), kbV: new Map(), kbLinks: [], kbP: new Map() };
  const imv = [];
  const me = String((S.user || {}).login || "").toLowerCase();
  for (const { t, k, row } of S.rows.values()) {
    const id = idOf(k);
    if (t === "materials") {
      D.mats.set(id, row);
      if (row.barcode && Number(row.active ?? 1)) D.bar.set(String(row.barcode), id);
      if (row.number) D.num.set(String(row.number).toUpperCase(), id);  // 3.14: the label's number «МТ-0147»
    }
    else if (t === "equipment") { D.eq.set(id, row); if (row.inv_number) D.inv.set(String(row.inv_number), id); }
    else if (t === "stock_locations") D.locs.set(id, row);
    else if (t === "suppliers") D.sups.set(id, row);
    else if (t === "stock_docs") D.docs.set(id, row);
    else if (t === "stock_moves") { D.moves.push(row); D.mv.set(id, row); }
    else if (t === "stock_lots") D.lots.push(row);
    else if (t === "stock_requests") D.reqs.push(row);
    else if (t === "stock_approvals") D.aps.push(row);
    else if (t === "equipment_events") { if (!D.ev.has(row.equipment_id)) D.ev.set(row.equipment_id, []); D.ev.get(row.equipment_id).push(row); }
    else if (t === "stock_settings") D.set.set(id, row.v);
    else if (t === "shift_marks") D.marks.push(row);  // 3.26: «Я на месте» / «Ухожу» — only one's own come here
    else if (t === "staff_tasks") D.tasks.push(row);  // 3.27: «Задачи» — given to this person or set by them
    else if (t === "shift_days") { if (String(row.login || "").toLowerCase() === me) D.days.set(row.date, row); }  // 3.29: «Моя смена»
    else if (t === "shift_checks") { if (String(row.login || "").toLowerCase() === me) D.checks.push(row); }
    else if (t === "equipment_docs" && !Number(row.deleted || 0)) { D.edocs.add(id); addMedia("e", row.equipment_id, id, row); }  // 3.16: «EDP-<op>» — a photo of this phone is in the card
    else if (t === "material_docs" && !Number(row.deleted || 0)) { D.mdocs.add(id); addMedia("m", row.material_id, id, row); }   // 3.19: «MDP-<op>» — the same for a material
    else if (t === "instrument_moves" && !Number(row.deleted || 0)) imv.push(row);  // 3.33: how many instruments and where
    else if (t === "kb_lessons") { if (!Number(row.deleted || 0)) D.kbL.set(id, row); }  // 3.34 «База знаний»: the lessons,
    else if (t === "kb_versions") { if (!Number(row.deleted || 0)) D.kbV.set(id, row); }  // their versions,
    else if (t === "kb_links") { if (!Number(row.deleted || 0)) D.kbLinks.push(row); }    // the cards they are shown in
    else if (t === "kb_progress") D.kbP.set(row.version_id, row);                          // and where one stopped
  }
  // 3.33 «Как обрабатывать»: the videos of a card newest first, then its instructions (the order of the computer's card)
  const newest = (a, b) => String(b.at || "").localeCompare(String(a.at || ""));
  for (const l of D.media.values()) l.sort((a, b) => (a.video === b.video ? newest(a, b) : a.video ? -1 : 1));
  for (const m of imv) {  // the balance of a place: what came in minus what went out (app/instruments.py balances)
    if (!D.ins.has(m.equipment_id)) D.ins.set(m.equipment_id, new Map());
    const b = D.ins.get(m.equipment_id), q = Number(m.qty) || 0;
    if (["init", "receipt", "move"].includes(m.kind)) b.set(m.to_loc || "", (b.get(m.to_loc || "") || 0) + q);
    if (["move", "writeoff"].includes(m.kind)) b.set(m.from_loc || "", (b.get(m.from_loc || "") || 0) - q);
  }
  for (const m of D.moves) {
    if (!D.bal.has(m.material_id)) D.bal.set(m.material_id, new Map());
    const b = D.bal.get(m.material_id), l = m.location_id || "";
    b.set(l, q3((b.get(l) || 0) + Number(m.qty || 0)));
  }
  const by = (a, b) => String(b.created_at || "").localeCompare(String(a.created_at || ""));
  D.reqs.sort(by); D.aps.sort(by); D.moves.sort((a, b) => String(b.at || "").localeCompare(String(a.at || "")));
  for (const l of D.ev.values()) l.sort((a, b) => (b.date || "").localeCompare(a.date || "") || (b.created_at || "").localeCompare(a.created_at || ""));
}
const total = (mid) => q3([...(D.bal.get(mid) || new Map()).values()].reduce((s, x) => s + x, 0));
const at = (mid, loc) => q3((D.bal.get(mid) || new Map()).get(loc || "") || 0);
const places = () => [{ id: "", name: MAIN }, ...[...D.locs.values()].filter((p) => Number(p.active ?? 1)).sort((a, b) => String(a.name).localeCompare(b.name, "ru"))];
const placeName = (id) => (id ? (D.locs.get(id) || {}).name || "—" : MAIN);
const activeMats = () => [...D.mats.values()].filter((m) => Number(m.active ?? 1)).sort((a, b) => String(a.name).localeCompare(b.name, "ru"));

/* lots on hand worked out from the ledger (FEFO), as app/stock.py `_lots_by_material` does */
function lotsOf(mid) {
  const groups = new Map();
  for (const l of D.lots.filter((x) => x.material_id === mid).sort((a, b) => String(a.created_at).localeCompare(b.created_at))) {
    const key = (l.lot || "") + "|" + (l.expires || "");
    let g = groups.get(key);
    if (!g) {
      if (Number(l.qty) <= 0) continue;
      const mv = D.mv.get(l.move_id && l.move_id.$ref ? l.move_id.$ref[0] : "") || {}, doc = D.docs.get(mv.doc_id) || {};
      g = { lot: l.lot || "", expires: l.expires || "", qty: 0, created: l.created_at || "", received: (mv.at || "").slice(0, 10),
        doc: doc.number || "", supplier: (D.sups.get(doc.supplier_id) || {}).name || "" };
      groups.set(key, g);
    }
    g.qty += Number(l.qty || 0);
  }
  let left = Math.max(0, total(mid));
  const list = [...groups.values()].sort((a, b) => (b.expires || "9999-12-31").localeCompare(a.expires || "9999-12-31") || b.created.localeCompare(a.created));
  for (const g of list) {
    g.qty = q3(Math.max(0, g.qty)); g.left = q3(Math.min(g.qty, left)); left = q3(left - g.left);
    g.days = g.expires ? days(g.expires) : null;
    g.state = !g.expires ? "ok" : g.days < 0 ? "expired" : g.days <= SOON ? "soon" : "ok";
  }
  return { lots: list.reverse(), noLot: q3(left) };
}

const low = () => activeMats().filter((m) => Number(m.min_qty) > 0 && total(m.id) < Number(m.min_qty));
const expiring = () => activeMats().flatMap((m) => lotsOf(m.id).lots.filter((g) => g.left > 0 && g.state !== "ok").map((g) => ({ ...g, m })))
  .sort((a, b) => a.days - b.days);
const serviceDue = () => [...D.eq.values()].filter((e) => e.status !== "written_off" && e.next_service && days(e.next_service) <= SOON)
  .sort((a, b) => a.next_service.localeCompare(b.next_service));
const mine = (r) => S.user && r.created_by === S.user.login;
const pendingAps = () => D.aps.filter((a) => a.status === "pending" && !["purchase", "shortage"].includes(a.kind) && (can("approve") || mine(a)));
const openReqs = () => D.reqs.filter((r) => ["new", "accepted", "partial"].includes(r.status) && (can("handle_requests") || mine(r)));

/* ------------------------------------------------------------------------------------------------ layout */
function badge() {
  const b = $("#net");
  if (!b) return downBanner();  // the sign-in screens have no badge, only the banner
  const n = S.queue.length, off = !navigator.onLine;
  b.className = "net" + (off ? " off" : n ? " q" : "");
  b.textContent = S.syncing ? "обновляю…" : off ? (n ? `офлайн · ${n} в очереди` : "офлайн") : n ? `${n} в очереди` : "";
  b.hidden = !b.textContent;
  downBanner();
}
/* 3.19: the cloud does not answer → the stock through the clinic's Wi-Fi; the computer of the clinic does not → through the internet */
function downHtml() {
  if (!S.down || !S.device) return "";
  const n = S.queue.length, q = n ? `<small>${n} ${plural(n, "операция", "операции", "операций")} в очереди уйдут сами, когда ${LOCAL ? "компьютер клиники снова ответит" : "появится интернет"} — не повторяйте их.</small>` : "";
  if (LOCAL) return `<a class="banner" href="${esc(CLOUD_APP)}/">Компьютер клиники не отвечает — склад через интернет →${q}</a>`;
  return lanTargets().length ? `<a class="banner" href="#" data-lan>Нет интернета. В клинике? Откройте склад через Wi-Fi клиники →${q}</a>` : "";
}
function downBanner() {
  const d = $("#down");
  if (!d) return;
  const h = downHtml();
  if (d.dataset.h === h) return;
  d.dataset.h = h; d.innerHTML = h;
  const a = $("[data-lan]", d);
  if (a) a.onclick = (e) => { e.preventDefault(); lanSheet(); };
}

function page(title, body, opt = {}) {
  stopCam();
  clearInterval(S.tick); S.tick = null;  // 3.29: the timer of «Моя смена» ticks only on its own screen
  const tab = opt.tab;
  const t = (h, n, label, cls = "", x = "") => `<a href="${h}" class="${cls}${tab === h ? " on" : ""}"><span>${ico(n)}</span>${label}${x}</a>`;
  const nt = myTasks().length, tk = t("#/tasks", "tasks", "Задачи", "", nt ? `<span class="badge">${nt}</span>` : "");  // 3.27
  // 3.26: the nurse — bigger type and buttons, three tabs; a step of a flow has its own button at the bottom. 3.28: the manager too
  const nu = nurse() || manager() || chief() || director() || doctor();  // 3.30: the управляющий and the director; 3.31 the doctor
  app.className = [nu ? "nurse" : "", opt.flow ? "flow" : ""].filter(Boolean).join(" ");
  document.body.classList.toggle("nu", nu);  // the sheets (outside #app) get the nurse's big buttons too
  // 3.27: «Задачи» in place of «Профиль» (the profile is on the avatar); a position with no screens yet has no tab bar
  const nav = opt.flow || opt.notabs || !desk() ? "" : nu ? `<nav class="tabs n3">${t("#/", "home", "Главная")}${t("#/scan", "scan", "Сканер", "scan")}${tk}</nav>`
    : `<nav class="tabs">${t("#/", "home", "Главная")}${can("stock") ? t("#/stock", "box", "Склад") : "<span></span>"}
      ${t("#/scan", "scan", "Скан", "scan")}${can("equipment") ? t("#/eq", "tool", "Оборудование") : "<span></span>"}${tk}</nav>`;
  app.innerHTML = (opt.bare ? "" : `<header class="top">${opt.back ? `<button class="back" data-back aria-label="Назад">${ico("back")}</button>` : ""}
      <h1>${esc(title)}</h1><span id="net" class="net" hidden></span>${opt.av ? `<a class="av" href="#/me" aria-label="Профиль">${esc(initials((S.user || {}).name || (S.user || {}).login))}</a>` : ""}</header><div id="down"></div>`) + body + nav;
  const b = $("[data-back]");
  if (b) b.onclick = () => (history.length > 1 ? history.back() : go("#/"));
  widths();
  badge();
  window.scrollTo(0, 0);
}
/* the widths of the bars: the page allows no inline styles (CSP style-src 'self'), so they are set here */
function widths(el = document) { $$("[data-pct]", el).forEach((x) => { x.style.width = Math.max(0, Math.min(100, Number(x.dataset.pct) || 0)) + "%"; }); }
function gate(body) { stopCam(); app.className = "bare"; document.body.classList.remove("nu"); app.innerHTML = `<div class="gate"><div id="down"></div>${body}</div>`; downBanner(); }
const brand = (clinic = S.clinic) => `<div class="brand"><i>${ico("scan").replace('class="ico"', 'class="ico c-brand"')}</i>Склад клиники${clinic ? " · " + esc(clinic) : ""}</div>`;
const GLUE_UNIT = /(\d)[ 	]+(?=(?:мл|л|мкг|мг|г|кг|мкм|мм|см|м|шт|ед|уп|карп|Вт|кВт|В|Гц|бар|атм|°C|°С|°|%)(?![а-яёА-ЯЁa-zA-Z]))/g;
const mname = (m) => esc((m && m.name) || "?").replace(GLUE_UNIT, "$1&nbsp;");  // 3.26: «карпула 1,7&nbsp;мл» never «1,7 / мл»
const empty = (b, s = "") => `<div class="list"><div class="empty"><b>${esc(b)}</b>${esc(s)}</div></div>`;
function sheet(html, bind) {
  const s = document.createElement("div");
  s.className = "sheet";
  s.innerHTML = `<div>${html}</div>`;
  s.onclick = (e) => { if (e.target === s || e.target.closest("[data-close]")) close(); };
  const close = () => { stopCam(); s.remove(); };
  document.body.append(s);
  bind && bind(s.firstChild, close);
  return close;
}
const go = (h) => { if (location.hash === h) route(); else location.hash = h; };

/* ------------------------------------------------------------------------------------------------ 3.19: the clinic's Wi-Fi */
// the same words as the program (app/ui/stock-phone.js) and the certificate's page (app/phone_cert_page.py)
const WHY = [
  "Камеру для сканера телефон даёт только защищённой странице — с адресом на https.",
  "Сайтам в интернете такой «паспорт» выдают специальные центры. Компьютеру внутри Wi-Fi клиники его не выдают — поэтому клиника выдаёт его себе сама.",
  "Один раз вы говорите телефону «доверяй клинике» — и склад со сканером открывается по Wi-Fi даже без интернета.",
  "Ключ сертификата хранится только на компьютере клиники, а сам сертификат годится только для адресов внутри сети клиники — не для сайтов в интернете. Ваши сайты, почту и переписку он не открывает.",
  "Android после установки покажет «Сеть может отслеживаться» — это обычное предупреждение для любого своего сертификата. Для установки Android попросит блокировку экрана (ПИН, графический ключ или отпечаток).",
  "Убрать сертификат можно в любой момент в настройках телефона.",
];
const whyHtml = (open) => `<details class="more why"${open ? " open" : ""}><summary>Зачем устанавливать сертификат клиники</summary>
  <ul class="steps">${WHY.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>`;
// only addresses inside a clinic's network: the device's token never goes to a site in the internet
const PRIVATE = /^(10\.|127\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|169\.254\.|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.)[\d.]+$/;
function lanUrl(u) {
  try {
    const p = new URL(String(u || ""));
    return /^https?:$/.test(p.protocol) && p.pathname === "/s/" && (PRIVATE.test(p.hostname) || /^[a-z0-9-]+\.local$/i.test(p.hostname)) ? p.origin + "/s/" : "";
  } catch { return ""; }
}
function lanTargets() {  // the computers of the clinic that answer phones on its Wi-Fi: each puts its address into «lan:<node>»
  const out = [];
  for (const [k, v] of D.set) {
    if (!String(k).startsWith("lan:")) continue;
    let x = v;
    try { if (typeof v === "string") x = JSON.parse(v); } catch { continue; }
    const http = lanUrl(x && x.http), https = lanUrl(x && x.https);
    if (http || https) out.push({ name: String(x.name || "Компьютер клиники"), http, https, at: String(x.at || "") });
  }
  return out.sort((a, b) => b.at.localeCompare(a.at));
}
const b64u = (s) => btoa(String.fromCharCode(...new TextEncoder().encode(s))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const unb64u = (s) => new TextDecoder().decode(Uint8Array.from(atob(String(s).replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0)));
// the stock at another address of this clinic, already as this phone: the device in the link's fragment (never sent to a server)
function handOver(url) {
  const d = S.device || {};
  return url + "#/link/" + b64u(JSON.stringify({ id: d.id, token: d.token, login: d.login || "", name: d.name || "",
    role_title: d.role_title || "", clinic: S.clinic || "" }));
}
function lanSheet() {
  const T = lanTargets(), n = S.queue.length, pref = LS.get("lanmode") || "http";
  sheet(`<h3>Склад через Wi-Fi клиники</h3>
    <p class="small muted">Без интернета склад открывается прямо с компьютера клиники: телефон в Wi-Fi клиники, программа на компьютере открыта. Вход — тем же ПИН-кодом.</p>
    ${n ? `<div class="note warn">${n} ${plural(n, "операция", "операции", "операций")} в очереди уйдут сами, когда появится интернет — не повторяйте их.</div>` : ""}
    ${T.length ? T.map((t) => {
      const one = (mode, label) => `<a class="btn${t.https && t.http && mode !== pref ? " ghost" : ""}" data-mode="${mode}" href="${esc(handOver(t[mode]))}">${label}</a>`;
      return `${T.length > 1 ? `<div class="sec">${esc(t.name)}</div>` : ""}<div class="acts${t.https && t.http ? "" : " one"}">
        ${t.https ? one("https", "Со сканером") : ""}${t.http ? one("http", t.https ? "Без сканера" : "Открыть склад") : ""}</div>`;
    }).join("") : `<div class="note">Компьютер клиники ещё не сообщил свой адрес — он появится, когда программа на компьютере обновит склад.</div>`}
    ${T.some((t) => t.https) ? `<p class="small muted">«Со сканером» — если на телефон установлен сертификат клиники (на компьютере: Склад → Телефон →
      «Без интернета — через Wi-Fi клиники»). «Без сканера» — ничего ставить не нужно: код вводится вручную или по фото.</p>` : ""}
    <button class="btn ghost mt8" data-close>Закрыть</button>`, (el) => $$("[data-mode]", el).forEach((a) => (a.onclick = () => LS.set("lanmode", a.dataset.mode))));
}
// the app on http of the clinic's Wi-Fi: how to get the camera scanner (the certificate of the clinic, then https)
function scannerHelp() {
  if (!LOCAL || window.DD_SECURE) return "";
  const port = Number(window.DD_HTTPS_PORT) || 0;
  return `<div class="sec">Сканер камерой</div>
    <p class="small muted">Сейчас склад открыт по простому адресу — без сканера. Чтобы сканировать камерой, один раз установите на телефон сертификат клиники и откройте склад со сканером.</p>
    ${port ? `<div class="acts"><a class="btn soft" href="${BASE}ca">Установить сертификат</a>${S.device ? `<a class="btn" href="${esc(handOver(`https://${location.hostname}:${port}${BASE}`))}">Открыть со сканером</a>` : ""}</div>`
      : `<div class="note">Режим со сканером на компьютере клиники выключен. Включает его директор: в программе Склад → Телефон → «Со сканером».</div>`}
    ${whyHtml(false)}`;
}
/* the app on the computer of the clinic that has not got this phone yet: the phone is connected through the internet once */
function viewLocalCode() {
  gate(`${brand()}<h1>Склад через Wi-Fi клиники</h1>
    <p>Этот телефон ещё не открывал склад через Wi-Fi клиники.</p>
    <ol class="steps"><li><b>Подключите телефон через интернет</b>, если ещё не подключён: на компьютере клиники войдите в программу под своим именем,
        нажмите <b>«Подключить мой телефон»</b> и наведите камеру на QR-код.</li>
      <li>В приложении склада откройте <b>Профиль → «Склад через Wi-Fi клиники»</b>. Без интернета там же появится плашка.</li>
      <li>Склад откроется здесь — войдите тем же ПИН-кодом. Дальше интернет не нужен.</li></ol>
    <a class="btn" href="${esc(CLOUD_APP)}/#/me">Открыть склад через интернет</a>
    ${scannerHelp()}`);
}
/* #/link/<the device>: the app through the internet handed this phone over to here */
async function takeLink(code) {
  let x = null;
  try { x = JSON.parse(unb64u(code)); } catch { /* a broken link */ }
  history.replaceState(null, "", BASE + "#/");  // the device's token leaves the address bar and the history
  if (!LOCAL || !x || typeof x.token !== "string" || x.token.length < 16 || typeof x.id !== "string" || !x.id) {
    toast("Ссылка не подошла — откройте её ещё раз из приложения склада", true);
    return route();
  }
  const login = String(x.login || "").toLowerCase();
  if (!S.device || S.device.token !== x.token) {
    // another phone's or person's data and queue of this page go: what one queued must not go under another's PIN
    if (S.queue.length || (LS.get("owner") && LS.get("owner") !== login)) {
      S.rows = new Map(); S.since = 0; S.queue = []; S.photos = [];
      await idbClear("rows").catch(() => {}); await idbClear("queue").catch(() => {}); await idbClear("photos").catch(() => {});
      LS.set("since", 0); LS.del("owner"); index();
    }
    S.session = null; S.user = null; S.pick = null; LS.del("session"); LS.del("user");
    S.device = { id: x.id.slice(0, 40), token: x.token.slice(0, 200), login, name: String(x.name || "").slice(0, 80), role_title: String(x.role_title || "").slice(0, 80) };
    LS.set("device", S.device);
  }
  S.clinic = String(x.clinic || S.clinic || "").slice(0, 120); LS.set("clinic", S.clinic);
  route();
}

/* ------------------------------------------------------------------------------------------------ sign-in */
const PIN_WHERE = "в программе на компьютере: «Мой профиль» → «Мой телефон» → «ПИН для общего QR клиники»";
const MY_QR = "на компьютере клиники войдите в программу под своим именем и нажмите «Подключить мой телефон»";
/* 3.32.2: «Сканировать QR-код» — the app reads the personal QR itself: on an iPhone the app on the home screen keeps its own
   data, apart from Safari, where the ordinary camera would open the link (and bind Safari, not this app) */
function joinTop() {  // the variant «А» of 3.32.2: one line, the button, a hint for the home screen
  if (!CAM) return `<ol class="steps"><li><b>На компьютере</b> клиники войдите в программу под своим именем и нажмите <b>«Подключить мой телефон»</b>
        (меню с вашим именем).</li>
      <li>Наведите <b>камеру</b> телефона на QR-код и откройте ссылку.</li>
      <li>Введите <b>свой ПИН</b> — или придумайте его, если ПИН-кода ещё нет. Телефон запомнит, что он ваш.</li></ol>`;
  return `<p>На компьютере клиники войдите в программу под своим именем и нажмите <b>«Подключить мой телефон»</b>. Затем отсканируйте QR-код здесь.</p>
    <button class="btn" id="jscan">${ico("scan")}Сканировать QR-код</button>
    <p class="small muted">Можно и обычной камерой телефона. Но если склад открыт с экрана «Домой», сканируйте этой кнопкой — иначе QR-код откроется в браузере, а не здесь.</p>`;
}
function viewCode(err) {
  gate(`${brand()}<h1>Подключите свой телефон</h1>
    ${joinTop()}
    <details class="more"${err || S.code ? " open" : ""}><summary>Есть код клиники?</summary>
    <label class="fld"><span>Код клиники</span><input id="code" class="inp codein" maxlength="9" autocomplete="off" autocapitalize="characters"
      spellcheck="false" placeholder="XXXX-XXXX" value="${esc(S.code)}"></label>
    ${err ? `<div class="note bad">${esc(err)}</div>` : ""}
    <button class="btn ghost" id="join">Подключить по коду</button>
    <p class="small muted">Код клиники и общий QR — для тех, кто создал ПИН на компьютере.</p></details>`);
  if ($("#jscan")) $("#jscan").onclick = joinScan;
  const inp = $("#code");
  inp.oninput = () => { const v = inp.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8); inp.value = v.length > 4 ? v.slice(0, 4) + "-" + v.slice(4) : v; };
  $("#join").onclick = async () => {
    const b = $("#join"); b.disabled = true; b.textContent = "Подключаю…";
    try {
      const r = await call("/p/hello", { code: inp.value, name: phoneName() });
      S.device = { id: r.device, token: r.token }; S.clinic = r.clinic || ""; S.staff = r.staff || []; S.code = "";
      LS.set("device", S.device); LS.set("clinic", S.clinic); LS.set("staff", S.staff);
      LS.set("pcode", inp.value.toUpperCase().replace(/[^A-Z0-9]/g, ""));  // the QR of the same clinic later just opens it
      go("#/pin");
    } catch (e) { S.code = inp.value; viewCode(e.message); }
  };
  if (S.code && S.code.replace(/-/g, "").length === 8 && !err) $("#join").click();
}
/* the QR of another clinic (say, the demo one first, then the real one): connect to it after a question */
function viewSwitch() {
  const n = S.queue.length;
  gate(`${brand()}<h1>Подключить к другой клинике?</h1>
    <p>Этот QR-код — другой клиники${S.clinic ? `, а телефон сейчас подключён к «${esc(S.clinic)}»` : ""}. Данные склада прежней клиники сотрутся с телефона.</p>
    ${n ? `<div class="note warn">В очереди ${n} ${plural(n, "операция", "операции", "операций")} — они ещё не ушли и пропадут.</div>` : ""}
    <button class="btn" id="yes">Подключить к новой клинике</button><button class="btn ghost mt8" id="no">Остаться</button>`);
  $("#yes").onclick = async () => {
    const code = S.switchTo;
    S.switchTo = null;
    await call("/p/leave", {}, "device").catch(() => {});
    await forget();
    S.code = code; route();
  };
  $("#no").onclick = () => { S.switchTo = null; route(); };
}
function phoneName() {
  const u = navigator.userAgent;
  return /iPhone/.test(u) ? "iPhone" : /Android/.test(u) ? "Android" + ((u.match(/;\s*([^;)]+)\s+Build/) || [])[1] ? " " + u.match(/;\s*([^;)]+)\s+Build/)[1] : "") : "Телефон";
}

/* sign-in on one screen: who you are (the phone remembers the last one; the only one is chosen by itself) and the PIN */
const initials = (n) => String(n || "").trim().split(/\s+/).slice(0, 2).map((w) => w[0] || "").join("").toUpperCase() || "?";
/** 3.24.5: how to greet: a name is kept as «Фамилия Имя Отчество» — «Белова Ирина Андреевна» → «Ирина Андреевна»
 *  (full: true) or «Ирина»; one word stays as it is. */
const greetName = (n, full) => {
  const w = String(n || "").trim().split(/\s+/).filter(Boolean);
  if (w.length < 2) return w[0] || "";
  return full && w.length > 2 ? `${w[1]} ${w[2]}` : w[1];
};
async function freshStaff() {  // → true when the list of who may sign in has changed
  try {
    const r = await call("/p/staff", {}, "device");
    if (JSON.stringify(r.staff || []) === JSON.stringify(S.staff) && (r.clinic || "") === S.clinic) return false;
    S.staff = r.staff || []; S.clinic = r.clinic || ""; LS.set("staff", S.staff); LS.set("clinic", S.clinic);
    return true;
  } catch (e) { signedOut(e); return false; }
}
const bound = () => !!(S.device && S.device.login);
function chosen() {
  if (bound()) return { login: S.device.login, name: S.device.name, role_title: S.device.role_title };
  if (S.pick) return S.pick;
  if (S.user) return S.staff.find((x) => x.login === S.user.login) || (S.staff.length ? null : { login: S.user.login, name: S.user.name, role_title: S.user.role_title });
  return S.staff.length === 1 ? S.staff[0] : null;
}

function viewPin(openList, draft = "") {
  const u = chosen(), n = S.staff.length, own = bound();
  let pin = draft;
  gate(`${brand()}<h1>${own ? `Здравствуйте, ${esc(u.name ? greetName(u.name, true) : u.login)}` : "Вход по ПИН-коду"}</h1>
    <p>${own ? "Введите свой ПИН-код из 6 цифр." : "Выберите себя и введите свой ПИН из 6 цифр."}</p>
    ${own ? `<div class="who own"><span class="av">${esc(initials(u.name || u.login))}</span><span class="t"><b>${esc(u.name || u.login)}</b>
      <small>${esc(u.role_title || "Сотрудник")} · это ваш телефон</small></span></div>`
    : `<button class="who" id="who">${u ? `<span class="av">${esc(initials(u.name || u.login))}</span><span class="t"><b>${esc(u.name || u.login)}</b>
      <small>${esc(u.role_title || "Сотрудник")}</small></span><span class="chg">Сменить</span>`
      : `<span class="av none">?</span><span class="t"><b>Выберите себя</b><small>${n ? `${n} ${plural(n, "сотрудник", "сотрудника", "сотрудников")} с ПИН-кодом` : "Пока ни у кого нет ПИН-кода"}</small></span><span class="chg">›</span>`}</button>`}
    <div class="dots" id="dots">${"<i></i>".repeat(6)}</div><div id="err" class="note bad" hidden></div>
    ${padHtml()}
    <a class="btn ghost pwbtn" href="#/pw">Войти по паролю</a>
    ${own ? `<p class="small muted mt18 center">Забыли ПИН? Войдите по паролю программы или ${MY_QR} ещё раз — и придумайте новый${LOCAL ? " (для этого нужен интернет)" : ""}.</p>
      <p class="small muted center">Не ваш телефон? <a href="#" id="other">${LOCAL ? "Забыть его здесь" : "Отключить его"}</a></p>`
    : `<p class="small muted mt18 center">Нет ПИН-кода? Войдите по паролю программы. Свой ПИН — проще всего: ${MY_QR} — и наведите камеру на свой QR-код.</p>
      <p class="small muted center">Не та клиника? <a href="#" id="other">${LOCAL ? "Забыть телефон здесь" : "Подключить другую"}</a></p>`}`);
  const dots = () => $$("#dots i").forEach((d, i) => d.classList.toggle("on", i < pin.length));
  dots();
  const send = async (who) => {
    try {
      await signedIn(await call("/p/login", { login: who.login, pin }, "device"));
    } catch (e) {
      if (signedOut(e)) return;
      pin = ""; dots(); const d = $("#dots"); d.classList.remove("shake"); void d.offsetWidth; d.classList.add("shake");
      const er = $("#err"); er.hidden = false;
      er.textContent = !e.net ? e.message : LOCAL ? "Нет связи с компьютером клиники. Проверьте, что телефон в Wi-Fi клиники, а программа на компьютере открыта."
        : lanTargets().length ? "Нет связи с облаком склада. В клинике без интернета откройте склад через Wi-Fi клиники — плашка вверху." : "Нет связи. Для входа нужен интернет.";
    }
  };
  if ($("#who")) $("#who").onclick = () => pickWho(pin);
  $$(".pad button").forEach((b) => (b.onclick = () => {
    const k = b.dataset.k;
    if (k === "del") pin = pin.slice(0, -1); else if (pin.length < 6) pin += k;
    dots();
    if (pin.length === 6) { if (u) send(u); else pickWho(pin); }  // the PIN typed first: whose it is, then it goes
  }));
  $("#other").onclick = async (e) => {
    e.preventDefault();
    if (LOCAL && !confirm("Забыть телефон в складе через Wi-Fi? Данные склада здесь сотрутся; в складе через интернет телефон останется подключён.")) return;
    if (!LOCAL && own && !confirm("Отключить этот телефон? Данные склада на нём сотрутся; подключить снова можно своим QR-кодом с компьютера.")) return;
    await call("/p/leave", {}, "device").catch(() => {}); await forget(); route();
  };
  if (draft.length === 6 && u) send(u);
  else if (!own && (openList || (!u && n > 1 && !draft))) pickWho(pin);
  if (!own) freshStaff().then((changed) => {
    if (!changed || S.session || !/^#\/(pin|who)?$/.test(location.hash || "#/")) return;
    if (S.pick && !S.staff.some((x) => x.login === S.pick.login)) S.pick = null;  // a PIN taken away meanwhile
    if (!$(".sheet") && !pin) viewPin();
  });
}

function pickWho(draft) {
  const list = () => S.staff.length ? `<div class="list">${S.staff.map((u, i) => `<button class="row" data-u="${i}">
      <span class="av">${esc(initials(u.name || u.login))}</span><span class="t"><b>${esc(u.name || u.login)}</b><small>${esc(u.role_title || "")}</small></span>›</button>`).join("")}</div>`
    : `<div class="list"><div class="empty"><b>Нет сотрудников с ПИН-кодом</b>Войдите по паролю программы. Или: ${MY_QR} и наведите
       камеру на свой QR-код, или создайте ПИН ${PIN_WHERE} — список обновится сам.</div></div>
       <a class="btn mt16" href="#/pw" data-close>Войти по паролю</a><button class="btn ghost mt8" id="again">Обновить список</button>`;
  sheet(`<h3>Кто вы?</h3>${S.staff.length > 8 ? `<input class="inp" id="q" placeholder="Поиск по имени" autocomplete="off">` : ""}<div id="ppl" class="mt8">${list()}</div>
    <button class="btn ghost mt16" data-close>Закрыть</button>`, (box, close) => {
    const bind = () => {
      $$("[data-u]", box).forEach((b) => (b.onclick = () => { S.pick = S.staff[+b.dataset.u]; close(); viewPin(false, draft || ""); }));
      const a = $("#again", box);
      if (a) a.onclick = async () => { a.disabled = true; await freshStaff(); $("#ppl", box).innerHTML = list(); bind(); };
    };
    bind();
    // 3.18.3: a PIN made at the computer right now comes in a few seconds — the list looks again by itself
    const auto = setInterval(async () => {
      if (!box.isConnected) return clearInterval(auto);
      if (S.staff.length || document.visibilityState !== "visible") return;
      if (await freshStaff() && box.isConnected) { $("#ppl", box).innerHTML = list(); bind(); }
    }, 4000);
    const q = $("#q", box);
    if (q) q.oninput = () => {
      const t = q.value.trim().toLowerCase();
      $$("[data-u]", box).forEach((b) => { const u = S.staff[+b.dataset.u]; b.hidden = !!t && !`${u.name} ${u.role_title}`.toLowerCase().includes(t); });
    };
  });
}

/** A session from /p/login (by the PIN or by the password): another person's data leave the phone, then the home. */
async function signedIn(r) {
  const login = r.user.login;
  if (LS.get("owner") !== login) { S.rows = new Map(); S.since = 0; LS.set("since", 0); await idbClear("rows").catch(() => {}); index(); }
  S.session = r.session; S.user = r.user; S.pick = null;
  LS.set("session", S.session); LS.set("user", S.user); LS.set("owner", login);
  keepStorage();
  go(desk() ? S.after || "#/" : "#/"); S.after = null; sync();
}

/* 3.25: the login and password of the program, as on the computer («Войти по паролю»). A bound phone signs in only as its
   person: their card instead of the login. Wrong passwords count with the wrong PINs (5 — a pause of 15 minutes). */
function viewPassword() {
  const own = bound(), u = chosen();
  gate(`${brand()}<h1>Вход по паролю</h1>
    <p>Логин и пароль — те же, что в программе на компьютере.</p>
    <form id="pwf" novalidate>
    ${own ? `<div class="who own"><span class="av">${esc(initials(u.name || u.login))}</span><span class="t"><b>${esc(u.name || u.login)}</b>
      <small>${esc(u.role_title || "Сотрудник")} · это ваш телефон</small></span></div>`
    : `<label class="fld"><span>Логин</span><input id="lg" class="inp" name="username" autocomplete="username" autocapitalize="none"
      autocorrect="off" spellcheck="false" maxlength="60" value="${esc((u && u.login) || "")}"></label>`}
    <label class="fld"><span>Пароль</span><input id="pw" class="inp" name="password" type="password" autocomplete="current-password" maxlength="256"></label>
    <div id="err" class="note bad" hidden></div>
    <button class="btn mt8" id="go" type="submit">Войти</button></form>
    <a class="btn ghost pwbtn" href="#/pin">Войти по ПИН-коду</a>
    <p class="small muted mt18 center">Забыли пароль? Его меняет директор: в программе «Сотрудники» → сотрудник → «Новый пароль».</p>`);
  const lg = $("#lg"), pw = $("#pw"), err = $("#err"), b = $("#go");
  (own || (lg && lg.value) ? pw : lg).focus();
  $("#pwf").onsubmit = async (ev) => {
    ev.preventDefault();
    const login = own ? S.device.login : lg.value.trim().toLowerCase();
    const fail = (m) => { err.hidden = false; err.textContent = m; };
    if (!login) return fail("Введите логин"), lg.focus();
    if (!pw.value) return fail("Введите пароль"), pw.focus();
    b.disabled = true; b.textContent = "Вхожу…";
    try { await signedIn(await call("/p/login", { login, password: pw.value }, "device")); }
    catch (e) {
      b.disabled = false; b.textContent = "Войти";
      if (signedOut(e)) return;
      pw.value = ""; pw.focus();
      fail(!e.net ? e.message : LOCAL ? "Нет связи с компьютером клиники. Проверьте, что телефон в Wi-Fi клиники, а программа на компьютере открыта."
        : lanTargets().length ? "Нет связи с облаком склада. В клинике без интернета откройте склад через Wi-Fi клиники — плашка вверху." : "Нет связи. Для входа нужен интернет.");
    }
  };
}

const padHtml = () => `<div class="pad">${[1, 2, 3, 4, 5, 6, 7, 8, 9].map((k) => `<button data-k="${k}">${k}</button>`).join("")}
      <span></span><button data-k="0">0</button><button class="fn" data-k="del">Стереть</button></div>`;
/* the same rule as the cloud and app/auth.py: no same digits, no runs, no repeated pairs or triples */
const weakPin = (p) => new Set(p).size <= 2 || "01234567890123".includes(p) || "98765432109876".includes(p) || p.slice(0, 3) === p.slice(3) || p.slice(0, 2).repeat(3) === p;

async function viewPair() {
  const tok = S.pair;
  gate(`${brand("")}<h1>Подключаю телефон…</h1><p class="muted">Проверяю QR-код.</p>`);
  let info;
  try { info = await call("/p/pair_info", { token: tok }, S.device && !LOCAL ? "device" : undefined); }  // 3.32.2: is it theirs already
  catch (e) {
    S.pair = null;
    gate(`${brand()}<h1>QR-код не подошёл</h1><div class="note bad">${esc(e.net ? "Нет связи. Для подключения нужен интернет — попробуйте ещё раз." : e.message)}</div>
      <button class="btn" id="ok">${S.device ? "Вернуться" : "Понятно"}</button>`);
    $("#ok").onclick = () => route();
    return;
  }
  // 3.32.2: this phone is theirs and signed in — the QR just opens the stock, nothing to type
  if (info.mine && S.session && await call("/p/me", {}, "session").then((r) => { S.user = r.user; LS.set("user", S.user); return true; }, () => false)) {
    S.pair = null; toast("Это ваш телефон — вход сохранён"); keepStorage();
    go(S.after || "#/"); S.after = null; sync();
    return;
  }
  const first = greetName(info.name, true);
  let one = "", known = !!info.has_pin;  // known: the person has a PIN — only that one, once
  const draw = (again, err) => {
    let pin = "";
    const n = S.queue.length;
    gate(`${brand(info.clinic)}<h1>Здравствуйте${first ? ", " + esc(first) : ""}!</h1>
      <p>${known ? "Введите свой ПИН-код — тот, которым вы уже входите в склад."
        : again ? "Повторите ПИН-код, чтобы не ошибиться." : "Придумайте ПИН-код из 6 цифр — им вы будете открывать склад на этом телефоне."}</p>
      <div class="who own"><span class="av">${esc(initials(info.name))}</span><span class="t"><b>${esc(info.name || "")}</b>
        <small>${esc(info.role_title || "Сотрудник")}${info.demo ? " · демо-склад" : ""}</small></span></div>
      ${S.device && n && !info.mine ? `<div class="note warn">На телефоне в очереди ${n} ${plural(n, "операция", "операции", "операций")} прежнего входа — если это другой человек или другая клиника, они пропадут.</div>` : ""}
      <div class="dots" id="dots">${"<i></i>".repeat(6)}</div><div id="err" class="note bad"${err ? "" : " hidden"}>${esc(err || "")}</div>
      ${padHtml()}
      <p class="small muted mt18 center">${known ? `<a href="#" id="forgot">Не помню ПИН — придумать новый</a>`
        : again ? `<a href="#" id="back">Начать заново</a>` : "Не берите дату рождения или 123456 — ПИН знаете только вы."}</p>`);
    const dots = () => $$("#dots i").forEach((d, i) => d.classList.toggle("on", i < pin.length));
    const fail = (m) => { pin = ""; dots(); const d = $("#dots"); d.classList.remove("shake"); void d.offsetWidth; d.classList.add("shake"); const er = $("#err"); er.hidden = false; er.textContent = m; };
    const b = $("#back"), fg = $("#forgot");
    if (b) b.onclick = (e) => { e.preventDefault(); one = ""; draw(false); };
    if (fg) fg.onclick = (e) => { e.preventDefault(); known = false; one = ""; draw(false); window.scrollTo(0, 0); };
    $$(".pad button").forEach((x) => (x.onclick = async () => {
      const k = x.dataset.k;
      if (k === "del") pin = pin.slice(0, -1); else if (pin.length < 6) pin += k;
      dots();
      if (pin.length < 6) return;
      if (!known && !again) {
        if (weakPin(pin)) return fail("Слишком простой ПИН-код (одинаковые цифры или подряд) — придумайте другой");
        one = pin; return draw(true);
      }
      if (!known && pin !== one) { one = ""; return draw(false, "ПИН-коды не совпали — придумайте ещё раз"); }
      $$(".pad button").forEach((y) => (y.disabled = true));
      try { await bind(pin, known); }
      catch (e) {
        $$(".pad button").forEach((y) => (y.disabled = false));
        if (known && e.status === 409) { known = false; return draw(false, e.message); }  // no PIN after all: make one up
        if (e.status === 410 || (e.status === 403 && !/Неверный ПИН/.test(e.message))) { S.pair = null; gate(`${brand(info.clinic)}<h1>QR-код не подошёл</h1><div class="note bad">${esc(e.message)}</div><button class="btn" id="ok">Понятно</button>`); $("#ok").onclick = () => route(); return; }
        fail(e.net ? "Нет связи. Для подключения нужен интернет." : e.message);
      }
    }));
  };
  const bind = async (pin, keep) => {
    const r = await call("/p/pair", { token: tok, pin, name: phoneName(), keep }, S.device && !LOCAL ? "device" : undefined);
    const same = LS.get("owner") === r.login && S.clinic === r.clinic;
    if (r.same) {  // 3.32.2: this phone was theirs already — it stays as it is, a new session only
      S.device = { ...S.device, login: r.login, name: r.user.name, role_title: r.user.role_title };
    } else {
      if (S.device) await call("/p/leave", {}, "device").catch(() => {});  // the phone's previous connection ends
      S.device = { id: r.device, token: r.token, login: r.login, name: r.user.name, role_title: r.user.role_title };
    }
    if (!same) {
      S.rows = new Map(); S.since = 0; S.queue = []; S.photos = [];
      await idbClear("rows").catch(() => {}); await idbClear("queue").catch(() => {}); await idbClear("photos").catch(() => {});
      index();
    }
    S.session = r.session; S.user = r.user; S.clinic = r.clinic || ""; S.staff = []; S.pair = null; S.pick = null;
    LS.set("device", S.device); LS.set("session", S.session); LS.set("user", S.user); LS.set("clinic", S.clinic);
    LS.set("owner", r.login); LS.set("since", S.since); LS.del("staff");
    keepStorage();
    toast(r.same ? "Вход сохранён — это ваш телефон" : "Телефон подключён — теперь он ваш");
    go(S.after || "#/"); S.after = null; sync();
  };
  draw(false);
}

/* 3.32.2: the browser keeps this site's data (the phone's binding, the rows, the queue) even when space runs short; an app on
   the home screen or a site used often gets it without a question */
function keepStorage() {
  try {
    const st = navigator.storage;
    if (st && st.persist && st.persisted) st.persisted().then((on) => on || st.persist()).catch(() => {});
  } catch { /* an old browser */ }
}

/* 3.32.2: a code read by the app's own scanner before the phone is connected (or for another person / a new PIN): the personal
   QR (…/j#<20 letters>) or the clinic's QR (…/j#<8>). Its address may be either of the app's addresses: the token is the cloud's. */
function joinCode(text) {
  const s = String(text || "").trim(), m = s.match(/\/j\/?#([A-Za-z0-9-]+)/);
  const code = (m ? m[1] : "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  if (code.length === 20) { S.pair = code; route(); return true; }
  if (code.length === 8 && !S.device) { S.code = code.slice(0, 4) + "-" + code.slice(4); route(); return true; }
  return false;
}
function joinScan() {
  sheet(`<h3>Сканировать QR-код</h3>
    <p class="small muted">Наведите на QR-код «Подключить мой телефон» на экране компьютера.</p>
    <div class="cam"><video playsinline muted></video><div class="aim"></div><div class="msg">Наведите на QR-код</div></div>
    <div class="acts cam-acts"><label class="btn ghost">Сфотографировать<input type="file" accept="image/*" capture="environment" hidden></label>
      <button class="btn ghost" data-close>Закрыть</button></div>`, (el, close) => {
    const onCode = (c) => {
      if (joinCode(c)) return close();
      toast(/\/(e|m)\/[^/]/.test(c) ? "Это этикетка склада. Сначала подключите телефон своим QR-кодом с компьютера." : "Это не QR-код подключения телефона", true);
      camera($(".cam", el), onCode);
    };
    camera($(".cam", el), onCode);
    $("input[type=file]", el).onchange = (e) => e.target.files[0] && fromPhoto(e.target.files[0], onCode);
  });
}

/* ------------------------------------------------------------------------------------------------ home */
function viewHome() {
  const u = S.user || {};
  const rows = [];
  const item = (h, title, sub, n, cls) => rows.push(`<a class="row" href="${h}"><span class="t"><b>${title}</b><small>${sub}</small></span><span class="count ${n ? cls : ""}">${n}</span></a>`);
  item("#/tasks", "Мои задачи", "Поставленные вам — отметьте, когда сделаете", myTasks().length, "hot");  // 3.27
  if (can("stock")) {
    item("#/aps", can("approve") ? "На согласовании" : "Мои списания на согласовании", can("approve") ? "Ждут вашего решения" : "Спишутся после проверки менеджера", pendingAps().length, "hot");
    item("#/reqs", can("handle_requests") ? "Заявки из кабинетов" : "Мои заявки", "Новые, принятые и выданные частично", openReqs().length, "hot");
    item("#/stock?f=low", "Ниже минимума", "Пора заказывать", low().length, "warn");
    item("#/exp", "Сроки годности", `Истекли или истекут за ${SOON} дней`, expiring().length, "bad");
  }
  if (can("equipment")) item("#/svc", "Техобслуживание", `Просрочено или в ближайшие ${SOON} дней`, serviceDue().length, "warn");
  const quick = [];
  if (can("use")) quick.push(`<a class="btn soft" href="#/do/use">Расход</a>`);
  if (can("receive")) quick.push(`<a class="btn soft" href="#/do/receive">Приход</a>`);
  if (can("request")) quick.push(`<a class="btn soft" href="#/do/request">Заявка</a>`);
  if (can("transfer")) quick.push(`<a class="btn soft" href="#/do/transfer">Выдать в кабинет</a>`);
  page(u.name ? `Здравствуйте, ${greetName(u.name)}` : "Склад", `
    <button class="finder" id="hero"><i></i><em></em><b>Сканировать</b><small>Штрихкод материала или QR-этикетка оборудования — откроется его карточка</small></button>
    <div class="list">${rows.join("") || '<div class="empty"><b>Нет доступа к складу</b>У вашей должности нет прав склада и оборудования.</div>'}</div>
    ${quick.length ? `<div class="sec">Быстро</div><div class="acts">${quick.join("")}</div>` : ""}
    <p class="small muted">${S.last ? "Обновлено " + new Date(S.last).toLocaleString("ru-RU", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) : "Ещё не обновлялось"}</p>`, { tab: "#/", av: true });
  $("#hero").onclick = () => go("#/scan");
}

/* ------------------------------------------------------------------------------------------------ 3.26: the nurse */
/* The stock of one cabinet without approving or editing the stock (stock_ops alone): the home of big tiles (the design «Д»),
   the shift («Я на месте» / «Ухожу» — a row of shift_marks, the computers put it into their timesheet), the doctor of the
   cabinet's chair now (the setting «doc_hours» a computer puts there: the chair, the doctor, the hours — no patients), and
   «Записать расход» in two steps: the material by its picture, then how many. Plain words, big type, big buttons. */
const nurse = () => { const p = (S.user && S.user.perms) || []; return p.includes("stock_ops") && !p.includes("stock_edit") && !p.includes("stock_approve"); };
const nmb = (s) => esc(s).replace(/№ (?=\S)/g, "№&nbsp;")  // 3.33: «Зеркало … №&nbsp;5» — the sign stays with its number
  .replace(/(\d) (?=(?:л|мл|г|кг|мм|см|м|шт|%)(?![а-яёa-z]))/gi, "$1&nbsp;");  // 3.34: «23&nbsp;л» — a number keeps its unit
const nb = (s) => esc(s).replace(/ /g, "&nbsp;");                     // a name of a doctor or a time is never broken
const qn = (x, unit) => `${q3(x).toLocaleString("ru-RU", { maximumFractionDigits: 3 })}&nbsp;${esc(unit || "шт.")}`;  // «6 шт.» in one piece
const hmNow = () => { const d = new Date(); return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"); };
const myLogin = () => String((S.user || {}).login || "").toLowerCase();
const cabKey = () => "cab:" + myLogin();
const cabinets = () => places().filter((p) => p.id);
/** The nurse's cabinet: the one chosen on this phone, else the place with a chair where she marked her arrival; "" — the clinic
 *  has no cabinets (the main stock); null — not known yet (asked before what needs it). */
function cab() {
  if (!cabinets().length) return "";
  const c = LS.get(cabKey()), okLoc = (x) => x && D.locs.has(x) && Number(D.locs.get(x).active ?? 1);
  // 3.31: the doctor's cabinet is the one with his chair of today's hours, unless he chose another today
  if (doctor() && !(okLoc(c) && LS.get("cabday:" + myLogin()) === today())) {
    const l = myHours(), hm = hmNow(), h = l.find((x) => x.from <= hm && hm < x.to) || l.find((x) => x.from > hm) || l[l.length - 1];
    const p = h && cabinets().find((x) => x.chair && chairNorm(x.chair) === chairNorm(h.chair));
    if (p) return p.id;
  }
  if (okLoc(c)) return c;
  const ok = (x) => x.kind === "in" && x.location_id && D.locs.has(x.location_id) && Number(D.locs.get(x.location_id).active ?? 1);
  const m = myMarks().filter(ok), withChair = m.filter((x) => (D.locs.get(x.location_id) || {}).chair);
  const last = (withChair.length ? withChair : m).slice(-1)[0];
  return last ? last.location_id : null;
}
function chooseCab(then) {
  const cur = cab();
  sheet(`<h3>Где вы сегодня работаете?</h3><div class="list">${cabinets().map((p) => `<button class="row tall" data-c="${esc(p.id)}"><span class="t"><b>${esc(p.name)}</b>
      ${p.chair ? `<small>${esc(p.chair)}</small>` : ""}</span>${p.id === cur ? '<span class="chip acc">сейчас</span>' : ""}</button>`).join("")}</div>
    <button class="btn ghost mt10" data-close>Отмена</button>`, (el, close) => {
    $$("[data-c]", el).forEach((b) => (b.onclick = () => { LS.set(cabKey(), b.dataset.c); LS.set("cabday:" + myLogin(), today()); close(); then ? then(b.dataset.c) : route(); }));
  });
}
const withCab = (fn) => { const c = cab(); if (c === null) chooseCab(fn); else fn(c); };

/* the marks of today: the ones from the cloud, the ones made here this session (until the cloud's come) and the queued ones */
function myMarks(day) {
  const me = myLogin(), seen = new Set(), out = [];
  const add = (m) => { if (!m || seen.has(m.id) || (day && m.date !== day)) return; seen.add(m.id); out.push(m); };
  D.marks.filter((m) => String(m.login || "").toLowerCase() === me).forEach(add);
  (S.marks || []).filter((m) => m.login === me).forEach(add);
  for (const q of S.queue) if (q.body.kind === "shift" && q.body.what !== "check" && !q.error) add({ id: "SM-" + q.op, login: me, kind: q.body.what, at: q.body.at, date: String(q.body.at || "").slice(0, 10), location_id: q.body.location_id || "" });
  return out.sort((a, b) => String(a.at).localeCompare(String(b.at)));
}
const MARK_T = { in: "Начать смену", out: "Завершить смену", break: "Перерыв", back: "Закончить перерыв" };  // 3.29: the client's words
const homeOrShift = () => /^(#\/?)?$|^#\/shift/.test(location.hash);
async function markShift(what, c) {
  const op = opId(), at = stamp();
  const r = await doOp({ op, kind: "shift", what, location_id: c || "", at }, MARK_T[what]).catch((e) => { toast(e.message, true); return null; });
  if (r && !r.queued) (S.marks = S.marks || []).push({ id: "SM-" + op, login: myLogin(), kind: what, at: r.at || at, date: (r.at || at).slice(0, 10), location_id: c || "" });
  if (homeOrShift()) route();
}
/* 3.27 (the card «Д»): the most urgent task with a big «Сделано», «Ещё N задачи» to the tab */
function taskCardHtml(mt) {
  const t0 = mt[0];
  return t0 ? `<div class="tkc"><div class="tkc-from">${ico("tasks")}<span>${esc(fromLabel(t0))} · <span class="tkd d-${t0.st}">${nbsp(dueShort(t0))}</span></span></div>
      <b class="tkc-t">${esc(t0.title)}</b><div class="tkc-acts"><button class="tkc-done" id="tdone">${ico("check")}Сделано</button>
      ${mt.length > 1 ? `<a class="tkc-more" href="#/tasks">Ещё ${mt.length - 1}&nbsp;${plural(mt.length - 1, "задача", "задачи", "задач")}${ico("chevr")}</a>` : ""}</div></div>` : "";
}
function bindTop(mt, c) {
  bindShift(c);  // 3.29: the card «Моя смена» (c undefined: a position without a cabinet — the manager)
  if (mt[0]) $("#tdone").onclick = () => taskDone(mt[0], $("#tdone"));
}
const tile = (h, sq, icon, label, n) => `<a class="tl" href="${h}" data-tile="${h}"><span class="sq ${sq}">${ico(icon)}</span><b>${label}</b>${n ? `<span class="badge">${n}</span>` : ""}</a>`;
const updated = () => `<p class="small muted mt16">${S.last ? "Обновлено " + new Date(S.last).toLocaleString("ru-RU", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) : "Ещё не обновлялось"}</p>`;

/* the doctors of the cabinet's chair on a day, from the setting «doc_hours» (null: no cabinet or no chair — no doctor line) */
const chairNorm = (s) => String(s || "").toLowerCase().replace(/ё/g, "е").replace(/[\s.,;:«»"'()\-–—№]+/g, " ").trim();
function doctorsOf(c, day = today()) {
  const ch = chairNorm((D.locs.get(c || "") || {}).chair);
  if (!ch) return null;
  let h = {};
  try { h = JSON.parse(D.set.get("doc_hours") || "{}") || {}; } catch { /* broken JSON */ }
  return ((h.days || {})[day] || []).filter((x) => chairNorm(x.chair) === ch).sort((a, b) => String(a.from).localeCompare(String(b.from)));
}
/* the lines under «На работе с …»: the doctor of the chair now and the next one (each on its own line, the whole width) */
function doctorNow(c) {
  const list = doctorsOf(c);
  if (!list) return [];
  const hm = hmNow(), now = list.find((x) => x.from <= hm && hm < x.to), next = list.find((x) => x.from > hm && (!now || x.doctor !== now.doctor));
  if (now) return [`Сейчас врач: ${nb(now.doctor)}`, ...(next ? [`С&nbsp;${nb(next.from)} — ${nb(next.doctor)}`] : [])];
  if (next) return [`Врач с&nbsp;${nb(next.from)}: ${nb(next.doctor)}`];
  return [list.length ? "Приёмы врачей на сегодня закончились" : "Сегодня врачей в кабинете нет"];
}

/* pictures of materials: a photo sent from this phone, else the usual picture by the words of the name (as the program, stock-nurse.js) */
const MAT_PIC_RULES = [
  ["carpule", ["карпул", "анестет", "артикаин", "ультракаин", "убистезин", "септанест", "мепивака", "лидокаин", "скандонест"]],
  ["syringe", ["шприц", "композит", "flow", "флоу", "пломбир"]], ["disinfectant", ["дез", "антисепт", "спрей", "хлоргекс", "гипохлор"]],
  ["gloves", ["перчат"]], ["napkins", ["салфет", "полотен", "бумаг", "туалет"]], ["tube", ["тюбик", "паст", "гель", "крем"]],
  ["bottle", ["флакон", "бонд", "адгез", "жидкост", "праймер", "капл"]], ["jar", ["баноч", "порош", "альгинат", "слепоч", "гипс", "силикон"]],
];
const MAT_PIC_CATS = { "пломбировочные материалы": "syringe", "анестезия": "carpule", "эндодонтия": "bottle", "ортопедия и слепочные материалы": "jar",
  "гигиена и профилактика": "tube", "дезинфекция и стерилизация": "disinfectant", "расходные одноразовые": "gloves", "хозяйственные товары": "napkins" };
function matPic(m) {
  const own = S.photos.filter((p) => p.mid === m.id).sort((a, b) => b.at - a.at)[0];
  if (own) return `<img class="own" src="${esc(own.thumb)}" alt="">`;
  const n = ` ${String(m.name || "").toLowerCase().replace(/ё/g, "е")} `, c = String(m.category || "").trim().toLowerCase();
  const r = MAT_PIC_RULES.find(([, w]) => w.some((x) => n.includes(x)));
  return `<img src="img/${r ? r[0] : MAT_PIC_CATS[c] || "box"}.webp" alt="">`;
}

/* the home: who, the card «Моя смена» (3.29, variant А), the first task, six big tiles */
function viewNurse() {
  const u = S.user || {}, c = cab();
  const ready = D.reqs.filter((r) => mine(r) && ["accepted", "partial"].includes(r.status)).length;
  const mt = myTasks();
  page("", `<div class="nhd"><a class="av" href="#/me" aria-label="Профиль">${esc(initials(greetName(u.name, true) || u.name))}</a>
      <button class="who2" id="cab"><b>${esc(greetName(u.name) || u.name || "")}</b><small>${c === null ? "Выберите кабинет" : esc(placeName(c))}${cabinets().length ? ico("chevr") : ""}</small></button>
      <span id="net" class="net" hidden></span>${bellHtml(mt)}</div><div id="down"></div>
    ${shiftCard(c)}${taskCardHtml(mt)}
    <div class="tgrid">
      ${tile("#/use", "info", "drop", "Записать расход")}${tile("#/n/request", "", "cart", "Заказать материалы")}
      ${tile("#/get", "ok", "truck", "Получить со склада", ready)}${tile("#/n/writeoff", "warn", "broken", "Испорчено или просрочено")}
      ${tile("#/n/return", "mut", "undo", "Вернуть на склад")}${tile("#/n/cabinet", "mut", "box", "Материалы кабинета")}
    </div>
    ${updated()}`, { tab: "#/", bare: true });
  if (cabinets().length) $("#cab").onclick = () => chooseCab();
  bindTop(mt, c);
  S.tick = setInterval(() => refreshCard(c), 30000);  // the minutes of the card (in place: the page does not jump to the top)
}

/* ------------------------------------------------------------------------------------------------ 3.29: «Моя смена» */
/* Variant А: the card on top of the nurse's home opens the screen of the shift. The live state is her own marks of today
   (shift_marks in / break / back / out — the ones made here count at once, the queued ones too); the plan, the history and the
   checklist are her rows of shift_days, which the computers of the clinic work out from «Графики работы» and the timesheet;
   the ticks are rows of shift_checks. The plan shows the doctors' hours of her chair — never the patients. */
const MON1 = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"];
const WD = ["вс", "пн", "вт", "ср", "чт", "пт", "сб"];
const tOf = (s) => { const d = s ? new Date(String(s).slice(0, 19).replace(" ", "T")) : null; return d && !isNaN(d) ? d : null; };  // the clinic's time
const hmOf = (d) => (d ? String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0") : "");
const atDay = (day, hm) => (/^\d\d:\d\d$/.test(hm || "") ? new Date(`${day}T${hm}:00`) : null);
const dur = (min) => { const m = Math.max(0, Math.floor(min || 0)), h = Math.floor(m / 60); return h ? `${h}&nbsp;ч${m % 60 ? ` ${m % 60}&nbsp;мин` : ""}` : `${m}&nbsp;мин`; };
const clock = (sec) => { const s = Math.max(0, Math.floor(sec)); return [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60].map((x) => String(x).padStart(2, "0")).join(":"); };
const pct = (f) => Math.round(Math.max(0, Math.min(1, f || 0)) * 100);
const bar = (f) => `<span class="ms-bar"><i data-pct="${pct(f)}"></i></span>`;
const dayLong = (d) => `${Number(d.slice(8, 10))} ${MON[Number(d.slice(5, 7)) - 1]}`;
const monthOf = (ym, n) => { const d = new Date(Number(ym.slice(0, 4)), Number(ym.slice(5, 7)) - 1 + n, 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; };
const short = (t) => { const s = String(t || "").replace(/\s+/g, " ").trim(); return s.length > 18 ? s.slice(0, 17).trimEnd() + "…" : s; };
const MARK_LOG = { in: "Начали смену", out: "Завершили смену", break: "Перерыв", back: "Закончили перерыв" };

/** A day from her marks: none | in | break | left, the arrival, the leaving, the breaks (the open one apart), the time worked (s);
 *  the plan and the usual break from her row of shift_days. Coming back after leaving opens the day again, as the timesheet does. */
function shiftInfo(day = today()) {
  let came = null, out = null, brk = 0, from = null, state = "none";
  const marks = myMarks(day), breaks = [];
  for (const m of marks) {
    const t = tOf(m.at);
    if (!t || !MARK_LOG[m.kind]) continue;
    if (from && m.kind !== "break") { brk += (t - from) / 1e3; breaks.push({ from, to: t }); from = null; }
    if (m.kind === "in") { came = came || t; out = null; state = "in"; }
    else if (m.kind === "break") { from = from || t; state = "break"; }
    else if (m.kind === "back") state = "in";
    else if (m.kind === "out") { out = t; state = "left"; }
  }
  const now = new Date(), r = D.days.get(day) || {}, open = from ? Math.max(0, (now - from) / 1e3) : 0;
  const worked = came ? Math.max(0, ((state === "left" ? out : now) - came) / 1e3 - brk - open) : 0;
  const pS = atDay(day, r.plan_start), pE = atDay(day, r.plan_end);
  return { state, came, out, brk, from, open, worked, breaks, marks, row: r, plan: pS && pE ? [r.plan_start, r.plan_end] : null, pE,
    planMin: pS && pE ? Math.max(0, (pE - pS) / 6e4) : 0, usual: Number(r.break_usual ?? 30) || 30 };
}
/* «До конца смены 7 ч 36 мин» on the screen (after the plan's end: «По плану до 18:00») */
const leftTxt = (s) => { const l = s.pE ? (s.pE - Date.now()) / 6e4 : 0; return l > 0 ? `До конца смены<b>${dur(l)}</b>` : `По плану до<b>${s.plan ? s.plan[1] : ""}</b>`; };

/* «Задачи на смену»: the list of her position for the day (from shift_days) and her ticks — the cloud's rows, the ones made here
   this session and the queued ones; the latest of each item wins */
function checklist(d = today()) {
  try { const l = JSON.parse((D.days.get(d) || {}).checklist || "[]"); return Array.isArray(l) ? l.filter((x) => x && x.id && x.title) : []; } catch { return []; }
}
function myChecks(d = today()) {
  const out = new Map(), put = (item, v) => { const o = out.get(item); if (!o || String(v.at || "") >= String(o.at || "")) out.set(item, v); };
  for (const r of D.checks) if (r.date === d) put(r.item, { done: !!Number(r.done), at: r.at });
  for (const [k, v] of S.ticks || []) if (k.startsWith(d + "|")) put(k.slice(11), v);
  for (const q of S.queue) if (q.body.kind === "shift" && q.body.what === "check" && !q.error && q.body.day === d) put(q.body.item, { done: !!q.body.done, at: q.body.at });
  return out;
}
async function tick(it, done) {
  if (!it) return;
  const at = stamp(), day = today(), key = day + "|" + it.id;
  (S.ticks = S.ticks || new Map()).set(key, { done, at });
  const again = () => { if (location.hash !== "#/shift/list") return; const y = window.scrollY; route(); window.scrollTo(0, y); };  // the list keeps its place
  again();
  const r = await doOp({ kind: "shift", what: "check", item: it.id, done: done ? 1 : 0, at, day }, (done ? "Отмечено: " : "Снята отметка: ") + it.title, true)
    .catch((e) => { toast(e.message, true); return null; });
  if (!r) S.ticks.delete(key);
  else if (r.at) S.ticks.set(key, { done, at: r.at });  // the time of the cloud (or of the computer): the same clock as its rows
  again();
}

/* the card on top of the nurse's home (3.29; and of the stock manager's): not started → «Начать смену»; going → the time worked, to the end, the bar against the
   plan, «Перерыв» and «Открыть»; a break → its minutes, «Закончить перерыв»; finished → when and how long, «Я снова на месте» */
function shiftCard(c) {
  const s = shiftInfo(), plan = s.plan ? s.plan.join("–") : "";
  const hd = (title, sub) => `<a class="hd" href="#/shift"><span class="dot"></span><b>${title}</b><small>${sub}</small>${ico("chevr")}</a>`;
  if (s.state === "none") {
    const first = doctor() ? null : (doctorsOf(c) || [])[0], mh = doctor() ? myHours()[0] : null;  // 3.31: the doctor's own hours
    const line = [plan && `План: ${nb(plan)}`, first && `с&nbsp;${nb(first.from)} врач ${nb(first.doctor)}`, mh && `приём с&nbsp;${nb(mh.from)}`].filter(Boolean).join(" · ");
    return `<div class="ms-card off" id="msCard">${hd("Моя смена", "не начата")}${line ? `<p class="plan">${line}</p>` : ""}
      <button class="start" id="msStart">${ico("play")}Начать смену</button></div>`;
  }
  if (s.state === "left") {
    return `<div class="ms-card off" id="msCard">${hd("Моя смена", "завершена")}
      <p class="plan">Смена завершена в&nbsp;${hmOf(s.out)} · ${dur(s.worked / 60)}</p>
      <div class="ms-acts one"><button class="b-soft" id="msAgain">${ico("play")}Я снова на месте</button></div></div>`;
  }
  if (s.state === "break") {
    return `<div class="ms-card brk" id="msCard">${hd("Перерыв", `с&nbsp;${hmOf(s.from)}`)}
      <div class="tm"><b class="ms-big">${dur(s.open / 60)}</b><span>обычно<b>${dur(s.usual)}</b></span></div>${bar(s.open / 60 / s.usual)}
      <div class="ms-acts one"><button class="b-red" id="msBack">${ico("play")}Закончить перерыв</button></div></div>`;
  }
  if (doctor()) return docShiftCard(s);  // 3.31: one green line — his hours, the nurse, «Ухожу»
  const doc = doctorNow(c)[0];
  return `<div class="ms-card" id="msCard">${hd("Моя смена", "идёт")}
    <div class="tm"><b class="ms-big">${dur(s.worked / 60)}</b>${s.pE ? `<span>${s.pE > Date.now() ? `до конца<b>${dur((s.pE - Date.now()) / 6e4)}</b>` : `план до<b>${s.plan[1]}</b>`}</span>` : ""}</div>
    ${s.planMin ? bar(s.worked / 60 / s.planMin) : ""}
    <div class="sub"><span>с&nbsp;${hmOf(s.came)}${plan ? ` · план ${nb(plan)}` : ""}</span>${doc ? `<span>${doc}</span>` : ""}</div>
    <div class="ms-acts"><button class="b-soft" id="msBreak">${ico("coffee")}Перерыв</button><a class="b-red" href="#/shift">Открыть${ico("chevr")}</a></div></div>`;
}
/* the cabinet of the shift: the nurse's; undefined — a position that works without one (the stock manager, 3.28) */
const shiftCab = () => (nurse() ? cab() : undefined);
function bindShift(c) {
  const on = (id, fn) => { const b = $("#" + id); if (b) b.onclick = () => fn(b); };
  const start = (b) => (c === undefined ? (b.disabled = true, markShift("in", "")) : withCab((cc) => { b.disabled = true; markShift("in", cc); }));
  on("msStart", start); on("msAgain", start);
  on("msBreak", (b) => { b.disabled = true; markShift("break", c); });
  on("msBack", (b) => { b.disabled = true; markShift("back", c); });
  on("msEnd", (b) => { if (confirm("Завершить смену? Время ухода уйдёт в табель клиники.")) { b.disabled = true; markShift("out", c); } });
}
function refreshCard(c) {  // the minutes of the card on the home, in place
  const el = $("#msCard");
  if (!el || $(".sheet") || !/^(#\/?)?$/.test(location.hash)) return;
  el.outerHTML = shiftCard(c);
  widths($("#msCard")); bindShift(c);
}

/* the header of the screens of the shift (no tab bar: a screen of its own, back to where she came from) */
const shTop = (title, sub) => `<div class="ms-top"><button class="back" data-back aria-label="Назад">${ico("back")}</button>
  <div class="t"><h1>${title}</h1><small>${sub}</small></div><span id="net" class="net" hidden></span></div><div id="down"></div>`;

/* «План смены»: the arrival, the breaks, the doctors' hours of her chair, today's tasks with a time, the end — in time order */
function planChips(s, c, d) {
  const out = [], now = hmNow();
  if (s.came) out.push({ t: hmOf(s.came), b: hmOf(s.came), l: "Пришли&nbsp;✓", cls: "done" });
  else if (s.plan) out.push({ t: s.plan[0], b: s.plan[0], l: "Начало смены" });
  for (const x of s.breaks) out.push({ t: hmOf(x.from), b: hmOf(x.from), l: `Перерыв ${dur((x.to - x.from) / 6e4)}`, cls: "done" });
  if (s.from) out.push({ t: hmOf(s.from), b: hmOf(s.from), l: "Перерыв", cls: "brk" });
  for (const x of doctor() ? myHours(d) : doctorsOf(c) || []) out.push({ t: x.from, b: nb(`${x.from}–${x.to}`), l: doctor() ? "Приём" : nb(x.doctor), cls: x.from <= now && now < x.to ? "now" : x.to <= now ? "past" : "" });
  for (const t of myTasks()) if (String(t.due || "").slice(0, 10) === d && t.due.length > 10) out.push({ t: t.due.slice(11, 16), b: t.due.slice(11, 16), l: esc(short(t.title)), cls: t.st === "late" ? "late" : "" });
  if (s.state === "left") out.push({ t: hmOf(s.out), b: hmOf(s.out), l: "Ушли&nbsp;✓", cls: "done" });
  else if (s.plan) out.push({ t: s.plan[1], b: s.plan[1], l: "Конец смены" });
  return out.sort((a, b) => a.t.localeCompare(b.t));
}

/* what she did today: the numbers and the log of «Результаты смены» */
function results(d = today()) {
  const me = myLogin(), s = shiftInfo(d), day = (x) => String(x || "").slice(0, 10) === d;
  const lines = (a) => { try { const l = JSON.parse(a.payload || "{}").lines; return Array.isArray(l) ? l : []; } catch { return []; } };
  const aps = D.aps.filter((a) => mine(a) && a.kind === "consume" && day(a.created_at) && !["cancelled", "draft"].includes(a.status));
  const reqs = D.reqs.filter((r) => mine(r) && day(r.created_at) && !["cancelled", "draft"].includes(r.status));
  const cl = checklist(d), ck = myChecks(d), ticks = cl.filter((x) => (ck.get(x.id) || {}).done);
  const tasks = (D.tasks || []).filter((t) => t.status === "done" && String(t.assignee || "").toLowerCase() === me && day(t.done_at));
  return { s, aps, reqs, cl, ck, ticks, tasks, lines, useN: aps.reduce((n, a) => n + lines(a).length, 0), doneN: ticks.length + tasks.length };
}

/* the screen «Моя смена» */
function viewShift() {
  const c = shiftCab(), d = today(), s = shiftInfo(d), mt = myTasks(), t0 = mt[0], plan = s.plan ? s.plan.join("–") : "";
  let st, btns;
  if (s.state === "break") {
    st = `<div class="ms-st brk"><div class="s1"><span class="dot"></span>Перерыв</div>
      <div class="s2"><span>Начало перерыва: <b>${hmOf(s.from)}</b></span><span>Смена: <b>с&nbsp;${hmOf(s.came)}</b></span></div>
      <div class="s3"><b class="clk" id="msClk">${clock(s.open)}</b><span>Обычно<b>${dur(s.usual)}</b></span></div>${bar(s.open / 60 / s.usual)}</div>`;
    btns = `<div class="ms-btns one"><button class="b-red" id="msBack">${ico("play")}Закончить перерыв</button></div>`;
  } else if (s.state === "in") {
    st = `<div class="ms-st"><div class="s1"><span class="dot"></span>Смена идёт</div>
      <div class="s2"><span>Начало: <b>${hmOf(s.came)}</b></span>${plan ? `<span>План: <b>${nb(plan)}</b></span>` : ""}</div>
      <div class="s3"><b class="clk" id="msClk">${clock(s.worked)}</b>${s.pE ? `<span id="msLeft">${leftTxt(s)}</span>` : ""}</div>${s.planMin ? bar(s.worked / 60 / s.planMin) : ""}</div>`;
    btns = `<div class="ms-btns"><button class="b-red" id="msEnd">${ico("stop")}Завершить смену</button><button class="b-soft" id="msBreak">${ico("coffee")}Перерыв</button></div>`;
  } else if (s.state === "left") {
    st = `<div class="ms-st off"><div class="s1"><span class="dot"></span>Смена завершена</div>
      <div class="s2"><span>Пришли: <b>${hmOf(s.came)}</b></span><span>Ушли: <b>${hmOf(s.out)}</b></span></div>
      <div class="s3"><b class="clk">${dur(s.worked / 60)}</b>${plan ? `<span>План<b>${nb(plan)}</b></span>` : ""}</div>${s.planMin ? bar(s.worked / 60 / s.planMin) : ""}</div>`;
    btns = `<div class="ms-btns one"><button class="b-soft" id="msAgain">${ico("play")}Я снова на месте</button></div>`;
  } else {
    const first = doctor() ? null : (doctorsOf(c) || [])[0], mh = doctor() ? myHours()[0] : null;
    st = `<div class="ms-st off"><div class="s1"><span class="dot"></span>Смена не начата</div>
      <div class="s2"><span>${plan ? `План: <b>${nb(plan)}</b>` : "План на сегодня не задан"}</span>${first ? `<span>Врач с&nbsp;${nb(first.from)}: <b>${nb(first.doctor)}</b></span>` : ""}${mh ? `<span>Приём с&nbsp;<b>${nb(mh.from)}</b></span>` : ""}</div></div>`;
    btns = `<div class="ms-btns one"><button class="b-red" id="msStart">${ico("play")}Начать смену</button></div>`;
  }
  const now = t0 ? `<div class="ms-now"><div class="ms-lbl">${ico("target")}Текущая задача</div><b class="t">${esc(t0.title)}</b>
      <small>${esc(fromLabel(t0))} · <span class="tkd d-${t0.st}">${nbsp(dueShort(t0))}</span></small>
      <button class="done" id="msDone">${ico("check")}Отметить выполнение</button></div>` : "";
  const chips = planChips(s, c, d);
  const planSec = chips.length ? `<div class="ms-sec"><div class="h">${ico("cal")}План смены<span>сегодня</span></div><div class="ms-chips" id="msChips">
      ${chips.map((x) => `<div class="ms-chip ${x.cls || ""}"><b>${x.b}</b><small>${x.l}</small></div>`).join("")}</div></div>` : "";
  const cl = checklist(d), ck = myChecks(d), n = cl.filter((x) => (ck.get(x.id) || {}).done).length, r = results(d);
  const nw = mt.filter((t) => String(t.created_at || "").slice(0, 10) === d).length, rest = mt.length - nw;
  const tasksSub = !mt.length ? "Новых поручений нет" : nw ? `<span class="pill">${nw}&nbsp;${plural(nw, "новое", "новых", "новых")}</span>${rest ? ` · ещё ${rest} в&nbsp;работе` : ""}` : `${mt.length} в&nbsp;работе`;
  const rows = `<div class="ms-sec ms-rows">
    ${cl.length ? `<a href="#/shift/list"><span class="sq ok">${ico("tasks")}</span><span class="t"><b>Задачи на смену</b><small>${n} из ${cl.length} ${plural(cl.length, "выполнена", "выполнено", "выполнено")}</small><span class="pb"><i data-pct="${pct(n / cl.length)}"></i></span></span>${ico("chevr")}</a>` : ""}
    <a href="#/tasks"><span class="sq">${ico("user")}</span><span class="t"><b>Поручения</b><small>${tasksSub}</small></span>${ico("chevr")}</a>
    <a href="#/shift/results"><span class="sq info">${ico("chart")}</span><span class="t"><b>Результаты смены</b><small>расход ${r.useN} · задачи ${r.doneN} · ${dur(s.worked / 60)}</small></span>${ico("chevr")}</a>
    <a href="#/shift/history"><span class="sq mut">${ico("hist")}</span><span class="t"><b>История смен</b><small>табель за ${MON1[Number(d.slice(5, 7)) - 1]}</small></span>${ico("chevr")}</a></div>`;
  page("", shTop("Моя смена", [c ? esc(placeName(c)) : "", dayLong(d)].filter(Boolean).join(" · ")) + st + btns + now + planSec + rows, { bare: true, notabs: true });
  bindShift(c);
  if (t0) $("#msDone").onclick = () => taskDone(t0, $("#msDone"));
  const box = $("#msChips"), cur = box && $(".ms-chip.now, .ms-chip.brk", box);
  if (cur) box.scrollLeft = Math.max(0, cur.offsetLeft - box.offsetLeft - 16);  // the doctor of now in sight
  S.tick = setInterval(() => {  // the timer ticks; a new state (a mark from the computer) draws the screen again
    const k = $("#msClk");
    if (!k) return;
    const x = shiftInfo(d);
    if (x.state !== s.state || d !== today()) return route();
    k.textContent = clock(x.state === "break" ? x.open : x.worked);
    const l = $("#msLeft"), b = $(".ms-st .ms-bar i");
    if (l) l.innerHTML = leftTxt(x);
    if (b) { b.dataset.pct = pct(x.state === "break" ? x.open / 60 / x.usual : x.planMin ? x.worked / 60 / x.planMin : 0); widths($(".ms-st")); }
  }, 1000);
}

/* «Задачи на смену»: the list of her position, each item with a big tick */
function viewShiftList() {
  const d = today(), cl = checklist(d), ck = myChecks(d), n = cl.filter((x) => (ck.get(x.id) || {}).done).length;
  const body = cl.length ? `<div class="ms-prog"><span><b>${n} из ${cl.length}</b> ${plural(cl.length, "выполнена", "выполнено", "выполнено")}</span>${bar(n / cl.length)}</div>
      <div class="ms-sec ms-list">${cl.map((x) => { const v = ck.get(x.id) || {}; return `<button class="ms-ck${v.done ? " on" : ""}" data-i="${esc(x.id)}" aria-pressed="${v.done ? "true" : "false"}">
        <span class="box">${ico("check")}</span><span class="t"><b>${esc(x.title)}</b>${v.done && v.at ? `<small>Отмечено в&nbsp;${esc(String(v.at).slice(11, 16))}</small>` : ""}</span></button>`; }).join("")}</div>
      <p class="ms-mut">Список задач на смену для вашей должности составляет директор в программе. Отметки видны только вам и директору.</p>`
    : `<div class="tk-none"><span class="sq ok">${ico("tasks")}</span><b>Список ещё не составлен</b><span>Задачи на смену для вашей должности директор задаёт в программе: «Графики работы» → «Чек-лист смены».</span></div>`;
  page("", shTop("Задачи на смену", `Сегодня, ${dayLong(d)}`) + body, { bare: true, notabs: true });
  $$("[data-i]").forEach((b) => (b.onclick = () => tick(cl.find((x) => x.id === b.dataset.i), !(ck.get(b.dataset.i) || {}).done)));
}

/* «Результаты смены»: the numbers of today and the log «Что сделано» */
function viewShiftResults() {
  const d = today(), r = results(d), s = r.s, brk = (s.brk + s.open) / 60;
  const tk = r.tasks.length;
  const nums = `<div class="ms-nums">
    <div class="ms-num"><small>Отработано</small><b>${dur(s.worked / 60)}</b><em>${s.planMin ? `из ${dur(s.planMin)} по&nbsp;графику` : "по отметкам"}</em></div>
    <div class="ms-num"><small>Перерыв</small><b>${dur(brk)}</b><em>${brk || s.from ? `обычно ${dur(s.usual)}` : "ещё не было"}</em></div>
    <div class="ms-num"><small>Расход записан</small><b>${r.useN}</b><em>${plural(r.useN, "позиция", "позиции", "позиций")} материалов</em></div>
    ${r.cl.length ? `<div class="ms-num"><small>Задачи</small><b>${r.ticks.length} из ${r.cl.length}</b><em>${tk ? `и ${tk}&nbsp;${plural(tk, "поручение", "поручения", "поручений")}` : "задачи на смену"}</em></div>`
      : `<div class="ms-num"><small>Поручения</small><b>${tk}</b><em>${plural(tk, "выполнено", "выполнено", "выполнено")} сегодня</em></div>`}</div>`;
  const log = [];
  for (const m of s.marks) log.push({ t: String(m.at || "").slice(11, 16), a: MARK_LOG[m.kind] || "", b: m.kind === "in" && m.location_id && D.locs.has(m.location_id) ? esc(placeName(m.location_id)) : "" });
  for (const x of r.ticks) log.push({ t: String((r.ck.get(x.id) || {}).at || "").slice(11, 16), a: `${esc(x.title)}&nbsp;✓`, b: "задача на смену" });
  for (const a of r.aps) log.push({ t: String(a.created_at || "").slice(11, 16), a: `Расход: ${esc(a.summary || "")}`,
    b: a.status === "pending" ? "на проверке у менеджера склада" : a.status === "rejected" ? "отклонён" : "" });
  for (const q of r.reqs) { const n = r.lines(q).length; log.push({ t: String(q.created_at || "").slice(11, 16), a: `Заявка на склад №&nbsp;${esc(q.number || "—")}`, b: n ? `${n} ${plural(n, "позиция", "позиции", "позиций")}` : "" }); }
  for (const t of r.tasks) log.push({ t: String(t.done_at || "").slice(11, 16), a: `${esc(t.title)}&nbsp;✓`, b: "поручение" });
  log.sort((a, b) => a.t.localeCompare(b.t));
  const body = nums + `<div class="ms-sec"><div class="h">${ico("hist")}Что сделано</div><div class="ms-log">${log.length
    ? log.map((x) => `<div><span class="tt">${esc(x.t)}</span><span>${x.a}${x.b ? `<small>${x.b}</small>` : ""}</span></div>`).join("")
    : `<div><span>Пока ничего — начните смену, отметьте задачи, запишите расход.</span></div>`}</div></div>
    <p class="ms-mut">Начало, перерывы и конец смены уходят в табель на компьютере клиники.</p>`;
  page("", shTop("Результаты смены", `Сегодня, ${dayLong(d)}`) + body, { bare: true, notabs: true });
}

/* «История смен»: a month of her days against the plan (the previous month and this one are on the phone) */
const ST_PH = (r) => ({ ok: ["по графику", "ok"], late: [`опоздание ${Number(r.late_min) || ""}&nbsp;мин`, "warn"],
  early: [`ушли раньше на ${Number(r.early_min) || ""}&nbsp;мин`, "warn"], absent: ["нет отметки", "bad"], noleave: ["нет ухода", "bad"],
  extra: ["вне графика", ""] })[r.status] || null;
function viewShiftHistory(qs) {
  const t = today(), cur = t.slice(0, 7), prev = monthOf(cur, -1);
  const m = [cur, prev].includes(qs.get("m")) ? qs.get("m") : cur;
  const live = shiftInfo(t);
  const days = [...D.days.values()].filter((r) => String(r.date).slice(0, 7) === m && r.date <= t && (r.came || r.plan_start || r.date === t))
    .sort((a, b) => b.date.localeCompare(a.date));
  if (m === cur && live.came && !days.some((r) => r.date === t)) days.unshift({ date: t });  // today's shift before the computer's row
  let n = 0, fact = 0, plan = 0;
  const line = (r) => {
    const today_ = r.date === t && live.came, wd = WD[new Date(r.date + "T12:00:00").getDay()];
    const came = today_ ? hmOf(live.came) : r.came, left = today_ ? (live.state === "left" ? hmOf(live.out) : "") : r.left;
    const f = today_ ? live.worked / 60 : Number(r.fact_min || 0), b = today_ ? (live.brk + live.open) / 60 : Number(r.break_min || 0);
    const pm = r.plan_start && r.plan_end ? Math.max(0, (atDay(r.date, r.plan_end) - atDay(r.date, r.plan_start)) / 6e4) : 0;
    if (came) { n++; fact += f; }
    plan += pm;
    const st = today_ && live.state !== "left" ? ["идёт смена", "acc"] : r.came ? ST_PH(r) : !came && r.status === "absent" ? ST_PH(r) : null;
    const sub = [came && (left || today_) ? dur(f) : "", b ? `перерыв ${dur(b)}` : "", r.edited ? "исправлено в табеле" : ""].filter(Boolean).join(" · ");
    return `<div class="ms-day"><span class="d"><b>${Number(r.date.slice(8, 10))}</b><small>${wd}</small></span><span class="t">
      <b>${came ? `${esc(came)}–${esc(left || "…")}` : r.plan_start ? `по графику ${esc(r.plan_start)}–${esc(r.plan_end)}` : "—"}</b>${sub ? `<small>${sub}</small>` : ""}
      ${st ? `<span class="chip ${st[1]}">${st[0].replace(/ /g, "&nbsp;")}</span>` : ""}</span></div>`;
  };
  const rows = days.map(line).join("");
  const name = MON1[Number(m.slice(5, 7)) - 1];
  const head = `<div class="ms-mon"><button id="hPrev" aria-label="Предыдущий месяц"${m === prev ? " disabled" : ""}>${ico("back")}</button>
    <div class="m"><b>${name[0].toUpperCase() + name.slice(1)} ${m.slice(0, 4)}</b><small>${n} ${plural(n, "смена", "смены", "смен")} · ${dur(fact)}${plan ? ` из ${dur(plan)}` : ""}</small></div>
    <button id="hNext" aria-label="Следующий месяц"${m === cur ? " disabled" : ""}>${ico("chevr")}</button></div>`;
  const body = head + (rows ? `<div class="ms-sec">${rows}</div>` : `<div class="tk-none"><span class="sq mut">${ico("hist")}</span><b>Смен в этом месяце нет</b>
      <span>${D.days.size ? "Здесь появятся дни, когда вы начинали смену или они были в графике." : "Табель приходит с компьютера клиники — он появится, когда программа на компьютере обновится."}</span></div>`)
    + `<p class="ms-mut">Это ваш табель: начало и конец смены, перерывы и сравнение с графиком работы. Исправить отметку может директор в программе.</p>`;
  page("", shTop("История смен", "Табель и прошлые смены") + body, { bare: true, notabs: true });
  $("#hPrev").onclick = () => location.replace("#/shift/history?m=" + prev);
  $("#hNext").onclick = () => location.replace("#/shift/history?m=" + cur);
}
const bellHtml = (mt) => `<a class="nbell" href="#/tasks" aria-label="Задачи">${ico("bell")}${mt.length ? `<span class="badge">${mt.length}</span>` : ""}</a>`;

/* the tiles that are the usual forms, with the nurse's cabinet put in */
function nurseGo(what) {
  withCab((c) => {
    const to = { request: `#/do/request?new=1&loc=${encodeURIComponent(c)}`, writeoff: `#/do/writeoff?new=1&loc=${encodeURIComponent(c)}`,
      return: `#/do/transfer?new=1&from=${encodeURIComponent(c)}&to=`, take: `#/do/transfer?new=1&from=&to=${encodeURIComponent(c)}`,
      cabinet: `#/stock?loc=${encodeURIComponent(c)}` }[what];
    if (to) location.replace(to); else go("#/");
  });
}

/* «Получить со склада»: my requests the stock is ready to give, the ones waiting for it, and taking it myself */
function viewGet() {
  const my = D.reqs.filter((r) => mine(r)), ready = my.filter((r) => ["accepted", "partial"].includes(r.status)), wait = my.filter((r) => r.status === "new");
  // 3.28: what the manager gave today («Выдать всё» of «Заявки медсестёр») — already in the cabinet
  const gave = my.filter((r) => ["done", "partial"].includes(r.status) && String(r.updated_at || "").slice(0, 10) === today());
  const card = (r, issued) => {
    let rl = [], iss = {};
    try { rl = JSON.parse(r.lines || "[]"); iss = JSON.parse(r.issued || "{}") || {}; } catch { /* broken JSON */ }
    if (issued) rl = rl.filter((l) => Number(iss[l.material_id]) > 0).map((l) => ({ ...l, qty: iss[l.material_id] }));
    const what = rl.slice(0, 4).map((l) => { const m = D.mats.get(l.material_id) || { name: "?", unit: "" }; return `${mname(m)} — ${qn(l.qty, m.unit)}`; }).join("<br>");
    return `<div class="ev"><b>Заявка № ${esc(r.number || "—")}</b> ${chip(RQ_ST, r.status)}<small>${when(r.created_at)}${r.need_date ? " · нужно к " + fmtDate(r.need_date) : ""}</small>
      <div class="small mt6">${what}${rl.length > 4 ? `<br>и ещё ${rl.length - 4}` : ""}</div>${r.answer ? `<small>Ответ склада: ${esc(r.answer)}</small>` : ""}</div>`;
  };
  page("Получить со склада", `${ready.length ? `<div class="note ok">Склад принял заявку — подойдите за материалами.</div><div class="list">${ready.map((r) => card(r)).join("")}</div>`
      : empty("Готовых к выдаче заявок нет", "Когда склад примет вашу заявку, она появится здесь.")}
    ${wait.length ? `<div class="sec">Ждут ответа склада</div><div class="list">${wait.map((r) => card(r)).join("")}</div>` : ""}
    ${gave.length ? `<div class="sec">Выдано сегодня — уже в кабинете</div><div class="list">${gave.map((r) => card(r, true)).join("")}</div>` : ""}
    <div class="acts one mt16"><a class="btn soft" href="#/n/request">${ico("cart")}Заказать материалы</a>
      ${can("transfer") ? `<a class="btn ghost" href="#/n/take">${ico("truck")}Взять со склада в кабинет самой</a>` : ""}</div>`, { back: true });
}

/* «Записать расход»: 1 — the material by its picture (the frequent ones of the cabinet first, search, scanner); 2 — how many */
function frequent(c) {
  const since = new Date(Date.now() - 60 * DAY).toISOString().slice(0, 10), n = new Map();
  for (const x of D.moves) if ((x.location_id || "") === (c || "") && Number(x.qty) < 0 && String(x.at || "") >= since && ["consume", "visit", "service"].includes(x.kind)) n.set(x.material_id, (n.get(x.material_id) || 0) + 1);
  return [...n].sort((a, b) => b[1] - a[1]).map(([id]) => D.mats.get(id)).filter((m) => m && Number(m.active ?? 1) && at(m.id, c) > 0).slice(0, 6);
}
const matCard = (m, c) => { const h = at(m.id, c); return `<a class="mat" href="#/use?m=${encodeURIComponent(m.id)}"><span class="pic">${matPic(m)}</span>
  <span class="nm"><b>${mname(m)}</b><small class="${h > 0 ? "" : "none"}">${h > 0 ? `В кабинете: ${qn(h, m.unit)}` : "В кабинете нет"}</small></span></a>`; };
const stepsBar = (n) => `<div class="steps2"><span class="bars"><i class="on"></i><i class="${n > 1 ? "on" : ""}"></i></span><span>Шаг ${n} из 2</span></div>`;
function viewUse(qs) {
  if (!can("use")) return page("Нет доступа", empty("У вашей должности нет на это права"), { back: true });
  const c = cab();
  if (c === null) { page("Записать расход", empty("Выберите кабинет", "Расход записывается на материалы вашего кабинета."), { back: true }); return chooseCab(() => viewUse(qs)); }
  const m = D.mats.get(qs.get("m") || "");
  if (m) return useQty(m, c);
  const fr = frequent(c), frIds = new Set(fr.map((x) => x.id));
  const here = activeMats().filter((x) => at(x.id, c) > 0 && !frIds.has(x.id));
  page("Записать расход", `${stepsBar(1)}<h2 class="q2">Что использовали?</h2>
    <div class="srch"><input id="mq" class="inp" type="search" placeholder="Найти по названию" value="${esc(S.uterm || "")}"><button class="sc" id="msc" aria-label="Сканировать">${ico("scan")}</button></div>
    <div id="mg"></div>`, { back: true, flow: true });
  const draw = () => {
    const t = (S.uterm || "").toLowerCase().trim();
    if (t) {
      const l = activeMats().filter((x) => [x.name, x.code, x.barcode, x.number].some((v) => String(v || "").toLowerCase().includes(t)))
        .sort((a, b) => (at(b.id, c) > 0) - (at(a.id, c) > 0)).slice(0, 40);
      $("#mg").innerHTML = l.length ? `<div class="mgrid mt10">${l.map((x) => matCard(x, c)).join("")}</div>` : empty("Ничего не найдено", "Проверьте название или отсканируйте упаковку.");
      return;
    }
    $("#mg").innerHTML = (fr.length ? `<div class="sec">Часто берёте</div><div class="mgrid">${fr.map((x) => matCard(x, c)).join("")}</div>` : "")
      + (here.length ? `<div class="sec">${fr.length ? "Ещё в кабинете" : "В кабинете"}</div><div class="mgrid">${here.map((x) => matCard(x, c)).join("")}</div>`
        : fr.length ? "" : empty("В кабинете пока нет материалов", "Найдите материал по названию или получите его со склада."));
  };
  draw();
  const q = $("#mq");
  q.oninput = () => { S.uterm = q.value; draw(); };
  $("#msc").onclick = () => sheet(`<h3>Наведите камеру на упаковку</h3>${camHtml()}<button class="btn ghost" data-close>Отмена</button>`, (el, close) =>
    bindCam(el, (code) => { const r = resolve(code); if (r && r.t === "m") { close(); go(`#/use?m=${encodeURIComponent(r.id)}`); } else toast(`Код ${code} не найден среди материалов`, true); }));
}
function useQty(m, c) {
  const have = at(m.id, c), unit = m.unit || "шт.";
  let n = S.useN && S.useN.m === m.id ? S.useN.n : 1;
  page("Записать расход", `${stepsBar(2)}
    <div class="ucard"><span class="pic">${matPic(m)}</span><div class="nm"><b>${mname(m)}</b><small class="${have > 0 ? "" : "c-bad"}">В кабинете сейчас: ${qn(have, unit)}</small></div></div>
    <h2 class="q2">Сколько использовали?</h2>
    <div class="stepper"><button id="minus" aria-label="Меньше">${ico("minus")}</button>
      <label class="n"><input id="un" inputmode="decimal" value="${esc(String(n).replace(".", ","))}" aria-label="Количество"><small>${esc(unit)}</small></label>
      <button id="plus" class="plus" aria-label="Больше">${ico("plus")}</button></div>
    <div class="qchips">${[1, 2, 3, 5].map((k) => `<button data-n="${k}">${k}</button>`).join("")}</div>
    <div id="uerr" class="note bad" hidden></div>
    ${!can("direct") ? `<p class="small muted mt10">Расход проверит менеджер склада — после этого он спишется из кабинета.</p>` : ""}
    <button class="bottombtn" id="usend"></button>`, { back: true, flow: true });
  const inp = $("#un"), send = $("#usend"), err = $("#uerr");
  const val = () => q3(Number(String(inp.value).replace(",", ".").replace(/[^\d.]/g, "")) || 0);
  const show = () => {
    n = val(); S.useN = { m: m.id, n };
    $$("[data-n]").forEach((b) => b.classList.toggle("on", Number(b.dataset.n) === n));
    const over = n > have;
    err.hidden = !over && have > 0;
    err.textContent = have <= 0 ? "Этого материала в кабинете нет — сначала получите его со склада." : over ? `В кабинете только ${q3(have).toLocaleString("ru-RU")} ${unit} — больше записать нельзя.` : "";
    send.disabled = !(n > 0) || over || have <= 0;
    send.innerHTML = `${ico("check")}Записать ${n > 0 ? qn(n, unit) : ""}`;
  };
  const set = (x) => { inp.value = String(q3(Math.max(0, x))).replace(".", ","); show(); };
  $("#minus").onclick = () => set(Math.max(1, Math.ceil(val() - 1)));
  $("#plus").onclick = () => set(Math.floor(val() + 1));
  $$("[data-n]").forEach((b) => (b.onclick = () => set(Number(b.dataset.n))));
  inp.oninput = show;
  show();
  send.onclick = async () => {
    send.disabled = true; send.textContent = "Записываю…";
    try {
      const r = await doOp({ kind: "use", lines: [{ material_id: m.id, qty: String(n) }], location_id: c, comment: "" }, `Расход: ${m.name}`);
      if (r) { S.useN = null; S.uterm = ""; location.replace("#/"); }
    } catch (e) { err.hidden = false; err.textContent = e.message; show(); }
  };
}

/* ------------------------------------------------------------------------------------------------ 3.28: the stock manager */
/* Who runs the stock: the right to change it (stock_edit) or to decide on it (stock_approve), and none of the clinic's own work —
   not the director nor the staff's keeper («staff»), not the reception («schedule_edit»), not a doctor («medcard_edit»): they keep
   their home until their own version (3.30 the управляющий and the director — chief() and director() come first in the route, 3.31
   the doctor). The built-in «Менеджер склада»
   and «Кладовщик» and a position of the clinic built like them. */
const manager = () => {
  const p = (S.user && S.user.perms) || [];
  return (p.includes("stock_edit") || p.includes("stock_approve")) && !nurse() && !["staff", "schedule_edit", "medcard_edit"].some((x) => p.includes(x));
};
const parse = (s, d) => { try { return JSON.parse(s || "") ?? d; } catch { return d; } };
/** «Ольга К.»: the first name and the surname's letter of «Фамилия Имя Отчество» (one word stays), never broken */
const shortName = (n) => { const w = String(n || "").trim().split(/\s+/).filter(Boolean); return nb(w.length > 1 ? `${w[1]} ${w[0][0]}.` : w[0] || ""); };
/** «сегодня в 09:40», «вчера в 18:05», «02.12 в 10:00» */
function whenShort(s) {
  if (!s) return "";
  const d = String(s).slice(0, 10), hm = String(s).slice(11, 16), n = days(d);
  return `${n === 0 ? "сегодня" : n === -1 ? "вчера" : fmtDate(d).slice(0, 5)}${hm ? "&nbsp;в&nbsp;" + hm : ""}`;
}
const cabName = (id) => nb(placeName(id));
/* the write-offs waiting for a decision — for the manager every one of the clinic (the cloud gives them all to the stock's people) */
const waitAps = () => D.aps.filter((a) => a.status === "pending" && !CTRL.has(a.kind) && (can("approve") || can("handle_requests") || mine(a)))
  .sort((a, b) => String(a.created_at).localeCompare(String(b.created_at)));
const openRq = () => D.reqs.filter((r) => ["new", "accepted", "partial"].includes(r.status));

/* one write-off in full: what, where, who, when, why; «Согласовать» (green) and «Отклонить» (white, red words) with the right */
function decCard(a, foot = "") {
  const f = parse(a.payload, {}), ls = Array.isArray(f.lines) ? f.lines : [];
  const l0 = ls[0], m0 = l0 && D.mats.get(l0.material_id);
  const what = m0 ? `${mname(m0)} — ${qn(l0.qty, m0.unit)}${ls.length > 1 ? ` и&nbsp;ещё&nbsp;${ls.length - 1}` : ""}` : esc(a.summary || "—");
  const why = a.kind === "writeoff" ? [f.reason, f.comment].filter(Boolean).map((x) => esc(x)).join(": ") : "Расход в лечении";
  const own = mine(a) && !can("approve");
  return `<div class="dec"><div class="dwho"><span class="sq warn">${ico("broken")}</span><div class="t"><b>${a.kind === "writeoff" ? "Списание" : "Расход"} · ${cabName(a.location_id)}</b>
      <small>${shortName(a.created_name || a.created_by)} · ${whenShort(a.created_at)}</small></div></div>
    <b class="dwhat">${what}</b>${why ? `<span class="dwhy">${why}</span>` : ""}
    ${can("approve") ? `<div class="yn"><button class="yes" data-ok="${esc(a.id)}">${ico("check")}Согласовать</button><button class="no" data-no="${esc(a.id)}">${ico("x")}Отклонить</button></div>`
      : own ? `<div class="yn one"><button class="no n" data-cancel="${esc(a.id)}">${ico("x")}Отменить</button></div>` : ""}${foot}</div>`;
}
/* the reason of a refusal — the nurse sees it */
function rejectSheet(title, hint, onSend, ph = "Например: остаток в кабинете есть") {
  sheet(`<h3>${esc(title)}</h3><p class="small muted">${esc(hint)}</p>
    <textarea class="inp" id="why" rows="3" maxlength="300" placeholder="${esc(ph)}"></textarea>
    <button class="btn mt10" id="rsend">${ico("x")}Отклонить</button><button class="btn ghost mt8" data-close>Отмена</button>`, (el, close) => {
    const t = $("#why", el);
    t.focus();
    $("#rsend", el).onclick = async () => {
      const answer = t.value.replace(/\s+/g, " ").trim();
      if (!answer) { toast("Напишите причину", true); return t.focus(); }
      $("#rsend", el).disabled = true;
      close(); await onSend(answer);
    };
  });
}
function bindDecisions(box = app) {
  const act = (sel, fn) => $$(sel, box).forEach((b) => (b.onclick = async () => { b.disabled = true; try { await fn(b); } catch (e) { toast(e.message, true); b.disabled = false; } }));
  act("[data-ok]", (b) => doOp({ kind: "decide", id: b.dataset.ok, action: "approve" }, "Согласование"));
  act("[data-cancel]", (b) => doOp({ kind: "approval_cancel", id: b.dataset.cancel }, "Отмена списания"));
  act("[data-pass]", (b) => doOp({ kind: "pass", id: b.dataset.pass }, "Передать директору"));                      // 3.30
  act("[data-recount]", (b) => doOp({ kind: "decide", id: b.dataset.recount, action: "recount" }, "Пересчитать"));   // 3.30: a shortage
  $$("[data-no]", box).forEach((b) => (b.onclick = () => {
    const p = (D.aps.find((x) => x.id === b.dataset.no) || {}).kind === "purchase";
    rejectSheet(p ? "Почему отклоняете закупку?" : "Почему отклоняете?", p ? "Автор закупки увидит причину." : "Медсестра увидит причину в своих списаниях.",
      (answer) => doOp({ kind: "decide", id: b.dataset.no, action: "reject", answer }, "Отказ").catch((e) => toast(e.message, true)),
      p ? "Например: дорого, есть поставщик дешевле" : undefined);
  }));
}

/* the home: who, the shift, the first task, «Ждут вашего решения», six tiles, «Все разделы» */
function viewManager() {
  const u = S.user || {}, mt = myTasks(), aps = waitAps(), rq = openRq();
  const ap = can("approve") ? aps : [], n = ap.length + rq.length;
  const more = (k, a, b, c) => (k ? `${k}&nbsp;${plural(k, a, b, c)}` : "");
  let dec;
  if (ap.length) {
    const rest = [more(ap.length - 1, "списание", "списания", "списаний"), more(rq.length, "заявка", "заявки", "заявок")].filter(Boolean);
    dec = decCard(ap[0], rest.length ? `<div class="dfoot"><a class="tkc-more" href="${ap.length > 1 ? "#/aps" : "#/mreq"}">Ещё ${rest.join(" и ")}${ico("chevr")}</a></div>` : "");
  } else if (rq.length) {
    const cabs = [...new Set(rq.map((r) => r.location_id || ""))].map(cabName);
    dec = `<a class="mrow" href="#/mreq"><span class="sq">${ico("inbox")}</span><span class="t"><b>${more(rq.length, "заявка", "заявки", "заявок")} медсестёр</b>
      <small>${cabs.slice(0, 3).join(", ")}${cabs.length > 3 ? ` и&nbsp;ещё&nbsp;${cabs.length - 3}` : ""}</small></span>${ico("chevr")}</a>`;
  } else dec = `<div class="mrow calm"><span class="sq ok">${ico("check")}</span><span class="t"><b>Всё решено</b><small>${can("approve") ? "Новых списаний и заявок нет" : "Новых заявок нет"}</small></span></div>`;
  const all = allSections();
  page("", `<div class="nhd"><a class="av" href="#/me" aria-label="Профиль">${esc(initials(greetName(u.name, true) || u.name))}</a>
      <div class="who2"><b>${esc(greetName(u.name) || u.name || "")}</b><small>${esc(u.role_title || "Склад")}</small></div>
      <span id="net" class="net" hidden></span>${bellHtml(mt)}</div><div id="down"></div>
    ${shiftCard()}${taskCardHtml(mt)}
    <div class="mlbl">Ждут вашего решения${n ? `<span class="badge">${n}</span>` : ""}</div>${dec}
    <div class="tgrid">
      ${tile("#/mreq", "", "inbox", "Заявки медсестёр", rq.length)}${tile("#/do/receive?new=1", "ok", "down", "Принять поставку")}
      ${tile("#/do/transfer?new=1", "info", "up", "Выдать в&nbsp;кабинет")}${tile("#/aps", "warn", "broken", "Списания на проверке", aps.length)}
      ${tile("#/stock?f=low", "", "low", "Заканчивается", low().length)}${tile("#/exp", "warn", "hour", "Сроки годности", expiring().length)}
    </div>
    <a class="mrow" href="#/all"><span class="sq mut">${ico("grid")}</span><span class="t"><b>Все разделы</b><small>${all.slice(0, 2).map((x) => x[1]).join(", ")} и&nbsp;ещё&nbsp;${all.length - 2}</small></span>${ico("chevr")}</a>
    ${updated()}`, { tab: "#/", bare: true });
  bindTop(mt);
  bindDecisions();
  S.tick = setInterval(() => refreshCard(), 30000);  // 3.29: the minutes of the card «Моя смена»
}

/* «Заявки медсестёр»: a card per cabinet — who, when, «Срочно»; what with its picture, how much is asked and how much the main stock
   has; one button gives everything there is (a transfer from the main stock to the cabinet against the cabinet's requests: the
   cloud counts it into each request and closes the ones given in full). Short of something — a warning and «Выдать K из N». */
function viewMreq() {
  if (!can("handle_requests")) return go("#/reqs");
  const tab = S.mreqTab || "wait", open = openRq(), td = today();
  const gave = D.reqs.filter((r) => ["done", "partial"].includes(r.status) && String(r.updated_at || "").slice(0, 10) === td);
  const PR = { critical: 2, urgent: 1 };
  const group = (list) => {
    const g = new Map();
    for (const r of list) { const k = r.location_id || ""; if (!g.has(k)) g.set(k, []); g.get(k).push(r); }
    return [...g].map(([loc, rs]) => ({ loc, rs: rs.sort((a, b) => String(a.created_at).localeCompare(String(b.created_at))) }))
      .sort((a, b) => Math.max(...b.rs.map((r) => PR[r.priority] || 0)) - Math.max(...a.rs.map((r) => PR[r.priority] || 0))
        || String(a.rs[0].created_at).localeCompare(String(b.rs[0].created_at)));
  };
  const head = (loc, rs, chip) => {
    const who = [...new Set(rs.map((r) => shortName(r.created_name || r.created_by)))];
    return `<div class="rh"><span class="sq info">${ico("door")}</span><div class="t"><b>${cabName(loc)}</b>
      <small>${who.slice(0, 2).join(", ")}${who.length > 2 ? " и&nbsp;др." : ""} · ${whenShort(rs[0].created_at).replace(/^сегодня&nbsp;/, "")}${rs.length > 1 ? ` · ${rs.length}&nbsp;${plural(rs.length, "заявка", "заявки", "заявок")}` : ""}</small></div>${chip}</div>`;
  };
  const item = (m, sub, q, cls = "") => `<div class="it${cls}"><span class="th">${matPic(m)}</span><div class="t"><b>${mname(m)}</b>${sub}</div><span class="q">${q}</span></div>`;
  let body = "";
  if (tab === "wait") {
    for (const { loc, rs } of group(open)) {
      const need = new Map();
      for (const r of rs) {
        const iss = parse(r.issued, {}) || {};
        for (const l of parse(r.lines, [])) {
          const left = q3(Math.max(0, Number(l.qty) - Number(iss[l.material_id] || 0)));
          if (left > 0) need.set(l.material_id, q3((need.get(l.material_id) || 0) + left));
        }
      }
      const ls = [...need].map(([mid, q]) => ({ m: D.mats.get(mid) || { id: mid, name: "?", unit: "" }, q, have: Math.max(0, at(mid, "")) }))
        .map((x) => ({ ...x, give: q3(Math.min(x.q, x.have)) }));
      const urgent = rs.some((r) => PR[r.priority]) ? `<span class="chip acc">${rs.some((r) => r.priority === "critical") ? "Критично" : "Срочно"}</span>` : "";
      const items = ls.map((x) => item(x.m, x.have >= x.q ? `<small>на складе ${qn(x.have, x.m.unit)}</small>` : x.have > 0 ? `<small class="low">на складе только ${qn(x.have, x.m.unit)}</small>`
        : `<small class="low">на складе нет</small>`, qn(x.q, x.m.unit), x.have > 0 ? "" : " none")).join("");
      const k = ls.filter((x) => x.give > 0).length, short = ls.filter((x) => x.give < x.q), ids = esc(rs.map((r) => r.id).join(","));
      const names = short.slice(0, 2).map((x) => `«${mname(x.m)}»`).join(", ") + (short.length > 2 ? ` и&nbsp;ещё&nbsp;${short.length - 2}` : "");
      let act;
      if (!loc) act = `<div class="warnline">${ico("info")}<span>Заявка на основной склад — материалы уже здесь. Примите её, и медсестра подойдёт за ними.</span></div>
        ${rs.some((r) => r.status === "new") ? `<button class="give" data-acc="${ids}">${ico("check")}Принять заявку</button>` : ""}`;
      else if (!ls.length) act = "";
      else if (!short.length) act = `<button class="give" data-give="${esc(loc)}" data-ids="${ids}">${ico("check")}Выдать всё · ${ls.length}&nbsp;${plural(ls.length, "позиция", "позиции", "позиций")}</button>`;
      else if (k) act = `<div class="warnline">${ico("alert")}<span>Не хватает: ${names} — выдадим, что есть, остальное останется в&nbsp;заявке</span></div>
        <button class="give" data-give="${esc(loc)}" data-ids="${ids}">${ico("check")}${k < ls.length ? `Выдать ${k} из ${ls.length}` : "Выдать, что есть"}</button>`;
      else act = `<div class="warnline">${ico("alert")}<span>На складе нет ничего из заявки — она подождёт поставку</span></div>`;
      body += `<div class="rq">${head(loc, rs, urgent)}<div class="its">${items || `<p class="small muted">Всё по заявке уже выдано</p>`}</div>${act}
        <button class="lnkbtn" data-rej="${ids}">Отклонить ${rs.length > 1 ? "заявки" : "заявку"}</button></div>`;
    }
    if (!open.length) body = `<div class="tk-none"><span class="sq ok">${ico("check")}</span><b>Все заявки выданы</b><span>Новая заявка медсестры появится здесь.</span></div>`;
  } else {
    for (const { loc, rs } of group(gave)) {
      const got = new Map();
      for (const r of rs) for (const [mid, q] of Object.entries(parse(r.issued, {}) || {})) got.set(mid, q3((got.get(mid) || 0) + Number(q || 0)));
      const part = rs.some((r) => r.status === "partial");
      body += `<div class="rq">${head(loc, rs, `<span class="chip ${part ? "warn" : "ok"}">${part ? "Частично" : "Выдано"}</span>`)}
        <div class="its">${[...got].filter(([, q]) => q > 0).map(([mid, q]) => { const m = D.mats.get(mid) || { id: mid, name: "?", unit: "" }; return item(m, "", qn(q, m.unit)); }).join("")}</div></div>`;
    }
    if (!gave.length) body = `<div class="tk-none"><span class="sq mut">${ico("inbox")}</span><b>Сегодня ещё ничего не выдано</b><span>Выданное по заявкам появится здесь.</span></div>`;
  }
  page("Заявки медсестёр", `<div class="seg2"><button data-t="wait" class="${tab === "wait" ? "on" : ""}">Ждут выдачи&nbsp;·&nbsp;${open.length}</button>
      <button data-t="done" class="${tab === "done" ? "on" : ""}">Выданы сегодня&nbsp;·&nbsp;${gave.length}</button></div>${body}
    <div class="mnote">${ico("info")}<span>Медсестра увидит выданное у себя в «Получить со склада».</span></div>`, { back: true });
  $$("[data-t]").forEach((b) => (b.onclick = () => { S.mreqTab = b.dataset.t; viewMreq(); }));
  $$("[data-give]").forEach((b) => (b.onclick = async () => {
    const loc = b.dataset.give, ids = b.dataset.ids.split(","), rs = open.filter((r) => ids.includes(r.id)), need = new Map();
    for (const r of rs) {
      const iss = parse(r.issued, {}) || {};
      for (const l of parse(r.lines, [])) need.set(l.material_id, q3((need.get(l.material_id) || 0) + Math.max(0, Number(l.qty) - Number(iss[l.material_id] || 0))));
    }
    const lines = [...need].map(([mid, q]) => ({ material_id: mid, qty: String(q3(Math.min(q, Math.max(0, at(mid, ""))))) })).filter((l) => Number(l.qty) > 0);
    if (!lines.length) return;
    b.disabled = true;
    try {
      const r = await doOp({ kind: "transfer", from_id: "", to_id: loc, lines, request_ids: ids,
        comment: `По ${rs.length > 1 ? "заявкам" : "заявке"} № ${rs.map((x) => x.number).filter(Boolean).join(", ")}` }, `Выдать: ${placeName(loc)}`);
      if (!r) b.disabled = false;
    } catch (e) { toast(e.message, true); b.disabled = false; }
  }));
  $$("[data-acc]").forEach((b) => (b.onclick = async () => {
    b.disabled = true;
    for (const id of b.dataset.acc.split(",")) {
      const r = open.find((x) => x.id === id);
      if (r && r.status === "new") await doOp({ kind: "request_accept", id }, "Заявка").catch((e) => toast(e.message, true));
    }
  }));
  $$("[data-rej]").forEach((b) => (b.onclick = () => rejectSheet("Почему отклоняете заявку?", "Медсестра увидит причину в своих заявках.", async (answer) => {
    for (const id of b.dataset.rej.split(",")) await doOp({ kind: "request_reject", id, answer }, "Заявка").catch((e) => toast(e.message, true));
  })));
}

/* «Все разделы»: what the home has no tile for; what the phone does not do yet is said, not hidden */
const NEWMAT = ["#/newmat", "Новый материал", "cam", "ok", "По фото упаковки — карточка в справочник"];  // 3.32
function allSections() {
  if (chief() || director()) {  // 3.30: what their home has no tile for
    const l = [["#/ctl", "Контроль менеджера", "tasks", "info", "Заявки, списания, остатки, сроки"]];
    if (director()) l.push(["#/places", "Остатки всех складов", "store", "mut", "Сколько на каждом складе"], ["#/cabs", "Кабинеты", "door", "info", "Расход и заявки по кабинетам"],
      ["#/invs", "Инвентаризация", "clip", "ok", "Последний пересчёт и недостачи"], ["#/norms", "Нормы расхода", "gauge", "mut", "Что берёт каждая услуга"]);
    else l.push(["#/reports", "Отчёты", "chart", "mut", "Расход, приход и списания за месяц"], ["#/budget", "Бюджет закупок", "wallet", "ok", "Сколько потрачено и осталось"]);
    l.push(["#/log", "Журнал операций", "clip", "mut", "Приход, выдача, расход, списание"], ["#/dec", "Ждут решения", "check", "warn", "Закупки, списания, недостачи"],
      ["#/mreq", "Заявки медсестёр", "inbox", "", "Выдать в кабинет"], ["#/stock", "Остатки", "box", "mut", "Все материалы и сколько их"]);
    if (can("equipment")) l.push(["#/eq", "Оборудование", "tool", "mut", "Карточки, ТО и ремонт"]);
    if (can("newmat")) l.push(NEWMAT);
    l.push(["#/me", "Профиль", "me", "mut", "ПИН-код, обновление, Wi-Fi клиники"]);
    return l;
  }
  const l = [["#/stock", "Остатки", "box", "mut", "Все материалы и сколько их"], ["#/do/transfer?new=1", "Перемещение", "swap", "info", "Между складом и кабинетами"]];
  if (can("newmat")) l.splice(1, 0, NEWMAT);
  if (can("use")) l.push(["#/do/writeoff?new=1", "Списать", "broken", "warn", "Брак, истёк срок, повреждено"], ["#/do/use?new=1", "Расход", "drop", "info", "Израсходовано в лечении"]);
  l.push(["#/reqs", "Все заявки", "inbox", "", "Новые, выданные, отклонённые"], ["#/log", "Журнал операций", "clip", "mut", "Приход, выдача, расход, списание"]);
  if (can("equipment")) l.push(["#/eq", "Оборудование", "tool", "mut", "Карточки, ТО и ремонт"]);
  l.push(["#/me", "Профиль", "me", "mut", "ПИН-код, обновление, Wi-Fi клиники"]);
  return l;
}
function viewAll() {
  page("Все разделы", `<div class="list">${allSections().map(([h, t, i, sq, s]) => `<a class="row tall" href="${h}"><span class="sq ${sq}">${ico(i)}</span>
      <span class="t"><b>${t}</b><small>${s}</small></span>${ico("chevr")}</a>`).join("")}</div>
    <div class="mnote">${ico("info")}<span>${chief() || director() ? "Аудит сотрудников, права доступа, порог и бюджет закупок, новые закупки и пересчёт — в программе на компьютере."
      : "Закупки и поставщики, инвентаризация и документы — пока в программе на компьютере."}</span></div>`, { back: true });
}
/* «Журнал операций»: the last moves of the stock; a transfer is one line (where from → where to), not two */
function viewLog() {
  const list = D.moves.filter((x) => !(x.kind === "transfer" && Number(x.qty) > 0)).slice(0, 100);
  page("Журнал операций", list.length ? `<div class="list">${list.map((x) => {
    const m = D.mats.get(x.material_id) || { name: "?", unit: "" }, doc = D.docs.get(x.doc_id) || {};
    const where = x.kind === "transfer" && doc.to_location_id !== undefined ? `${esc(placeName(x.location_id))} → ${esc(placeName(doc.to_location_id))}` : esc(placeName(x.location_id));
    return `<div class="row"><span class="t"><b>${MOVE[x.kind] || esc(x.kind)} · ${mname(m)}</b><small>${fmtDate((x.at || "").slice(0, 10))} ${esc((x.at || "").slice(11, 16))} · ${where} · ${esc(x.user_name || "")}</small></span>
      <span class="n ${x.qty > 0 ? "c-ok" : "c-ink2"}">${x.kind === "transfer" ? "" : x.qty > 0 ? "+" : ""}${qty(x.kind === "transfer" ? -x.qty : x.qty)}&nbsp;<small>${esc(m.unit || "")}</small></span></div>`;
  }).join("")}</div>` : empty("Операций ещё не было"), { back: true });
}

/* ------------------------------------------------------------------------------------------------ 3.30: the управляющий and the director */
/* The управляющий (stock_control: purchases and shortages up to the limit the director sets — stock_settings «purchase_limit»,
   30 000 ₽ by default — the write-offs, the stock, the tasks) and the director (stock_control_all: above the limit too). The home:
   the shift with «В клинике N из M» (the setting «staff_now» of the computer that keeps the timesheet: two numbers, no names),
   the first task (the director: the ones he set), «Ждут вашего решения», six tiles and «Все разделы». «Ждут решения» (#/dec):
   purchases, write-offs and shortages, each with its two buttons; one dearer than the limit is the director's — the управляющий
   passes it on («Передать директору»). The figures of the month are counted here from the stock; what only a computer knows
   (the doctors, the cost of the services, the norms) comes in the settings «boss:month» and «boss:norms», which the cloud gives
   to these two only. */
const myPerms = () => (S.user && S.user.perms) || [];
const director = () => myPerms().includes("stock_control_all");
const chief = () => myPerms().includes("stock_control") && !director();
const CTRL = new Set(["purchase", "shortage"]);
function setNum(k, d) {
  const s = String(D.set.get(k) ?? "").replace(/\s/g, "").replace(",", "."), v = Number(s);
  return s !== "" && Number.isFinite(v) && v >= 0 ? v : d;
}
const limit = () => setNum("purchase_limit", 30000);
const budget = () => setNum("purchase_budget", 0);
const overLimit = (a) => Number(a.total || 0) > limit() + 1e-9;
const mayDecide = (a) => (CTRL.has(a.kind) ? can("control_all") || (can("control") && !overLimit(a)) : can("approve"));
/** waiting: «purchase», «shortage» or «wo» (the write-offs and the consumptions to check), the oldest first */
const pend = (k) => D.aps.filter((a) => a.status === "pending" && (k === "wo" ? !CTRL.has(a.kind) : a.kind === k))
  .sort((a, b) => String(a.created_at).localeCompare(String(b.created_at)));
const MON_N = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"];
const MON_G = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"];
const MON_P = ["январе", "феврале", "марте", "апреле", "мае", "июне", "июле", "августе", "сентябре", "октябре", "ноябре", "декабре"];
const ym = () => today().slice(0, 7);
const mi = (m) => Number(String(m).slice(5, 7)) - 1;
const prevMonth = (m) => { const y = Number(m.slice(0, 4)), n = Number(m.slice(5, 7)); return n === 1 ? `${y - 1}-12` : `${y}-${String(n - 1).padStart(2, "0")}`; };
const dayMonth = (d) => (d ? `${Number(String(d).slice(8, 10))}&nbsp;${MON_G[mi(d)]}` : "");
const rub = (x) => nb(money(Math.round(Number(x) || 0)));  // «3 200 ₽» in one piece
/** «1,24 млн ₽», «186 тыс. ₽», «3 200 ₽» — the big figures */
function bigMoney(x) {
  const v = Math.abs(Number(x) || 0), s = Number(x) < 0 ? "−" : "", f = (n, d) => n.toLocaleString("ru-RU", { maximumFractionDigits: d });
  return v >= 1e6 ? `${s}${f(Math.round(v / 1e4) / 100, 2)}&nbsp;млн&nbsp;₽` : v >= 1e5 ? `${s}${f(Math.round(v / 1e3), 0)}&nbsp;тыс.&nbsp;₽` : rub(x);
}
const USE = new Set(["consume", "service", "visit"]);  // the treatment
const mprice = (x) => Number(x.price || 0) || Number((D.mats.get(x.material_id) || {}).price || 0);
/** a month («2026-12») up to a day of it: the treatment, the losses (write-offs and shortages) with their cases, the receipts */
function monthStats(m, upto) {
  const o = { use: 0, loss: 0, recv: 0, lossN: 0 }, cases = new Set();
  for (const x of D.moves) {
    const d = String(x.at || "").slice(0, 10), q = Number(x.qty || 0);
    if (d.slice(0, 7) !== m || (upto && Number(d.slice(8, 10)) > upto)) continue;
    if (USE.has(x.kind) && q < 0) o.use += -q * mprice(x);
    else if ((x.kind === "writeoff" || x.kind === "inventory") && q < 0) { o.loss += -q * mprice(x); cases.add(x.doc_id || x.uid || d + x.material_id); }
    else if (x.kind === "receipt" && q > 0) o.recv += q * mprice(x);
  }
  o.lossN = cases.size;
  return o;
}
const stockValue = () => [...D.mats.values()].reduce((s, m) => s + Math.max(0, total(m.id)) * Number(m.price || 0), 0);
const purchasesOf = (m) => D.aps.filter((a) => a.kind === "purchase" && a.status === "approved" && String(a.decided_at || a.created_at || "").slice(0, 7) === m);
const spent = (m) => purchasesOf(m).reduce((s, a) => s + Number(a.total || 0), 0);
/** a purchase the month's budget has no room for: what is left and what it lacks (null: fits, or no budget) */
function budgetShort(a) {
  const b = budget();
  if (!b) return null;
  const left = b - spent(ym()), lack = Number(a.total || 0) - left;
  return lack > 0.005 ? { left: Math.max(0, left), lack } : null;
}
const boss = (k) => parse(D.set.get(k), null);
/** «В клинике 9 из 11 человек» — today's two numbers of the timesheet's computer (nothing when it has not told them today) */
function staffNow() {
  const v = boss("staff_now"), of = Number(v && v.of) || 0;
  return v && v.date === today() && of > 0 ? `В&nbsp;клинике ${Number(v.in) || 0} из&nbsp;${of} ${plural(of, "человека", "человек", "человек")}` : "";
}
const nhdHtml = (u, mt, role) => `<div class="nhd"><a class="av" href="#/me" aria-label="Профиль">${esc(initials(greetName(u.name, true) || u.name))}</a>
    <div class="who2"><b>${esc(greetName(u.name) || u.name || "")}</b><small>${esc(u.role_title || role)}</small></div>
    <span id="net" class="net" hidden></span>${bellHtml(mt)}</div><div id="down"></div>`;
const calmHtml = (b, s) => `<div class="mrow calm"><span class="sq ok">${ico("check")}</span><span class="t"><b>${b}</b><small>${s}</small></span></div>`;
const allRow = (sub) => `<a class="mrow" href="#/all"><span class="sq mut">${ico("grid")}</span><span class="t"><b>Все разделы</b><small>${sub}</small></span>${ico("chevr")}</a>`;
const cnt = (k, one, a, b, c) => (k === 1 ? one : `${k}&nbsp;${plural(k, a, b, c)}`);
/** «Ещё закупка и недостача», «Ещё 2 закупки и списание» — what is behind the first card */
function moreText(list) {
  const k = (x) => list.filter((a) => (x === "wo" ? !CTRL.has(a.kind) : a.kind === x)).length;
  const parts = [cnt(k("purchase"), "закупка", "закупка", "закупки", "закупок"), cnt(k("wo"), "списание", "списание", "списания", "списаний"),
    cnt(k("shortage"), "недостача", "недостача", "недостачи", "недостач")].filter((x, i) => [k("purchase"), k("wo"), k("shortage")][i]);
  return parts.length ? "Ещё " + (parts.length > 1 ? parts.slice(0, -1).join(", ") + " и " + parts.slice(-1) : parts[0]) : "";
}

/* a purchase or a shortage in full: who and when (or who passed it on), what, the sum; the buttons of who may decide it — over the
   limit the управляющий sees «Дороже 30 000 ₽ — решает директор» and «Передать директору» */
/* «Стоматорг», but ООО «Дентал Снаб» as it is: a name with its own quotes gets no second pair */
const quoted = (s) => (/[«"„“]/.test(s) ? esc(s) : `«${esc(s)}»`);
function ctrlCard(a, foot = "") {
  const f = parse(a.payload, {}), ls = Array.isArray(f.lines) ? f.lines : [], ov = overLimit(a), mine = director() && ov;
  const passed = f.passed && f.passed.at ? `Передано: ${shortName(f.passed.name || f.passed.by)} · ${whenShort(f.passed.at)}` : "";
  let head, what, why, by, warn = "", btns = "";
  if (a.kind === "purchase") {
    const sup = f.supplier_name || (D.sups.get(f.supplier_id) || {}).name || "", short = budgetShort(a);
    head = mine ? (short ? "Закупка сверх бюджета" : "Закупка дороже порога") : `Закупка${sup ? ` · ${quoted(sup)}` : ""}`;
    what = mine && sup ? `${quoted(sup)} — ${rub(a.total)}` : `${rub(a.total)} · ${ls.length}&nbsp;${plural(ls.length, "позиция", "позиции", "позиций")}`;
    why = esc(a.summary || "");
    by = passed || `${shortName(a.created_name || a.created_by)} · ${whenShort(a.created_at)}`;
    if (director() && short) warn = `В&nbsp;бюджете ${MON_G[mi(today())]} осталось ${rub(short.left)} — не&nbsp;хватает ${rub(short.lack)}`;
  } else {
    const l0 = ls[0], m0 = l0 && D.mats.get(l0.material_id);
    head = `Недостача · ${cabName(a.location_id)}`;
    what = m0 ? `${mname(m0)} — ${qn(l0.qty, m0.unit)}${ls.length > 1 ? ` и&nbsp;ещё&nbsp;${ls.length - 1}` : ""}` : esc(a.summary || "—");
    why = `На сумму ${rub(a.total)}`;
    by = passed || `Инвентаризация ${dayMonth(f.date || a.created_at)} · ${shortName(a.created_name || a.created_by)}`;
  }
  if (!director() && ov) {
    warn = `Дороже ${rub(limit())} — решает директор`;
    btns = f.passed ? `<div class="passed">${ico("check")}<span>Передано директору${f.passed.at ? " · " + whenShort(f.passed.at) : ""}</span></div>`
      : can("control") ? `<button class="pass" data-pass="${esc(a.id)}">${ico("fwd")}Передать директору</button>` : "";
  } else if (mayDecide(a)) {
    btns = a.kind === "purchase"
      ? `<div class="yn"><button class="yes" data-ok="${esc(a.id)}">${ico("check")}Согласовать</button><button class="no" data-no="${esc(a.id)}">${ico("x")}Отклонить</button></div>`
      : `<div class="yn"><button class="yes" data-ok="${esc(a.id)}">${ico("check")}Утвердить</button><button class="no n" data-recount="${esc(a.id)}">${ico("undo")}Пересчитать</button></div>`;
  }
  return `<div class="dec"><div class="dwho"><span class="sq${a.kind === "shortage" ? " warn" : ""}">${ico(a.kind === "purchase" ? "cart" : "minusc")}</span>
      <div class="t"><b>${head}</b><small>${by}</small></div></div>
    <b class="dwhat">${what}</b>${why ? `<span class="dwhy">${why}</span>` : ""}
    ${warn ? `<div class="warnline">${ico("alert")}<span>${warn}</span></div>` : ""}${btns}${foot}</div>`;
}
const anyCard = (a, foot = "") => (CTRL.has(a.kind) ? ctrlCard(a, foot) : decCard(a, foot));
const footHtml = (rest) => { const t = moreText(rest); return t ? `<div class="dfoot"><a class="tkc-more" href="#/dec">${t}${ico("chevr")}</a></div>` : ""; };

/* the управляющий's home (the design «Плитки и решения»): three numbers of what waits, the first purchase with its buttons, six tiles */
function viewChief() {
  const u = S.user || {}, mt = myTasks(), P = pend("purchase"), W = pend("wo"), N = pend("shortage"), n = P.length + W.length + N.length;
  const first = P.find(mayDecide) || P[0] || W[0] || N[0], sn = staffNow();
  const cn = (k, label, g) => `<a class="cn${k ? " hot" : ""}" href="#/dec?g=${g}"><b>${k}</b><small>${label}</small></a>`;
  page("", `${nhdHtml(u, mt, "Управляющий")}${shiftCard()}${sn ? `<p class="inclinic">${ico("user")}<span>${sn}</span></p>` : ""}${taskCardHtml(mt)}
    <div class="mlbl">Ждут вашего решения${n ? `<span class="badge">${n}</span>` : ""}</div>
    <div class="cnts">${cn(P.length, "Закупки", "p")}${cn(W.length, "Списания", "w")}${cn(N.length, "Недостачи", "n")}</div>
    ${first ? anyCard(first) : calmHtml("Всё решено", "Новых закупок, списаний и недостач нет")}
    <div class="tgrid">
      ${tile("#/places", "mut", "store", "Остатки всех складов")}${tile("#/cabs", "info", "door", "Кабинеты")}
      ${tile("#/exp", "warn", "hour", "Сроки годности", expiring().length)}${tile("#/invs", "ok", "clip", "Инвентаризация")}
      ${tile("#/norms", "mut", "gauge", "Нормы расхода")}${canAssign() ? tile("#/tasks/add", "", "pen", "Поставить задачу") : tile("#/log", "mut", "clip", "Журнал операций")}
    </div>
    ${allRow("Контроль менеджера, отчёты, журнал")}${updated()}`, { tab: "#/", bare: true });
  bindTop(mt);
  bindDecisions();
  S.tick = setInterval(() => refreshCard(), 30000);  // the minutes of the card «Моя смена»
}

/* the tasks the director set (to others), the late first — «Ваши поручения» in place of his own task */
function setTasks() {
  const me = myLogin();
  return (D.tasks || []).filter((t) => t.status === "open" && String(t.created_by || "").toLowerCase() === me && String(t.assignee || "").toLowerCase() !== me)
    .map((t) => ({ ...t, st: dueState(t.due) }))
    .sort((a, b) => ORDER[a.st] - ORDER[b.st] || String(a.due || "9").localeCompare(String(b.due || "9")) || String(a.created_at).localeCompare(String(b.created_at)));
}
const lateText = (due) => { const d = String(due).slice(0, 10), n = days(d); return n === 0 ? `срок был сегодня${due.length > 10 ? " в " + due.slice(11, 16) : ""}` : n === -1 ? "срок был вчера" : dueLabel(due); };
function ordersHtml(set) {
  const t0 = set[0], add = canAssign() ? `<a class="tkc-done" href="#/tasks/add">${ico("plus")}Поставить задачу</a>` : "";
  if (!t0) return `<div class="tkc"><div class="tkc-from">${ico("tasks")}<span>Ваши поручения</span></div><b class="tkc-t">Поручений в&nbsp;работе нет</b><div class="tkc-acts">${add}</div></div>`;
  const late = t0.st === "late";
  return `<div class="tkc"><div class="tkc-from">${ico("tasks")}<span>Ваши поручения · ${set.length}&nbsp;в&nbsp;работе</span></div>
    <b class="tkc-t tkc-t2">${esc(t0.title)}</b><div class="tkc-due${late ? " late" : ""}">${ico("clock")}<span>${shortName(t0.assignee_name || t0.assignee)} · ${nbsp(late ? lateText(t0.due) : dueLabel(t0.due))}</span></div>
    <div class="tkc-acts">${add}${set.length > 1 ? `<a class="tkc-more" href="#/tasks">Ещё ${set.length - 1}${ico("chevr")}</a>` : ""}</div></div>`;
}

/* the director's home (the design «Сводка и плитки»): his orders, three figures of the month, the first decision, six tiles */
function viewDirector() {
  const u = S.user || {}, mt = myTasks(), set = setTasks(), m = ym(), sn = staffNow();
  const c = [...pend("purchase"), ...pend("shortage")], list = [...c.filter(overLimit), ...c.filter((a) => !overLimit(a)), ...pend("wo")];
  let sum = "";
  if (can("money")) {
    const st = monthStats(m), pv = monthStats(prevMonth(m), Number(today().slice(8, 10)));
    const ch = pv.use > 0 ? Math.round(((st.use - pv.use) * 100) / pv.use) : 0;
    sum = `<div class="mlbl">Сводка за ${MON_N[mi(m)]}</div><div class="sum">
      <a class="sr" href="#/places"><span class="sq mut">${ico("store")}</span><span class="t"><b>Стоимость запасов</b><small>на&nbsp;всех складах</small></span><span class="v"><b>${bigMoney(stockValue())}</b></span></a>
      <a class="sr" href="#/reports"><span class="sq info">${ico("drop")}</span><span class="t"><b>Расход за месяц</b><small>материалы на&nbsp;лечение</small></span>
        <span class="v"><b>${bigMoney(st.use)}</b>${ch ? `<small class="${ch < 0 ? "down" : "up"}">на&nbsp;${Math.abs(ch)}&nbsp;% ${ch < 0 ? "меньше" : "больше"}</small>` : ""}</span></a>
      <a class="sr" href="#/losses"><span class="sq warn">${ico("minusc")}</span><span class="t"><b>Недостачи и потери</b><small>${st.lossN ? `${st.lossN} ${plural(st.lossN, "случай", "случая", "случаев")}` : "не было"}</small></span><span class="v"><b>${bigMoney(st.loss)}</b></span></a>
    </div>`;
  }
  page("", `${nhdHtml(u, mt, "Директор")}${shiftCard()}${sn ? `<p class="inclinic">${ico("user")}<span>${sn}</span></p>` : ""}${!set.length && mt.length ? taskCardHtml(mt) : ordersHtml(set)}${sum}
    <div class="mlbl">Ждут вашего решения${list.length ? `<span class="badge">${list.length}</span>` : ""}</div>
    ${list.length ? anyCard(list[0], footHtml(list.slice(1))) : calmHtml("Всё решено", "Новых закупок, недостач и списаний нет")}
    <div class="tgrid">
      ${can("money") ? tile("#/fin", "", "rub", "Финансовая сводка") : tile("#/places", "", "store", "Остатки всех складов")}${tile("#/budget", "ok", "wallet", "Бюджет закупок")}
      ${tile("#/bydoc", "info", "docu", "Расход по&nbsp;врачам")}${tile("#/losses", "warn", "minusc", "Недостачи и&nbsp;потери")}
      ${tile("#/cost", "mut", "tooth", "Себестоимость лечения")}${tile("#/reports", "mut", "chart", "Отчёты")}
    </div>
    ${allRow("Контроль менеджера, склады, кабинеты")}${updated()}`, { tab: "#/", bare: true });
  bindTop(mt);
  bindDecisions();
  S.tick = setInterval(() => refreshCard(), 30000);  // the minutes of the card «Моя смена»
}

/* «Ждут решения»: the управляющий's by kind (Закупки, Списания, Недостачи); the director's — what only he decides, then the rest */
function viewDec(qs) {
  const P = pend("purchase"), W = pend("wo"), N = pend("shortage"), c = [...P, ...N];
  const groups = director() ? [["Только вы решаете", c.filter(overLimit), "o"], ["Может решить и управляющий", [...c.filter((a) => !overLimit(a)), ...W], "r"]]
    : [["Закупки", P, "p"], ["Списания", W, "w", "#/aps"], ["Недостачи", N, "n"]];
  const body = groups.filter((g) => g[1].length).map(([t, l, id, all]) => `<div class="mlbl" id="g-${id}">${t}<span class="badge">${l.length}</span>${all ? `<a class="mall" href="${all}">Все</a>` : ""}</div>
    <div class="decs">${l.map((a) => anyCard(a)).join("")}</div>`).join("");
  const wk = new Date(Date.now() - 7 * DAY).toISOString().slice(0, 10);
  const done = D.aps.filter((a) => CTRL.has(a.kind) && a.status !== "pending" && String(a.decided_at || a.updated_at || "") >= wk)
    .sort((a, b) => String(b.decided_at || b.updated_at).localeCompare(String(a.decided_at || a.updated_at))).slice(0, 10);
  page("Ждут решения", `${body || `<div class="tk-none"><span class="sq ok">${ico("check")}</span><b>Ничего не ждёт решения</b><span>Новая закупка, списание или недостача появится здесь.</span></div>`}
    ${done.length ? `<div class="sec">Решено за неделю</div><div class="list">${done.map((a) => `<div class="ev"><b>${esc(a.summary || "—")}</b> ${chip(AP_ST, a.status)}
      <small>${a.kind === "purchase" ? "Закупка" : "Недостача"} · ${rub(a.total)} · ${shortName(a.decided_name)} · ${when(a.decided_at || a.updated_at)}</small>
      ${a.answer ? `<small>Ответ: ${esc(a.answer)}</small>` : ""}</div>`).join("")}</div>` : ""}
    <div class="mnote">${ico("info")}<span>Закупку и недостачу дороже ${rub(limit())} решает директор. Порог и бюджет закупок он задаёт в программе: «Склад» → «Закупки».</span></div>`, { back: true });
  bindDecisions();
  const g = qs && qs.get("g"), el = g && document.getElementById("g-" + g);
  if (el) el.scrollIntoView();
}

/* «Остатки всех складов»: each place — how many materials and (with the right to see money) what they cost */
function viewPlaces() {
  const rows = places().map((p) => {
    const ms = [...D.mats.values()].filter((m) => at(m.id, p.id) > 0), v = ms.reduce((s, m) => s + at(m.id, p.id) * Number(m.price || 0), 0);
    return `<a class="row tall" href="#/stock?loc=${encodeURIComponent(p.id)}"><span class="sq ${p.id ? "info" : "mut"}">${ico(p.id ? "door" : "store")}</span>
      <span class="t"><b>${esc(p.name)}</b><small>${ms.length}&nbsp;${plural(ms.length, "материал", "материала", "материалов")}${can("money") ? " · " + rub(v) : ""}</small></span>${ico("chevr")}</a>`;
  });
  const lw = low().length;
  page("Остатки всех складов", `${can("money") ? `<div class="kpi1"><span>Всего на складах</span><b>${bigMoney(stockValue())}</b></div>` : ""}
    <div class="list">${rows.join("")}</div>
    ${lw ? `<a class="mrow" href="#/stock?f=low"><span class="sq warn">${ico("low")}</span><span class="t"><b>Ниже минимума</b><small>${lw}&nbsp;${plural(lw, "материал", "материала", "материалов")} — пора заказывать</small></span>${ico("chevr")}</a>` : ""}`, { back: true });
}

/* «Кабинеты»: each cabinet — the doctor now, the treatment of the month, the requests and the write-offs waiting */
function viewCabs() {
  const cabs = cabinets(), m = ym(), use = new Map(), ops = new Map();
  if (!cabs.length) return page("Кабинеты", empty("Кабинетов нет", "Кабинеты задают в программе: «Склад» → «Места хранения»."), { back: true });
  for (const x of D.moves) {
    if (!USE.has(x.kind) || Number(x.qty) >= 0 || String(x.at || "").slice(0, 7) !== m) continue;
    const l = x.location_id || "";
    use.set(l, (use.get(l) || 0) + -x.qty * mprice(x));
    ops.set(l, (ops.get(l) || 0) + 1);
  }
  const rq = openRq(), wo = pend("wo");
  page("Кабинеты", `<div class="list">${cabs.map((p) => {
    const dn = doctorNow(p.id)[0] || "", r = rq.filter((x) => (x.location_id || "") === p.id).length, w = wo.filter((x) => (x.location_id || "") === p.id).length;
    const u = can("money") ? `расход в&nbsp;${MON_P[mi(m)]} ${rub(use.get(p.id) || 0)}` : `${ops.get(p.id) || 0}&nbsp;${plural(ops.get(p.id) || 0, "расход", "расхода", "расходов")} в&nbsp;${MON_P[mi(m)]}`;
    const flags = [r ? `${r}&nbsp;${plural(r, "заявка", "заявки", "заявок")}` : "", w ? `${w}&nbsp;на&nbsp;проверке` : ""].filter(Boolean).join(", ");
    return `<a class="row tall" href="#/stock?loc=${encodeURIComponent(p.id)}"><span class="sq info">${ico("door")}</span><span class="t"><b>${esc(p.name)}</b>
      <small>${[dn, u].filter(Boolean).join(" · ")}</small>${flags ? `<small class="c-warn">${flags}</small>` : ""}</span>${ico("chevr")}</a>`;
  }).join("")}</div>`, { back: true });
}

/* «Инвентаризация»: the shortages waiting, the last count of each place */
function viewInvs() {
  const N = pend("shortage"), last = new Map();
  for (const d of D.docs.values()) if (d.kind === "inventory" && String(d.date || "") >= String((last.get(d.location_id || "") || {}).date || "")) last.set(d.location_id || "", d);
  page("Инвентаризация", `${N.length ? `<div class="mlbl">Недостачи ждут решения<span class="badge">${N.length}</span></div><div class="decs">${N.map((a) => ctrlCard(a)).join("")}</div>` : ""}
    <div class="mlbl">Последний пересчёт</div><div class="list">${places().map((p) => { const d = last.get(p.id);
      return `<div class="row"><span class="sq ${d ? "ok" : "mut"}">${ico("clip")}</span><span class="t"><b>${esc(p.name)}</b><small>${d ? `${fmtDate(d.date)} · ${esc(d.user_name || "")}` : "Ещё не пересчитывали"}</small></span></div>`; }).join("")}</div>
    <div class="mnote">${ico("info")}<span>Пересчитывают в программе на компьютере: «Склад» → «Инвентаризация». Недостачу утверждает управляющий, дороже ${rub(limit())} — директор.</span></div>`, { back: true });
  bindDecisions();
}

/* «Нормы расхода»: what a service takes, from the computer (the setting «boss:norms»); the services made this month first */
function viewNorms() {
  const b = boss("boss:norms"), list = b && Array.isArray(b.services) ? b.services : null;
  if (!list) return page("Нормы расхода", `${empty("Нормы ещё не пришли с компьютера клиники", `Они придут, когда компьютер клиники обновится до версии ${doctor() ? "3.31" : "3.30"}.`)}`, { back: true });
  page("Нормы расхода", `${b.without ? `<div class="warnline">${ico("alert")}<span>У&nbsp;${b.without}&nbsp;${plural(b.without, "услуги", "услуг", "услуг")} нет норм — материалы по ним не списываются</span></div>` : ""}
    <div class="list">${list.map((s) => `<details class="more nrm"><summary><span class="t"><b>${esc(s.title)}</b><small>${s.lines.length}&nbsp;${plural(s.lines.length, "материал", "материала", "материалов")}${s.made ? ` · в&nbsp;${MON_P[mi(ym())]} ${qn(s.made, "раз")}` : ""}${can("money") && s.cost ? " · " + rub(s.cost) : ""}</small></span></summary>
      ${s.lines.map((l) => `<div class="nl"><span>${esc(l.name)}</span><b>${qn(l.qty, l.unit)}</b></div>`).join("")}</details>`).join("")}</div>
    <div class="mnote">${ico("info")}<span>Нормы меняют в программе: «Склад» → «Нормы списания». Обновлено ${esc(when(b.at || ""))}.</span></div>`, { back: true });
}

/* ------------------------------------------------------------------------------------------------ 3.31: the doctor */
/* The doctor (a position with «medcard_edit» and the right «stock_request», none of the stock's own work): the home of big
   tiles as the nurse's (the design «Д», variant 1 «Крупные плитки») — all on one screen; the card «Моя смена» says his hours
   of today (the setting «doc_hours»: his own by his login from a 3.31 computer, by the short name before) and the nurse of his
   cabinet (the setting «cab_now»: the staff's names only); «Заказать материалы» — the cabinet's frequent materials with
   «−» / «+» in the row and one «Отправить заявку»; «Мои заявки» by date. He sees no prices: the money is «accounting». */
const doctor = () => myPerms().includes("medcard_edit") && can("request") && !can("direct") && !nurse() && !manager() && !chief() && !director();
const fioKey = (s) => String(s || "").toLowerCase().replace(/ё/g, "е").replace(/[^a-zа-я]/g, "");
/** «Иванов Андрей Петрович» → «Иванов А. П.» (as stock_cloud.short_name) */
const fioShort = (n) => { const w = String(n || "").trim().split(/\s+/).filter(Boolean); return w.length < 2 ? w[0] || "" : `${w[0]} ${w.slice(1, 3).map((x) => x[0].toUpperCase() + ".").join(" ")}`; };
/** his own hours of a day from «doc_hours», the earliest first */
function myHours(day = today()) {
  const h = parse(D.set.get("doc_hours"), {}) || {}, me = myLogin(), fk = fioKey(fioShort((S.user || {}).name));
  return (((h.days || {})[day]) || []).filter((x) => (x.login ? String(x.login).toLowerCase() === me : fk && fioKey(x.doctor) === fk))
    .sort((a, b) => String(a.from).localeCompare(String(b.from)));
}
/** «На приёме до 15:00» (the hours that go on one after another as one), «Приём с 14:00», «Приёмы на сегодня закончились»; "" — no hours */
function docHoursLine() {
  const l = myHours(), hm = hmNow(), now = l.find((x) => x.from <= hm && hm < x.to), next = l.find((x) => x.from > hm);
  if (now) { let to = now.to; for (const x of l) if (x.from <= to && x.to > to) to = x.to; return `На&nbsp;приёме до&nbsp;${nb(to)}`; }
  if (next) return `Приём с&nbsp;${nb(next.from)}`;
  return l.length ? "Приёмы на&nbsp;сегодня закончились" : "";
}
/** «Медсестра: Ирина С.» — who started the shift in his cabinet today and has not left (the setting «cab_now»), not he himself */
function cabMates(c) {
  const v = boss("cab_now"), me = myLogin();
  const l = v && v.date === today() && c ? ((v.locs || {})[c] || []).filter((x) => String(x.login || "").toLowerCase() !== me) : [];
  if (!l.length) return "";
  return `${esc(l[0].title || "В кабинете")}: ${l.slice(0, 2).map((x) => shortName(x.name)).join(", ")}${l.length > 2 ? ` и&nbsp;ещё&nbsp;${l.length - 2}` : ""}`;
}
/* the card on the doctor's home while the shift goes: one green line as the design — his hours, the nurse, «Ухожу» */
function docShiftCard(s) {
  const c = cab(), hrs = docHoursLine(), mates = cabMates(c);
  const t = hrs || `На&nbsp;работе с&nbsp;${hmOf(s.came)}`;
  const sub = [mates, hrs ? `с&nbsp;${hmOf(s.came)} · ${dur(s.worked / 60)}` : dur(s.worked / 60)].filter(Boolean)[0];
  return `<div class="ms-card dsh" id="msCard"><a class="hd" href="#/shift"><span class="dot"></span><span class="t"><b>${t}</b><small>${sub}</small></span></a>
    <button class="b-soft" id="msEnd">Ухожу</button></div>`;
}
function viewDoctor() {
  const u = S.user || {}, c = cab(), mt = myTasks();
  const open = D.reqs.filter((r) => mine(r) && ["new", "accepted", "partial"].includes(r.status)).length;
  page("", `<div class="nhd"><a class="av" href="#/me" aria-label="Профиль">${esc(initials(greetName(u.name, true) || u.name))}</a>
      <button class="who2" id="cab"><b>${esc(greetName(u.name) || u.name || "")}</b><small><span>${esc(u.role_title || "Врач")} · ${c === null ? "выберите кабинет" : esc(placeName(c))}</span>${cabinets().length ? ico("chevr") : ""}</small></button>
      <span id="net" class="net" hidden></span>${bellHtml(mt)}</div><div id="down"></div>
    ${shiftCard()}${taskCardHtml(mt).replace('class="tkc"', 'class="tkc two"')}
    <div class="tgrid">
      ${tile("#/order", "", "cart", "Заказать материалы")}${tile("#/use", "info", "drop", "Записать расход")}
      ${tile("#/myreqs", "ok", "inbox", "Мои заявки", open)}${tile("#/norms", "mut", "gauge", "Нормы расхода")}
      ${tile("#/n/cabinet", "mut", "box", "Материалы кабинета")}${tile("#/n/writeoff", "warn", "broken", "Испорчено или просрочено")}
    </div>
    ${updated()}`, { tab: "#/", bare: true });
  if (cabinets().length) $("#cab").onclick = () => chooseCab();
  bindTop(mt);  // the doctor's marks carry no cabinet (as the manager's): his cabinet comes from his hours
  S.tick = setInterval(() => refreshCard(), 30000);
}

/* «Заказать материалы»: where (his cabinet), search and the scanner, «Часто заказываете» — what he ordered in 120 days, then what
   the cabinet uses, then what lies there; each row with its picture and what the cabinet has («мало» in red: less than a week of
   its use), «−» / «+» or «Добавить»; one button sends the request to the stock (a row of stock_requests, as the nurse's form). */
const weekUse = (mid, c) => {
  const since = new Date(Date.now() - 28 * DAY).toISOString().slice(0, 10);
  return q3(D.moves.filter((x) => x.material_id === mid && (x.location_id || "") === (c || "") && Number(x.qty) < 0 && String(x.at || "") >= since)
    .reduce((s, x) => s - Number(x.qty), 0) / 4);
};
function cabLeft(m, c) {
  const h = at(m.id, c);
  if (h <= 0) return ["в кабинете нет", "low"];
  return h < Math.max(1, weekUse(m.id, c)) ? [`мало: ${qn(h, m.unit)}`, "low"] : [`есть ${qn(h, m.unit)}`, ""];
}
function orderFrequent(c) {
  const since = new Date(Date.now() - 120 * DAY).toISOString().slice(0, 10), n = new Map(), put = (id, k) => n.set(id, (n.get(id) || 0) + k);
  for (const r of D.reqs) if (mine(r) && String(r.created_at || "") >= since && r.status !== "draft") for (const l of parse(r.lines, [])) put(l.material_id, 3);
  const use = new Date(Date.now() - 60 * DAY).toISOString().slice(0, 10);
  for (const x of D.moves) if ((x.location_id || "") === (c || "") && Number(x.qty) < 0 && String(x.at || "") >= use) put(x.material_id, 1);
  const out = [...n].sort((a, b) => b[1] - a[1]).map(([id]) => D.mats.get(id)).filter((m) => m && Number(m.active ?? 1));
  for (const m of activeMats()) if (out.length < 8 && at(m.id, c) > 0 && !out.includes(m)) out.push(m);
  return out.slice(0, 8);
}
function viewOrder(qs) {
  if (!can("request")) return page("Нет доступа", empty("У вашей должности нет на это права"), { back: true });
  const c = cab();
  if (c === null) { page("Заказать материалы", empty("Выберите кабинет", "Заявка уходит на склад для вашего кабинета."), { back: true }); return chooseCab(() => viewOrder(qs)); }
  const O = (S.order = S.order || { q: new Map() });
  const m0 = qs.get("m");
  if (m0 && D.mats.has(m0)) { O.q.set(m0, (O.q.get(m0) || 0) + 1); history.replaceState(null, "", "#/order"); }
  const row = (m) => {
    const n = O.q.get(m.id) || 0, [left, cls] = cabLeft(m, c);
    return `<div class="orow${n ? " on" : ""}"><span class="th">${matPic(m)}</span><b class="nm">${mname(m)}</b><small class="${cls}">${left}</small>
      ${n ? `<span class="ostep"><button data-dec="${esc(m.id)}" aria-label="Меньше">${ico("minus")}</button><b>${n}</b><button class="plus" data-inc="${esc(m.id)}" aria-label="Больше">${ico("plus")}</button></span>`
      : `<button class="oadd" data-inc="${esc(m.id)}"><span>${ico("plus")}Добавить</span></button>`}</div>`;
  };
  page("", `${shTop("Заказать материалы", "")}
    <button class="where" id="where"><span>Куда:</span><b>${esc(placeName(c))}</b>${cabinets().length ? ico("chevr") : ""}</button>
    <div class="srch mt10"><input id="oq" class="inp" type="search" placeholder="Найти материал" value="${esc(S.oterm || "")}"><button class="sc" id="osc" aria-label="Сканировать">${ico("scan")}</button></div>
    <div id="ol"></div>
    <button class="bottombtn" id="osend"></button>`, { bare: true, notabs: true, flow: true });
  const draw = () => {
    const t = (S.oterm || "").toLowerCase().trim(), fr = orderFrequent(c);
    const extra = [...O.q.keys()].map((id) => D.mats.get(id)).filter((m) => m && !fr.includes(m));  // added from the search or the scanner
    let html;
    if (t) {
      const l = activeMats().filter((x) => [x.name, x.code, x.barcode, x.number].some((v) => String(v || "").toLowerCase().includes(t))).slice(0, 40);
      html = l.length ? `<div class="olbl"><span>Найдено</span><span>в кабинете</span></div>${l.map(row).join("")}` : empty("Ничего не найдено", "Проверьте название или отсканируйте упаковку.");
    } else {
      html = (extra.length ? `<div class="olbl"><span>В заявке</span><span>в кабинете</span></div>${extra.map(row).join("")}` : "")
        + (fr.length ? `<div class="olbl"><span>Часто заказываете</span><span>в кабинете</span></div>${fr.map(row).join("")}`
          : extra.length ? "" : empty("Найдите материал", "По названию или отсканируйте упаковку — он появится здесь."));
    }
    $("#ol").innerHTML = html;
    const k = [...O.q.values()].filter((x) => x > 0).length, b = $("#osend");
    b.disabled = !k;
    b.innerHTML = `${ico("send")}${k ? `Отправить заявку · ${k}&nbsp;${plural(k, "позиция", "позиции", "позиций")}` : "Отправить заявку"}`;
    $$("[data-inc]").forEach((x) => (x.onclick = () => { O.q.set(x.dataset.inc, (O.q.get(x.dataset.inc) || 0) + 1); draw(); }));
    $$("[data-dec]").forEach((x) => (x.onclick = () => { const v = (O.q.get(x.dataset.dec) || 0) - 1; if (v > 0) O.q.set(x.dataset.dec, v); else O.q.delete(x.dataset.dec); draw(); }));
  };
  draw();
  if (cabinets().length) $("#where").onclick = () => chooseCab(() => viewOrder(new URLSearchParams()));
  const q = $("#oq");
  q.oninput = () => { S.oterm = q.value; draw(); };
  $("#osc").onclick = () => sheet(`<h3>Наведите камеру на упаковку</h3>${camHtml()}<button class="btn ghost" data-close>Отмена</button>`, (el, close) =>
    bindCam(el, (code) => {
      const r = resolve(code);
      if (!r || r.t !== "m") return toast(`Код ${code} не найден среди материалов`, true);
      close(); O.q.set(r.id, (O.q.get(r.id) || 0) + 1); S.oterm = ""; q.value = ""; draw();
      toast(`Добавлено: ${(D.mats.get(r.id) || {}).name || ""}`);
    }));
  $("#osend").onclick = async () => {
    const b = $("#osend"), lines = [...O.q].filter(([, n]) => n > 0).map(([material_id, n]) => ({ material_id, qty: String(n) }));
    if (!lines.length) return;
    b.disabled = true; b.textContent = "Отправляю…";
    try {
      const r = await doOp({ kind: "request", lines, location_id: c, priority: "normal", need_date: "", comment: "" }, "Заявка на склад");
      if (r) { S.order = null; S.oterm = ""; location.replace("#/myreqs"); }
    } catch (e) { toast(e.message, true); draw(); }
  };
}

/* «Мои заявки»: his requests, the newest first — the date, the cabinet and how many lines, where it is now; opened: what with
   its picture and how much was given; a new one can be cancelled, a refused one says why */
const MYRQ = { new: ["Ждёт склада", "warn", "clock"], accepted: ["Принята складом", "acc", "inbox"], partial: ["Выдано частично", "warn", "truck"],
  done: ["Выдано в кабинет", "ok", "check"], rejected: ["Отклонена", "bad", "x"], cancelled: ["Отменена", "", "x"], draft: ["Черновик", "", "pen"] };
function viewMyReqs() {
  const my = D.reqs.filter((r) => mine(r) && r.status !== "draft").slice(0, 40);
  const card = (r) => {
    const rl = parse(r.lines, []), iss = parse(r.issued, {}) || {}, [st, cls, icon] = MYRQ[r.status] || [r.status, "", "inbox"];
    const d = String(r.created_at || "").slice(0, 10);
    return `<details class="myrq"><summary><span class="sq ${cls === "acc" ? "" : cls || "mut"}">${ico(icon)}</span><span class="t"><b>Заявка от&nbsp;${d ? nb(dayLong(d)) : "—"}</b>
        <small>${cabName(r.location_id)} · ${rl.length}&nbsp;${plural(rl.length, "позиция", "позиции", "позиций")}</small><span class="chip ${cls}">${st}</span></span>${ico("chevr")}</summary>
      <div class="its">${rl.map((l) => { const m = D.mats.get(l.material_id) || { name: "?", unit: "" }, g = Number(iss[l.material_id] || 0);
        return `<div class="it"><span class="th">${m.id ? matPic(m) : ""}</span><span class="t"><b>${mname(m)}</b>${g ? `<small>выдано ${qn(g, m.unit)}</small>` : ""}</span><span class="q">${qn(l.qty, m.unit)}</span></div>`; }).join("")}</div>
      ${r.answer ? `<p class="small mt10">Ответ склада: ${esc(r.answer)}</p>` : ""}
      ${r.status === "new" ? `<button class="btn ghost mt10" data-can="${esc(r.id)}">Отменить заявку</button>` : ""}</details>`;
  };
  page("", `${shTop("Мои заявки", my.length ? `${my.length}&nbsp;${plural(my.length, "заявка", "заявки", "заявок")}` : "")}
    <a class="mrow" href="#/order"><span class="sq">${ico("cart")}</span><span class="t"><b>Заказать материалы</b><small>менеджер склада соберёт</small></span>${ico("chevr")}</a>
    ${my.length ? my.map(card).join("") : empty("Заявок пока нет", "Закажите материалы — заявка появится здесь.")}`, { bare: true, notabs: true });
  $$("[data-can]").forEach((b) => (b.onclick = async () => {
    if (!confirm("Отменить заявку?")) return;
    b.disabled = true;
    try { await doOp({ kind: "request_cancel", id: b.dataset.can }, "Отмена заявки"); } catch (e) { toast(e.message, true); b.disabled = false; }
  }));
}

/* ------------------------------------------------------------------------------------------------ 3.31: «Что сделать?» */
/* After a scan (and a QR label opened from the camera of the phone): what was found and one question — the actions the rights of
   this person allow for it, big rows, the most likely one red. Nothing to do but look → straight to the card, as before.
   3.33 (variant «Б»): the videos and the instruction of the card are rows too — «Смотреть видео» red for an instrument (what a
   scan of one is for), right after the main action for a material or a piece of equipment; an instrument «Сломан или
   затупился», a set «Отправить на стерилизацию» and «Не хватает инструмента». A card with only a video still asks. */
const WHAT_NOTE = `<div class="mnote">${ico("info")}<span>Не&nbsp;то нашлось? Нажмите «Назад» и&nbsp;отсканируйте ещё раз.</span></div>`;
function whatActs(t, id) {
  const A = [], add = (go, icon, b, s, sq = "", need) => A.push({ go, icon, b, s, sq, need });
  const ref = `m=${encodeURIComponent(id)}`;
  const done = () => { A.splice(Math.min(1, A.length), 0, ...mediaActs(t, id)); return A; };  // 3.33: after the main action
  if (t === "e") {
    const e = D.eq.get(id);
    if (!e || e.status === "written_off") return A;
    if (e.section === "instrument") {  // 3.33: how it is cleaned first, then «Сломан или затупился»
      A.push(...mediaActs(t, id));
      if (can("equipment_edit") && insTotal(id) > 0) add("ins_off", "out", "Сломан или затупился", `списать 1&nbsp;${esc(e.unit || "шт")}`, "warn");
      return A;
    }
    if (e.section === "set") {
      if (canSets() && setState(e) !== "processing") add("set_proc", "steam", "Отправить на стерилизацию", "набор использован");
      if (canSets()) add("set_miss", "alert", "Не хватает инструмента", "сообщить менеджеру склада", "warn");
      return done();
    }
    if (can("equipment_edit")) {
      add("here", "check", "На месте", "отметить при инвентаризации");
      add(`#/e/${encodeURIComponent(id)}?do=svc`, "tool", "Записать ТО или ремонт", "в историю оборудования", "info");
      add(`#/e/${encodeURIComponent(id)}?do=state`, "swap", "Состояние и место", "исправно, в ремонте, где стоит", "warn");
    }
    if (can("photo") || can("equipment_edit")) add("photo", "cam", "Сфотографировать", "снимок уйдёт в карточку", "mut");
    return done();
  }
  const cabUser = nurse() || doctor();
  if (cabUser) {
    if (can("use")) add(`#/use?${ref}`, "drop", "Использовали", "записать расход", "", 0);
    if (can("request")) add(doctor() ? `#/order?${ref}` : `#/do/request?new=1&${ref}&loc=`, "cart", "Заказать ещё", doctor() ? "добавится в заявку кабинета" : "отправится менеджеру склада", "", 1);
    if (can("use")) add(`#/do/writeoff?new=1&${ref}&loc=`, "broken", "Испорчено или просрочено", "спишет менеджер после проверки", "warn", 1);
    if (nurse() && can("transfer")) add(`#/do/transfer?new=1&${ref}&to=&from=`, "undo", "Вернуть на склад", "лишнее, не пригодилось", "mut", 1);
    return done();
  }
  const lead = chief() || director();  // they look first; the manager works the stock
  if (lead) add(`#/m/${encodeURIComponent(id)}`, "box", "Открыть карточку", "остатки по местам, партии и сроки");
  if (can("receive")) add(`#/do/receive?new=1&${ref}`, "down", "Принять поставку", "приход на склад", lead ? "ok" : "");
  if (can("transfer")) add(`#/do/transfer?new=1&${ref}`, "up", "Выдать в кабинет", "со склада в кабинет", "info");
  if (can("use") && !manager() && !lead) add(`#/do/use?${ref}`, "drop", "Расход", "использовали в лечении", "info");
  if (can("request") && !manager() && !lead) add(`#/do/request?new=1&${ref}`, "cart", "В заявку", "попросить у склада", "");
  if (can("use")) add(`#/do/writeoff?new=1&${ref}`, "broken", "Списать", "брак, истёк срок, повреждено", "warn");
  return done();
}
function viewWhat(t, id) {
  const card = t === "e" ? `#/e/${encodeURIComponent(id)}` : `#/m/${encodeURIComponent(id)}`;
  const obj = t === "e" ? D.eq.get(id) : D.mats.get(id), acts = obj ? whatActs(t, id) : [];
  if (!acts.length || (acts.length === 1 && acts[0].go === card)) return location.replace(card);
  const sec = t === "e" ? obj.section || "" : "", more = mediaOf(t, id).filter((x) => x.video).length - 1;
  const cardSub = (t === "m" ? "остатки по местам, партии и сроки" : sec === "instrument" ? "где и сколько" : sec === "set" ? "состав набора и история"
    : "история, ТО и документы") + (more > 0 ? `, ещё ${more}&nbsp;видео` : "");
  const open = acts.find((a) => a.go === card);
  if (open) open.s = cardSub;
  else acts.push({ go: card, icon: t === "e" && !sec ? "tool" : "box", b: "Открыть карточку", s: cardSub, sq: "mut" });
  let found;
  if (t === "e" && (sec === "instrument" || sec === "set")) {  // 3.33: a line drawing, «4 шт» and where; a set — its sterility
    const e = obj, n = setCount(e), tt = insTotal(id), where = sec === "set" ? setPlace(e) : insWhere(id);
    const chips = sec === "set" ? `${setChip(e)}${n ? `<span class="chip">${n}&nbsp;${plural(n, "предмет", "предмета", "предметов")}</span>` : ""}`
      : `<span class="chip ${tt > 0 ? "ok" : "bad"}">${tt > 0 ? `${tt}&nbsp;${esc(e.unit || "шт")}` : "нет в&nbsp;наличии"}</span>`;
    found = `<div class="wfound"><span class="pic ins">${insPic(e)}</span><span class="t"><b>${nmb(e.name)}</b><small>${nb(e.inv_number || "—")}${where ? " · " + esc(where) : ""}</small>
      <span class="chips">${chips}</span></span></div>`;
  } else if (t === "e") {
    const e = obj;
    found = `<div class="wfound"><span class="pic eq">${ico("tool")}</span><span class="t"><b>${nmb(e.name)}</b><small>ИНВ.&nbsp;№&nbsp;${esc(e.inv_number || "—")}${e.location ? " · " + esc(e.location) : ""}</small>
      <span class="chips">${chip(EQ_ST, e.status)}${chip(EQ_CO, e.condition || "ok")}</span></span></div>`;
  } else {
    const m = obj, cabUser = nurse() || doctor(), c = cabUser ? cab() : null;
    let left, cls;
    if (cabUser && c !== null) {
      const h = at(m.id, c), lowq = h > 0 && h < Math.max(1, weekUse(m.id, c));
      [left, cls] = h <= 0 ? ["В кабинете нет", "bad"] : [`В&nbsp;кабинете ${qn(h, m.unit)}${lowq ? " — мало" : ""}`, lowq ? "warn" : "ok"];
    } else {
      const tt = total(m.id), lowq = Number(m.min_qty) > 0 && tt < Number(m.min_qty);
      [left, cls] = [`На&nbsp;складе ${qn(tt, m.unit)}${lowq ? " — ниже минимума" : ""}`, lowq ? "warn" : tt > 0 ? "ok" : "bad"];
    }
    found = `<div class="wfound"><span class="pic">${matPic(m)}</span><span class="t"><b>${mname(m)}</b><span class="left ${cls}">${cls === "ok" ? "" : ico("alert")}${left}</span></span></div>`;
  }
  const head = t === "m" ? "Нашли материал" : sec === "instrument" ? "Нашли инструмент" : sec === "set" ? "Нашли набор" : "Нашли оборудование";
  page("", `${shTop(head, "")}${found}
    <h2 class="q2">Что сделать?</h2>
    <div class="wacts">${acts.map((a, i) => a.go === "photo"
      ? `<label class="wact"><span class="sq ${a.sq}">${ico(a.icon)}</span><span class="t"><b>${a.b}</b><small>${a.s}</small></span><input type="file" accept="image/*" capture="environment" hidden data-ph></label>`
      : `<button class="wact${i === 0 ? " main" : ""}" data-i="${i}"><span class="sq ${i === 0 ? "" : a.sq}">${ico(a.icon)}</span><span class="t"><b>${a.b}</b><small>${a.s}</small></span></button>`).join("")}</div>
    ${WHAT_NOTE}`, { bare: true, notabs: true });
  const back = (r) => { if (r) location.replace(card); };
  $$("[data-i]").forEach((b) => (b.onclick = () => {
    const a = acts[Number(b.dataset.i)];
    if (a.go === "here") {
      b.disabled = true;
      return doOp({ kind: "equipment_inventory", id, found: true }, "Инвентаризация").then((r) => { if (r) location.replace(card); }).catch((er) => { toast(er.message, true); b.disabled = false; });
    }
    if (a.go === "video") return go(`#/media/${t}/${encodeURIComponent(a.doc)}`);  // 3.33: the player
    if (a.go === "pdf") return openPdf(t, a.doc);                                    // the phone's own PDF viewer
    if (a.go === "ins_off") return insWriteoff(obj, b).then(back);
    if (a.go === "set_proc") return setSend(obj, b).then(back);
    if (a.go === "set_miss") return setMissing(obj, back);
    if (a.need === 1) return withCab((cc) => go(a.go + encodeURIComponent(cc)));  // the cabinet's forms: the cabinet put in
    if (a.need === 0) return withCab(() => go(a.go));
    go(a.go);
  }));
  const ph = $("[data-ph]");
  if (ph) ph.onchange = () => { const f = ph.files && ph.files[0]; ph.value = ""; if (f) { location.replace(card); sendPhoto(eqTarget(obj), f); } };
}

/* ------------------------------------------------------------------------------------------------ 3.33: «Инструменты» and videos */
/* An instrument or a set has no photo as a rule: a line drawing by its name (the computer's register draws the same). */
const INS_PIC = {
  mirror: '<circle cx="45" cy="17" r="10"/><circle cx="45" cy="17" r="6.5"/><path d="M38 24 12 54"/><path d="M14 50l-3 4 3 2 3-3"/>',
  probe: '<path d="M8 56 40 24"/><path d="M40 24c4-4 9-6 13-4 3 2 2 6-1 8"/><path d="M8 56l-2 2"/><rect x="18" y="38" width="10" height="5" rx="2" transform="rotate(-45 23 40)"/>',
  tweezers: '<path d="M10 54 46 12c2-2 5-2 6 0"/><path d="M14 56 50 18c2-2 3-4 2-6"/><path d="M22 40l6 4"/>',
  forceps: '<path d="M20 58c-4-10 2-22 10-30l12-14"/><path d="M44 58c4-10-2-22-10-30L22 14"/><circle cx="32" cy="34" r="3"/><path d="M38 12l6-4M26 12l-6-4"/>',
  excavator: '<path d="M12 52 44 20"/><path d="M44 20c2-6 8-8 10-4s-2 8-6 6"/><path d="M12 52c-2 4-6 4-6 0s4-6 6-4"/>',
  set: '<rect x="6" y="18" width="52" height="30" rx="5"/><path d="M14 26l14 14M22 26l14 14M36 26l12 14"/><path d="M6 24h52"/>',
};
const INS_BY_NAME = [[/зеркал/, "mirror"], [/зонд/, "probe"], [/пинцет/, "tweezers"], [/щипц/, "forceps"], [/экскаватор/, "excavator"], [/набор/, "set"]];
function insPic(e) {
  const n = fold(e.name), k = e.section === "set" ? "set" : (INS_BY_NAME.find(([r]) => r.test(n)) || [])[1];
  return k ? `<svg class="ins" viewBox="0 0 64 64" aria-hidden="true">${INS_PIC[k]}</svg>` : ico("tool");
}
const canSets = () => can("sets") || can("equipment_edit") || myPerms().includes("sterilization");  // (a cloud before 3.33 has no «sets»)
const canUp = (t) => (t === "m" ? can("newmat") || can("barcode") : can("equipment_edit"));      // the computer checks it again
const mediaOf = (t, id) => D.media.get(t + ":" + id) || [];
const durTxt = (s) => { const n = Math.round(Number(s) || 0); return n ? `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}` : ""; };
const pagesTxt = (n) => (n ? `${n}&nbsp;${plural(n, "страница", "страницы", "страниц")}` : "");
const lc1 = (s) => (/^[А-ЯЁA-Z][а-яёa-z]/.test(s) ? s[0].toLowerCase() + s.slice(1) : s);  // «обработка щипцов…», «ПМП» stays
const mbTxt = (x) => `${(Math.round((Number(x) || 0) * 10) / 10).toLocaleString("ru-RU")}&nbsp;МБ`;
const insTotal = (id) => [...(D.ins.get(id) || new Map()).values()].reduce((s, x) => s + x, 0);
const insPlaces = (id) => [...(D.ins.get(id) || new Map()).entries()].filter(([, q]) => q > 0).sort((a, b) => b[1] - a[1]).map(([l, q]) => ({ id: l, name: placeName(l), q }));
function insWhere(id) {
  const p = insPlaces(id);
  return !p.length ? "" : p.length === 1 ? p[0].name : `${p[0].name} и ещё ${p.length - 1}`;
}
const setItems = (e) => (parse(e.set_items, []) || []).filter((i) => i && i.id);
const setCount = (e) => setItems(e).reduce((s, i) => s + (Number(i.qty) || 1), 0);
const setPlace = (e) => (e.location_id ? placeName(e.location_id) : e.location || MAIN);
function setState(e) {  // as app/instruments.py set_state: a sterile set past its day is «expired»
  const st = e.set_state || "in_use";
  if (st === "sterile" && e.sterile_until && e.sterile_until < today()) return "expired";
  return ["sterile", "in_use", "processing", "defect"].includes(st) ? st : "in_use";
}
function setChip(e) {
  const st = setState(e), u = e.sterile_until || "", dm = u ? `${u.slice(8, 10)}.${u.slice(5, 7)}` : "";
  if (st === "sterile") return !u ? `<span class="chip ok">Стерилен</span>` : days(u) <= 3 ? `<span class="chip warn">Истекает ${dm}</span>` : `<span class="chip ok">Стерилен до&nbsp;${dm}</span>`;
  return { in_use: `<span class="chip">В работе</span>`, processing: `<span class="chip acc">На обработке</span>`, defect: `<span class="chip bad">Брак</span>`,
    expired: `<span class="chip bad">Стерильность истекла</span>` }[st];
}
function mediaActs(t, id) {
  const l = mediaOf(t, id), v = l.find((x) => x.video), p = l.find((x) => !x.video), out = [], ls = lessonsOf(t, id);
  if (ls.length) out.push({ go: `#/learn/${t}/${encodeURIComponent(id)}`, icon: "play", b: "Смотреть обучение", s: kbSummary(ls), sq: "" });  // 3.34
  if (v) out.push({ go: "video", doc: v.id, icon: "vid", b: "Смотреть видео", s: [esc(lc1(v.title || "Видео")), durTxt(v.dur)].filter(Boolean).join(" · "), sq: "" });
  if (p) out.push({ go: "pdf", doc: p.id, icon: "doc", b: "Открыть инструкцию", s: ["PDF", pagesTxt(p.pages)].filter(Boolean).join(" · "), sq: "info" });
  return out;
}

/* the actions of an instrument and a set: from «Что сделать?» and from the card */
async function insWriteoff(e, b) {
  if (!confirm(`Списать 1 ${e.unit || "шт"} «${e.name}»? Причина: сломан или затупился.`)) return null;
  if (b) b.disabled = true;
  try { return await doOp({ kind: "instrument_writeoff", id: e.id, qty: 1, reason: "Сломан или затупился" }, "Списание инструмента"); }
  catch (er) { toast(er.message, true); if (b) b.disabled = false; return null; }
}
async function setSend(e, b) {
  if (b) b.disabled = true;
  try { return await doOp({ kind: "set_mark", id: e.id, state: "processing" }, "Набор на стерилизацию"); }
  catch (er) { toast(er.message, true); if (b) b.disabled = false; return null; }
}
function setMissing(e, then) {
  sheet(`<h3>Не хватает инструмента</h3><p class="small muted">${esc(e.name)}. Менеджер склада увидит это в истории набора.</p>
    <textarea class="inp" id="miss" rows="3" maxlength="300" placeholder="Например: нет зеркала, зонд затупился"></textarea>
    <button class="btn mt10" id="msend">${ico("send")}Сообщить</button><button class="btn ghost mt8" data-close>Отмена</button>`, (el, close) => {
    const t = $("#miss", el);
    t.focus();
    $("#msend", el).onclick = async () => {
      const note = t.value.replace(/\s+/g, " ").trim();
      if (!note) { toast("Напишите, какого инструмента не хватает", true); return t.focus(); }
      $("#msend", el).disabled = true;
      close();
      try { then(await doOp({ kind: "set_missing", id: e.id, note }, "Не хватает инструмента")); } catch (er) { toast(er.message, true); }
    };
  });
}

/* «Видео и инструкции» of a card: the list (small), and on the Wi-Fi of the clinic — film or choose a clip, or a PDF */
const mediaRow = (t, x) => `<a class="mrow md" href="#/media/${t}/${encodeURIComponent(x.id)}"${x.video ? "" : ` data-pdf="${esc(x.id)}"`}>${x.video
  ? `<span class="sq">${ico("vid")}</span>` : `<span class="pdfi">${ico("doc")}<em>PDF</em></span>`}<span class="t"><b>${esc(x.title || (x.video ? "Видео" : "Инструкция"))}</b>
  <small>${x.video ? ["Видео", durTxt(x.dur)].filter(Boolean).join(" · ") : ["PDF", pagesTxt(x.pages)].filter(Boolean).join(" · ")}</small></span>${ico("chevr")}</a>`;
function mediaBlock(t, obj) {
  const l = mediaOf(t, obj.id), up = canUp(t) && (t === "m" ? !!Number(obj.active ?? 1) : obj.status !== "written_off");
  const ls = lessonsOf(t, obj.id), learn = ls.length ? `<a class="mrow md" href="#/learn/${t}/${encodeURIComponent(obj.id)}"><span class="sq">${ico("play")}</span>
    <span class="t"><b>Смотреть обучение</b><small>${kbSummary(ls)}</small></span>${ico("chevr")}</a>` : "";  // 3.34
  if (!l.length && !up && !learn) return "";
  return `<div class="sec">${kbOn() ? "Обучение и инструкции" : "Видео и инструкции"}</div>${learn}${l.map((x) => mediaRow(t, x)).join("")}
    ${!up ? "" : LOCAL ? `<div class="acts ph-acts"><label class="btn soft">${ico("film")}Снять видео<input type="file" accept="video/*" capture="environment" hidden data-up></label>
      <label class="btn ghost">${ico("doc")}Видео или PDF<input type="file" accept="video/*,application/pdf" hidden data-up></label></div>
      <p class="small muted ph-note">${kbOn() ? "Ролик уходит на компьютер клиники по Wi‑Fi, там он сжимается и, когда его утвердит директор, становится уроком «Обучения» этой карточки."
        : "Ролик уходит на компьютер клиники по Wi‑Fi, там он сжимается и появляется в карточке и в&nbsp;«Что&nbsp;сделать?»."}</p>`
    : `<div class="mnote up-hint">${ico("wifi")}<span>Загрузите видео в Wi‑Fi клиники: откройте склад через Wi‑Fi клиники — ролик уйдёт прямо на компьютер.</span></div>`}`;
}
function bindMedia(t, obj) {
  $$("[data-pdf]").forEach((a) => (a.onclick = (ev) => { ev.preventDefault(); openPdf(t, a.dataset.pdf); }));
  $$("[data-up]").forEach((inp) => (inp.onchange = () => { const f = inp.files && inp.files[0]; inp.value = ""; if (f) upMedia(t, obj, f); }));
}

/* a video or an instruction: its address is asked each time (it lives an hour or a few) */
const mediaCall = (t, did) => call("/p/media", { owner: t === "m" ? "material" : "equipment", doc: did }, "session");
async function openPdf(t, did) {
  const w = window.open("", "_blank");  // opened at the tap: a browser lets a page open a window only then
  try {
    const r = await mediaCall(t, did);
    if (w && !w.closed) { w.opener = null; w.location.replace(new URL(r.url, location.href).href); return; }
  } catch (e) {
    if (w) w.close();
    if (signedOut(e)) return;
  }
  go(`#/media/${t}/${encodeURIComponent(did)}`);  // blocked or not there: the screen says why, or gives «Открыть PDF»
}
function findDoc(t, did) {
  for (const [k, l] of D.media) if (k.startsWith(t + ":")) { const x = l.find((y) => y.id === did); if (x) return x; }
  return null;
}
function viewMedia(t, did) {
  const x = findDoc(t, did), obj = x ? (t === "m" ? D.mats.get(x.oid) : D.eq.get(x.oid)) : null;
  if (!x) return page("Видео", empty("Видео не найдено", "Его убрали из карточки, или данные ещё не обновились."), { back: true });
  const name = (obj && obj.name) || "", sec = t === "e" && obj ? obj.section || "" : "";
  const whose = t === "m" ? "этого материала" : sec === "instrument" ? "этого инструмента" : sec === "set" ? "этого набора" : "этого оборудования";
  const others = mediaOf(t, x.oid).filter((y) => y.id !== x.id), vid = x.video ? null : mediaOf(t, x.oid).find((y) => y.video);
  const sub = [esc(name), x.video ? durTxt(x.dur) : ["PDF", pagesTxt(x.pages)].filter(Boolean).join(" · ")].filter(Boolean).join(" · ");
  page("", `${shTop(esc(x.title || (x.video ? "Видео" : "Инструкция")), sub)}
    <div class="${x.video ? "pv" : "pdfv"}" id="pv"><div class="pv-wait"><span class="mp-spin"></span>${x.video ? "Загружаем видео…" : "Открываем инструкцию…"}</div></div>
    ${vid ? `<a class="btn mt10" href="#/media/${t}/${encodeURIComponent(vid.id)}">${ico("vid")}Смотреть видео${vid.dur ? " · " + durTxt(vid.dur) : ""}</a>` : ""}
    <div class="mnote">${ico(LOCAL ? "wifi" : "cloud")}<span>${x.video ? "Видео" : "Инструкция"} ${LOCAL ? "идёт с&nbsp;компьютера клиники по&nbsp;Wi‑Fi" : "из&nbsp;облака склада"}.</span></div>
    ${others.length ? `<div class="sec">Ещё для ${whose}</div>${others.map((y) => mediaRow(t, y)).join("")}` : ""}`, { bare: true, notabs: true });
  bindMedia(t, obj || {});
  const box = $("#pv"), here = location.hash;
  const fail = (msg) => {
    box.className = (x.video ? "pv" : "pdfv") + " err";
    box.innerHTML = `<span class="pv-msg">${ico("info")}<span>${esc(msg)}</span></span><button class="btn ghost" id="again">Попробовать ещё раз</button>`;
    $("#again", box).onclick = () => viewMedia(t, did);
  };
  mediaCall(t, did).then((r) => {
    if (location.hash !== here) return;
    const url = new URL(r.url, location.href).href;
    if (x.video) {
      box.innerHTML = `<video controls playsinline preload="metadata"></video>`;
      const v = $("video", box);
      if (r.poster) v.poster = r.poster;
      v.onerror = () => fail("Видео не открылось — возможно, ссылка устарела. Попробуйте ещё раз.");
      v.src = url;
    } else {
      box.innerHTML = `<span class="pdfi big">${ico("doc")}<em>PDF</em></span><b>${esc(x.title || "Инструкция")}</b>
        <small>${["PDF", pagesTxt(x.pages)].filter(Boolean).join(" · ")} · откроется в&nbsp;просмотре телефона</small>
        <a class="btn" href="${esc(url)}" target="_blank" rel="noopener">${ico("doc")}Открыть PDF</a>`;
    }
  }).catch((e) => { if (location.hash === here && !signedOut(e)) fail(e.net ? (LOCAL ? "Нет связи с компьютером клиники. Проверьте Wi‑Fi и попробуйте ещё раз." : "Нет связи с облаком склада. Проверьте интернет и попробуйте ещё раз.") : e.message); });
}

/* ------------------------------------------------------------------------------------------------ 3.34: «Смотреть обучение» */
/* The published lessons of an item (app/knowledge.py for_card): linked to the card itself, or — equipment, instruments and
   sets — to its model (the same model, whatever the case and «ё»). On the clinic's Wi-Fi every lesson plays from the computer;
   outside it (the cloud) only those marked «Вне клиники», the others show their title, description and PDF. */
const kbOn = () => !!(S.user && S.user.can && "kb" in S.user.can);  // the computer or the cloud knows the lessons (3.34+)
const kbKey = (x) => fold(x).replace(/\s+/g, " ").trim();
const KBX = new Map();  // where one stopped in this phone, before the next exchange brings it back
let KBP = null;         // the lesson being watched: its «save where it stopped»
function kbProg(vid) {
  const r = D.kbP.get(vid) || {}, x = KBX.get(vid);
  const pct = Math.max(Number(r.pct) || 0, x ? x.pct : 0), fin = r.finished_at || (x && x.fin) || "";
  return { pos: x ? x.pos : Number(r.pos) || 0, pct, fin, done: !!fin || pct >= 90 };
}
function kbLesson(l) {
  const v = D.kbV.get(l.pub_version), m = parse(v.media, {}) || {};
  return { id: l.id, n: l.number || "", title: l.title || "Урок", desc: l.description || "", outside: !!Number(l.outside || 0), vid: v.id,
    ver: Number(v.n) || 1, at: v.approved_at || v.made_at || "", dur: Number(m.dur) || 0, pdfs: (parse(v.pdfs, []) || []).filter((x) => x && x.file_id),
    subs: v.subs || "", video: !!v.video_file_id, p: kbProg(v.id) };
}
function lessonsOf(t, id) {
  if (!kbOn() || !can("kb")) return [];
  const obj = t === "m" ? D.mats.get(id) : D.eq.get(id), mk = t === "e" && obj ? kbKey(obj.model) : "";
  const ids = new Set(D.kbLinks.filter((k) => (t === "m" ? k.kind === "material" && k.target === id
    : (k.kind === "equipment" && k.target === id) || (mk && k.kind === "model" && kbKey(k.target) === mk))).map((k) => k.lesson_id));
  return [...ids].map((x) => D.kbL.get(x)).filter((l) => l && l.status === "published" && l.pub_version && D.kbV.get(l.pub_version))
    .map(kbLesson).sort((a, b) => a.n.localeCompare(b.n, "ru") || a.title.localeCompare(b.title, "ru"));
}
const kbNext = (ls) => ls.find((l) => l.p.pct && !l.p.done) || ls.find((l) => !l.p.done) || null;
const kbShort = (s) => { const a = String(s).split(/\s+(?:и|—|–)\s+|[,:;.(]/)[0].trim(); return a.length > 30 ? a.slice(0, 28).replace(/\s+\S*$/, "") + "…" : a; };
function kbSummary(ls) {
  const n = ls.length, done = ls.filter((l) => l.p.done).length, nx = ls.find((l) => l.p.pct && !l.p.done && l.p.pos > 5);
  const head = `${n}&nbsp;${plural(n, "урок", "урока", "уроков")}`;
  if (nx) return `${head} · продолжить «${esc(kbShort(nx.title))}» с&nbsp;${durTxt(nx.p.pos)}`;
  if (done === n) return `${head} · все изучены`;
  if (done) return `${head} · изучено ${done}`;
  const sec = ls.reduce((a, l) => a + l.dur, 0);
  return sec >= 60 ? `${head} · около ${Math.round(sec / 60)}&nbsp;мин` : sec ? `${head} · ${durTxt(sec)}` : head;
}
const kbDay = (s) => (s ? `${String(s).slice(8, 10)}.${String(s).slice(5, 7)}` : "");
const kbWhose = (t, obj) => (t === "m" ? "этого материала" : obj.section === "instrument" ? "этого инструмента" : obj.section === "set" ? "этого набора" : "этого оборудования");
const kbCan = (l) => LOCAL || l.outside;  // the video of this lesson can be watched here
const KB_PL = '<svg class="pli" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5v15l12-7.5z"/></svg>';  // a filled «play» on a cover
function kbCover(l, small) {
  const lock = !kbCan(l) || !l.video;
  return `<span class="cv${small ? " s" : " full"}${lock ? " lock" : ""}">${lock ? `<span class="lk">${ico("lock")}</span>` : `<span class="pl">${KB_PL}</span>`}
    ${l.dur ? `<span class="du">${durTxt(l.dur)}</span>` : ""}${l.p.done && !lock ? `<span class="dn">${ico("check")}</span>` : ""}${!lock && l.p.pct && !l.p.done ? `<i class="pg"><u data-pct="${l.p.pct}"></u></i>` : ""}</span>`;
}
function kbState(l) {
  if (!l.video) return `<small>${ico("doc")}Описание и&nbsp;PDF</small>`;
  if (!kbCan(l)) return `<small>${ico("wifi")}Видео — в&nbsp;Wi‑Fi клиники</small>`;
  const out = !LOCAL ? " · можно смотреть" : "";
  if (l.p.done) return `<small class="ok">${ico("check")}Изучено${l.p.fin ? " " + kbDay(l.p.fin) : ""}${out}</small>`;
  if (l.p.pct) return `<small>${ico("clock")}${l.p.pos > 5 ? `Остановились на&nbsp;${durTxt(l.p.pos)}` : "Просмотрено"} · ${l.p.pct}&nbsp;%</small>`;
  return `<small>Не начато${out}</small>`;
}
function viewLearn(t, id, lid) {
  const obj = t === "m" ? D.mats.get(id) : D.eq.get(id);
  if (!obj) return page("Обучение", empty("Не найдено", "Карточку убрали, или данные ещё не обновились."), { back: true });
  const ls = lessonsOf(t, id), name = obj.name || "";
  if (!ls.length) return page("Обучение", empty("Уроков пока нет", "Их добавляют на компьютере: «База знаний» или карточка → «Обучение»."), { back: true });
  const free = ls.filter((l) => kbCan(l) && l.video);
  let L = ls.find((l) => l.id === lid) || null;
  if (!L) L = LOCAL ? kbNext(ls) || ls[0] : (kbNext(free) || free[0] || null);  // outside: a lesson one may watch, else the list
  const docs = mediaOf(t, id).filter((x) => !x.video), i = L ? ls.indexOf(L) : -1, done = ls.filter((l) => l.p.done).length;
  const pdfB = (l) => l.pdfs.map((p) => `<button class="btn ghost" data-kpdf="${esc(p.file_id)}" data-kl="${esc(l.id)}">${ico("doc")}PDF${p.pages ? ` · ${p.pages}&nbsp;стр.` : ""}</button>`).join("");
  const top = !L ? `<div class="mnote kb-out">${ico("cloud")}<span>Вы вне клиники. Здесь можно смотреть уроки с&nbsp;отметкой «Вне клиники»; остальные — в&nbsp;Wi‑Fi клиники, их описание и&nbsp;PDF открываются и&nbsp;сейчас.</span></div>`
    : `${kbCan(L) && L.video ? `<div class="pv kbp" id="pv"><div class="pv-wait"><span class="mp-spin"></span>Загружаем видео…</div></div>` : `<div class="kbp-lock">${kbCover(L)}</div>`}
      <div class="lt"><h2>${esc(L.title)}</h2><div class="meta"><span>урок ${i + 1} из&nbsp;${ls.length}</span>${L.dur ? `<span>${durTxt(L.dur)}</span>` : ""}<span>версия ${L.ver}${L.at ? ` от&nbsp;${kbDay(L.at)}` : ""}</span></div>
        ${!kbCan(L) && L.video ? `<p class="kb-lk">${ico("wifi")}Видео этого урока смотрят в&nbsp;Wi‑Fi клиники. Описание и&nbsp;PDF открываются и&nbsp;сейчас.</p>` : ""}
        ${L.desc ? `<p>${esc(L.desc)}</p>` : ""}<p class="kb-res" id="kbRes" hidden></p></div>
      ${L.pdfs.length || (L.subs && kbCan(L)) ? `<div class="row2">${pdfB(L)}${L.subs && kbCan(L) && L.video ? `<button class="btn ghost on" id="kbCc" aria-pressed="true">${ico("cc")}Субтитры</button>` : ""}</div>` : ""}`;
  const rows = ls.map((l) => `<a class="mrow kb${L && l.id === L.id ? " on" : ""}" href="#/learn/${t}/${encodeURIComponent(id)}/${encodeURIComponent(l.id)}" data-les="${esc(l.id)}">${kbCover(l, true)}
    <span class="t"><b>${esc(l.title)}</b>${kbState(l)}</span>${L && l.id === L.id ? "" : ico("chevr")}</a>`).join("");
  page("", `${shTop("Обучение", nmb(name))}${top}
    <div class="media"><h3>${ico("book")}Уроки ${kbWhose(t, obj)}<em>изучено ${done} из&nbsp;${ls.length}</em></h3>${rows}</div>
    ${docs.length ? `<div class="media"><h3>${ico("doc")}Инструкции производителя</h3>${docs.map((x) => mediaRow(t, x)).join("")}</div>` : ""}
    ${L ? `<div class="mnote">${ico(LOCAL ? "wifi" : "cloud")}<span>${LOCAL ? "Видео идёт с&nbsp;компьютера клиники по&nbsp;Wi‑Fi." : "Видео идёт из&nbsp;облака склада."} Остановитесь — урок продолжится с&nbsp;этого места, здесь и&nbsp;на&nbsp;компьютере.</span></div>` : ""}`,
    { bare: true, notabs: true });
  bindMedia(t, obj);
  $$("[data-les]").forEach((a) => (a.onclick = (ev) => { ev.preventDefault(); location.replace(a.getAttribute("href")); }));  // no pile of lessons in «Назад»
  $$("[data-kpdf]").forEach((b) => (b.onclick = () => kbPdf(b.dataset.kl, b.dataset.kpdf)));
  if (L && kbCan(L) && L.video) kbPlay(L);
}
function kbPlay(L) {
  const box = $("#pv"), here = location.hash;
  const fail = (msg) => {
    box.className = "pv kbp err";
    box.innerHTML = `<span class="pv-msg">${ico("info")}<span>${esc(msg)}</span></span><button class="btn ghost" id="again">Попробовать ещё раз</button>`;
    $("#again", box).onclick = () => { box.className = "pv kbp"; box.innerHTML = `<div class="pv-wait"><span class="mp-spin"></span>Загружаем видео…</div>`; kbPlay(L); };
  };
  call("/p/kb_media", { lesson: L.id }, "session").then((r) => {
    if (location.hash !== here) return;
    box.innerHTML = `<video controls playsinline preload="metadata"></video>`;
    const v = $("video", box), dur = () => (isFinite(v.duration) && v.duration) || L.dur || Number(r.dur) || 0;
    const ver = r.version || L.vid;
    v.onerror = () => fail("Видео не открылось — возможно, ссылка устарела. Попробуйте ещё раз.");
    if (L.subs) {  // the subtitles of the version: WebVTT text → a file of this page
      const tr = document.createElement("track");
      Object.assign(tr, { kind: "subtitles", srclang: "ru", label: "Русский", default: true, src: URL.createObjectURL(new Blob([L.subs], { type: "text/vtt" })) });
      v.appendChild(tr);
      const cc = $("#kbCc");
      if (cc) cc.onclick = () => {
        const tt = v.textTracks && v.textTracks[0], on = cc.getAttribute("aria-pressed") !== "true";
        if (tt) tt.mode = on ? "showing" : "hidden";
        cc.setAttribute("aria-pressed", on ? "true" : "false"); cc.classList.toggle("on", on);
      };
      v.addEventListener("loadedmetadata", () => { const tt = v.textTracks && v.textTracks[0]; if (tt) tt.mode = "showing"; }, { once: true });
    }
    const p = L.p;
    v.addEventListener("loadedmetadata", () => {  // «Продолжить с 1:14»: where one stopped, here or at the computer
      const d = dur();
      if (p.pos > 5 && !p.done && (!d || p.pos < d - 5)) {
        v.currentTime = p.pos;
        const res = $("#kbRes");
        if (res) {
          res.innerHTML = `${ico("clock")}<span>Продолжаем с&nbsp;${durTxt(p.pos)}</span><button class="lnk" id="kbZero">С начала</button>`;
          res.hidden = false;
          $("#kbZero", res).onclick = () => { v.currentTime = 0; res.hidden = true; v.play().catch(() => {}); };
        }
      }
    }, { once: true });
    let last = p.pos || 0;
    const st = { gone: false };
    const save = (ended, keep) => {
      const d = dur(), pos = v.currentTime || 0;
      if (!d || (!ended && pos < 1)) return;
      const pct = ended ? 100 : Math.min(100, Math.trunc((pos * 100) / d)), old = kbProg(ver);
      KBX.set(ver, { pos: ended ? 0 : pos, pct: Math.max(pct, old.pct), fin: old.fin || (pct >= 90 ? today() : "") });
      const row = $(`[data-les="${CSS.escape(L.id)}"]`);  // its row in «Уроки этого …» at once
      if (row) { const l2 = { ...L, p: kbProg(ver) }; $(".cv", row).outerHTML = kbCover(l2, true); $("small", row).outerHTML = kbState(l2); widths(row); }
      const body = { kind: "kb_progress", version: ver, pos: Math.round(pos * 10) / 10, dur: Math.round(d * 10) / 10, ended: !!ended };
      if (keep) doOp(body, `Урок: ${L.title}`, 2).catch(() => {});  // a pause, the end, leaving: kept in the queue until it goes
      else call("/p/op", { ...body, op: opId() }, "session").catch(() => {});  // every ~10 s while playing: the next one will do
    };
    v.addEventListener("timeupdate", () => { if (Math.abs(v.currentTime - last) >= 10) { last = v.currentTime; save(false); } });
    v.addEventListener("pause", () => { if (!v.ended && !st.gone) save(false, true); });
    v.addEventListener("ended", () => save(true, true));
    KBP = { v, save, st };
    v.src = new URL(r.url, location.href).href;
  }).catch((e) => {
    if (location.hash !== here || signedOut(e)) return;
    fail(e.net ? (LOCAL ? "Нет связи с компьютером клиники. Проверьте Wi‑Fi и попробуйте ещё раз." : "Нет связи с облаком склада. Проверьте интернет и попробуйте ещё раз.") : e.message);
  });
}
function kbLeave() {  // leaving the screen (or the phone hides the app): where one stopped goes to the computer
  if (!KBP) return;
  const { v, save, st } = KBP;
  if (!v.paused && !v.ended) save(false, true);
  if (!document.hidden) { st.gone = true; v.pause(); KBP = null; }
}
document.addEventListener("visibilitychange", () => { if (document.hidden) kbLeave(); });
async function kbPdf(lid, fid) {  // a lesson's PDF: in the phone's own viewer (outside the clinic too)
  const w = window.open("", "_blank");
  try {
    const r = await call("/p/kb_media", { lesson: lid, file: fid }, "session");
    const url = new URL(r.url, location.href).href;
    if (w && !w.closed) { w.opener = null; w.location.replace(url); } else location.href = url;
  } catch (e) {
    if (w) w.close();
    if (!signedOut(e)) toast(e.net ? "Нет связи — попробуйте ещё раз" : e.message, true);
  }
}

/* on the Wi-Fi of the clinic: a clip in pieces to the computer, which makes it small; a PDF at once */
const VIDEO_EXT = /\.(mp4|mov|m4v|3gp|webm|mkv|avi)$/i, PDF_MAX = 18 * 1024 * 1024, JOB_POLL = 1500;
const pause = (ms) => new Promise((ok) => setTimeout(ok, ms));
const b64Of = (blob) => new Promise((ok, no) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result).split(",")[1] || "");
  r.onerror = () => no(new Error("Не удалось прочитать файл — выберите его ещё раз"));
  r.readAsDataURL(blob);
});
function upMedia(t, obj, file) {
  const pdf = /pdf$/i.test(file.type || "") || /\.pdf$/i.test(file.name || ""), video = /^video\//.test(file.type || "") || VIDEO_EXT.test(file.name || "");
  if (!pdf && !video) return toast("Выберите видео или инструкцию в PDF", true);
  if (pdf && file.size > PDF_MAX) return toast("PDF больше 18 МБ — уменьшите его на компьютере", true);
  const owner = t === "m" ? "material" : "equipment";
  let name = file.name || (pdf ? "Инструкция.pdf" : "Видео.mp4");
  if (video && !VIDEO_EXT.test(name)) name += /quicktime/.test(file.type) ? ".mov" : ".mp4";  // a phone's clip without its ending
  sheet(`<h3>${pdf ? "Инструкция в карточку" : "Видео в карточку"}</h3><p class="small muted">${esc(obj.name)} · ${mbTxt(file.size / 1048576)}</p>
    <label class="fld"><span>Название</span><input class="inp" id="mt" maxlength="200" placeholder="${pdf ? "Например: инструкция по обработке" : "Например: обработка после приёма"}"></label>
    <div class="upw" id="upw" hidden><b id="upt">Загружаем…</b><span class="ms-bar"><i data-pct="0" id="upb"></i></span><small id="ups"></small></div>
    <button class="btn mt10" id="ugo">${ico("up")}Загрузить</button><button class="btn ghost mt8" id="ucl">Отмена</button>`, (el, close) => {
    const T = $("#mt", el), st = { id: "", stop: false, busy: false };
    T.focus();
    const show = (title, f, small) => {
      if (!el.isConnected) return;
      $("#upw", el).hidden = false;
      $("#upt", el).innerHTML = title;
      $("#upb", el).dataset.pct = pct(f); widths(el);
      $("#ups", el).innerHTML = small || "";
    };
    $("#ucl", el).onclick = () => {
      st.stop = true;
      if (st.id) call("/p/media_cancel", { id: st.id }, "session").catch(() => {});
      close();
    };
    $("#ugo", el).onclick = async () => {
      const title = T.value.replace(/\s+/g, " ").trim();
      if (!title) { toast("Напишите название — его увидят в «Что сделать?»", true); return T.focus(); }
      if (st.busy) return;
      st.busy = true; $("#ugo", el).disabled = true; T.disabled = true;
      try {
        if (pdf) {
          show("Загружаем…", 0.3);
          const r = await call("/p/media_pdf", { owner, oid: obj.id, name, title, data: await b64Of(file) }, "session");
          close(); toast(r.message || "Инструкция в карточке"); sync();
          return;
        }
        const b = await call("/p/media_begin", { owner, oid: obj.id, name, size: file.size, title }, "session");
        st.id = b.id;
        for (let off = 0, tries = 0; off < file.size;) {
          if (st.stop) return;
          show(`Загружаем… ${pct(off / file.size)}&nbsp;%`, off / file.size, `${mbTxt(off / 1048576)} из ${mbTxt(file.size / 1048576)}`);
          try {
            const r = await call("/p/media_chunk", { id: b.id, offset: off, data: await b64Of(file.slice(off, off + b.chunk)) }, "session");
            off = Number(r.got) || off; tries = 0;
          } catch (e) {
            if ((e.net || e.status >= 500) && ++tries <= 3) { await pause(1500 * tries); continue; }  // the Wi-Fi dropped: the same piece again
            throw e;
          }
        }
        if (st.stop) return;
        const { job } = await call("/p/media_end", { id: b.id }, "session");
        st.id = "";
        $("#ucl", el).textContent = "Скрыть — компьютер доделает сам";
        for (let n = 0; n < 1200 && !st.stop; n++) {  // up to half an hour
          let j;
          try { j = await call("/p/media_job", { job }, "session"); } catch (e) { if (e.net) { await pause(JOB_POLL * 2); continue; } throw e; }
          if (j.state === "done") { close(); toast(`${kbOn() ? "Видео ушло директору на утверждение" : "Видео в карточке"}${j.after_mb ? ` — ${String(j.after_mb).replace(".", ",")} МБ` : ""}`); sync(); return; }
          if (j.state === "error") throw new Error(j.error || "Не удалось сжать видео");
          show(j.state === "queued" ? "Ждёт очереди на компьютере…" : `Сжимаем видео… ${pct((j.pct || 0) / 100)}&nbsp;%`, (j.pct || 0) / 100,
            j.before_mb ? `было ${mbTxt(j.before_mb)} → станет около ${mbTxt(Math.max(0.1, j.after_mb || 0))}` : "");
          await pause(JOB_POLL);
        }
      } catch (e) {
        if (signedOut(e)) { close(); return; }
        st.busy = false;
        if (el.isConnected) { $("#ugo", el).disabled = false; T.disabled = false; show(esc(e.message), 0, ""); }
        toast(e.message, true);
      }
    };
  });
}

/* the card of an instrument (where and how many) or of a set (its sterility and contents) */
function viewInsCard(e) {
  const id = e.id, isSet = e.section === "set", live = e.status !== "written_off", unit = e.unit || "шт";
  const ev = (D.ev.get(id) || []).slice(0, 20), pl = insPlaces(id), tt = insTotal(id), n = setCount(e);
  const items = isSet ? setItems(e).map((i) => ({ e: D.eq.get(i.id), q: Number(i.qty) || 1 })) : [];
  const acts = !live ? "" : isSet ? (canSets() ? `<div class="acts one">${setState(e) !== "processing" ? `<button class="btn" id="sproc">${ico("steam")}Отправить на стерилизацию</button>` : ""}
      <button class="btn soft" id="smiss">${ico("alert")}Не хватает инструмента</button></div>` : "")
    : can("equipment_edit") && tt > 0 ? `<div class="acts one"><button class="btn soft" id="ioff">${ico("out")}Сломан или затупился</button></div>` : "";
  page(isSet ? "Набор" : "Инструмент", `<div class="tag ins-tag"><span class="pic ins">${insPic(e)}</span><div class="code">${esc(e.inv_number || "—")}</div><h2>${esc(e.name)}</h2>
      <p>${esc(isSet ? setPlace(e) : [e.ins_kind, e.model].filter(Boolean).join(" · "))}</p>
      <div class="chips">${isSet ? `${setChip(e)}${n ? `<span class="chip">${n}&nbsp;${plural(n, "предмет", "предмета", "предметов")}</span>` : ""}`
        : `<span class="chip ${tt > 0 ? "ok" : "bad"}">${tt > 0 ? `${tt}&nbsp;${esc(unit)}` : "нет в&nbsp;наличии"}</span>`}</div></div>
    ${acts}
    ${isSet ? `<div class="sec">Состав набора</div>${items.length ? `<div class="list">${items.map((i) => `<${i.e ? `a class="row" href="#/e/${encodeURIComponent(i.e.id)}"` : 'div class="row"'}><span class="t"><b>${esc(i.e ? i.e.name : "—")}</b>
      <small>${nb((i.e && i.e.inv_number) || "")}</small></span><span class="n">${i.q} <small>${esc((i.e && i.e.unit) || "шт")}</small></span></${i.e ? "a" : "div"}>`).join("")}</div>` : empty("Набор пуст", "Состав набора задаётся в программе на компьютере.")}`
    : `<div class="sec">Где и сколько</div>${pl.length ? `<div class="list">${pl.map((p) => `<div class="row"><span class="t"><b>${esc(p.name)}</b></span><span class="n">${p.q} <small>${esc(unit)}</small></span></div>`).join("")}</div>`
      : empty("Нет в наличии", "Все списаны или ещё не поступали.")}`}
    ${mediaBlock("e", e)}
    <div class="sec">История</div>
    ${ev.length ? `<div class="list">${ev.map((x) => `<div class="ev"><b>${EV[x.kind] || esc(x.kind)}</b> <small>${fmtDate(x.date)} · ${esc(x.user_name || "")}</small>${esc(x.text || "")}</div>`).join("")}</div>` : empty("Событий ещё не было")}`, { back: true });
  bindMedia("e", e);
  const on = (sel, fn) => { const b = $(sel); if (b) b.onclick = () => fn(b); };
  on("#ioff", (b) => insWriteoff(e, b));
  on("#sproc", (b) => setSend(e, b));
  on("#smiss", () => setMissing(e, () => {}));
}

/* «Бюджет закупок»: the month's budget, what the approved purchases took, what waits; the limit of the управляющий */
function viewBudget() {
  const m = ym(), b = budget(), ps = purchasesOf(m).sort((x, y) => String(y.decided_at || y.created_at).localeCompare(String(x.decided_at || x.created_at)));
  const sp = spent(m), wait = pend("purchase"), pct = b ? Math.min(100, Math.round((sp * 100) / b)) : 0;
  const row = (a) => { const f = parse(a.payload, {}); return `<div class="row"><span class="sq ${a.status === "pending" ? "warn" : "ok"}">${ico("cart")}</span><span class="t"><b>${esc(f.supplier_name || "Закупка")}</b>
    <small>${a.status === "pending" ? "ждёт решения" : `${esc(fmtDate(String(a.decided_at || a.created_at).slice(0, 10)))} · ${shortName(a.decided_name)}`}</small></span><span class="n">${rub(a.total)}</span></div>`; };
  page("Бюджет закупок", `${b ? `<div class="bud"><div class="bud-h"><span>Бюджет ${MON_G[mi(m)]}</span><b>${rub(b)}</b></div><div class="bar"><i style="width:${pct}%"></i></div>
      <div class="bud-f"><span>Потрачено ${rub(sp)} · ${pct}&nbsp;%</span><span>Осталось ${rub(Math.max(0, b - sp))}</span></div></div>`
    : `<div class="mnote">${ico("info")}<span>Бюджет закупок на месяц не задан. Директор задаёт его в программе: «Склад» → «Закупки» → «Порог и бюджет». В&nbsp;${MON_P[mi(m)]} согласовано на&nbsp;${rub(sp)}.</span></div>`}
    <div class="mnote">${ico("info")}<span>Закупку до&nbsp;${rub(limit())} согласует управляющий, дороже — директор.</span></div>
    ${wait.length ? `<div class="sec">Ждут решения</div><div class="list">${wait.map(row).join("")}</div>` : ""}
    <div class="sec">Согласовано в&nbsp;${MON_P[mi(m)]}</div>${ps.length ? `<div class="list">${ps.map(row).join("")}</div>` : empty("Закупок ещё не было")}`, { back: true });
}

/* «Расход по врачам» and «Себестоимость лечения»: the month the computer counted (the setting «boss:month») */
function bossMonth(title) {
  const b = boss("boss:month");
  if (b && b.month === ym()) return b;
  page(title, empty("Данные ещё не пришли с компьютера клиники", "Их считает компьютер клиники с версией 3.30 — они появятся после его обновления."), { back: true });
  return null;
}
/* «Христорождественский А.&nbsp;В.»: a long surname goes to a line of its own whole, the initials stay together */
const docName = (s) => esc(s).replace(/([А-ЯЁA-Z]\.) (?=[А-ЯЁA-Z]\.)/g, "$1&nbsp;");
function viewByDoc() {
  const b = bossMonth("Расход по врачам");
  if (!b) return;
  const l = b.by_doctor || [], mx = Math.max(1, ...l.map((x) => Number(x.sum) || 0));
  page("Расход по врачам", `<p class="small muted my10">Материалы по нормам услуг, ${MON_N[mi(b.month)]}: счета программы и приёмы Dentist Plus, списанные складом.</p>
    ${l.length ? `<div class="list">${l.map((x) => `<div class="row bd"><span class="t"><b>${docName(x.name || "—")}</b><small>${x.visits || 0}&nbsp;${plural(x.visits || 0, "приём", "приёма", "приёмов")}</small>
      <span class="hb"><i style="width:${Math.round(((Number(x.sum) || 0) * 100) / mx)}%"></i></span></span><span class="n">${rub(x.sum)}</span></div>`).join("")}</div>` : empty("Расхода по врачам в этом месяце нет")}
    <div class="mnote">${ico("info")}<span>Подробно — в программе: «Склад» → «Расход по приёмам». Обновлено ${esc(when(b.at || ""))}.</span></div>`, { back: true });
}
function viewCost() {
  const b = bossMonth("Себестоимость лечения");
  if (!b) return;
  const l = b.cost || [];
  page("Себестоимость лечения", `${b.revenue ? `<div class="sum"><div class="sr"><span class="t"><b>Выручка по услугам</b><small>${MON_N[mi(b.month)]}</small></span><span class="v"><b>${bigMoney(b.revenue)}</b></span></div>
      <div class="sr"><span class="t"><b>Себестоимость</b><small>материалы, лаборатория, врач</small></span><span class="v"><b>${bigMoney(b.cost_total)}</b></span></div>
      <div class="sr"><span class="t"><b>Маржа</b><small>${b.margin_pct != null ? `${b.margin_pct}&nbsp;%` : ""}</small></span><span class="v"><b>${bigMoney(b.margin)}</b></span></div></div>` : ""}
    <div class="sec">Услуги месяца</div>${l.length ? `<div class="list">${l.map((x) => `<div class="row"><span class="t"><b>${esc(x.title)}</b>
      <small>${qn(x.made, "раз")} · цена ${rub(x.price)} · себестоимость ${rub(x.cost)}</small></span><span class="n ${x.margin_pct != null && x.margin_pct < 20 ? "c-bad" : ""}">${x.margin_pct != null ? `${x.margin_pct}&nbsp;%` : "—"}</span></div>`).join("")}</div>` : empty("Услуг в этом месяце ещё не было")}
    <div class="mnote">${ico("info")}<span>Себестоимость = материалы по нормам + лаборатория + прочее + процент врача. Всё по услугам — в программе: «Бухгалтерия» → «Себестоимость».</span></div>`, { back: true });
}

/* «Недостачи и потери»: the write-offs and the shortages of the month, one line per document */
function viewLosses() {
  const m = ym(), by = new Map();
  for (const x of D.moves) {
    if (!(x.kind === "writeoff" || x.kind === "inventory") || Number(x.qty) >= 0 || String(x.at || "").slice(0, 7) !== m) continue;
    const k = x.doc_id || x.uid || x.at, g = by.get(k) || { kind: x.kind, at: x.at, loc: x.location_id, user: x.user_name, why: x.reason, sum: 0, n: 0, mid: x.material_id };
    g.sum += -x.qty * mprice(x); g.n += 1; by.set(k, g);
  }
  const l = [...by.values()].sort((a, b) => String(b.at).localeCompare(String(a.at))), tot = l.reduce((s, g) => s + g.sum, 0), N = pend("shortage");
  page("Недостачи и потери", `${N.length ? `<div class="mlbl">Ждут решения<span class="badge">${N.length}</span></div><div class="decs">${N.map((a) => ctrlCard(a)).join("")}</div>` : ""}
    <div class="kpi1"><span>За ${MON_N[mi(m)]}</span><b>${bigMoney(tot)}</b><small>${l.length}&nbsp;${plural(l.length, "случай", "случая", "случаев")}</small></div>
    ${l.length ? `<div class="list">${l.map((g) => { const m0 = D.mats.get(g.mid) || { name: "?" };
      return `<div class="row"><span class="sq ${g.kind === "inventory" ? "warn" : "mut"}">${ico(g.kind === "inventory" ? "minusc" : "broken")}</span><span class="t"><b>${g.kind === "inventory" ? "Недостача" : "Списание"} · ${mname(m0)}${g.n > 1 ? ` и&nbsp;ещё&nbsp;${g.n - 1}` : ""}</b>
        <small>${fmtDate(String(g.at).slice(0, 10))} · ${esc(placeName(g.loc))} · ${esc(g.why || "")}</small></span><span class="n">${rub(g.sum)}</span></div>`; }).join("")}</div>` : empty("Потерь в этом месяце не было")}`, { back: true });
  bindDecisions();
}

/* «Финансовая сводка»: the stock's money of the month and, from the computer, the services' */
function viewFin() {
  if (!can("money")) return go("#/");
  const m = ym(), st = monthStats(m), b = boss("boss:month"), bb = budget(), sp = spent(m);
  const r = (t, s, v) => `<div class="sr"><span class="t"><b>${t}</b>${s ? `<small>${s}</small>` : ""}</span><span class="v"><b>${v}</b></span></div>`;
  page("Финансовая сводка", `<div class="mlbl">Склад · ${MON_N[mi(m)]}</div><div class="sum">
      ${r("Запасы сейчас", "на&nbsp;всех складах", bigMoney(stockValue()))}${r("Закупки согласованы", bb ? `из бюджета ${rub(bb)}` : "", bigMoney(sp))}
      ${r("Приход", "поставки на&nbsp;склад", bigMoney(st.recv))}${r("Расход на&nbsp;лечение", "", bigMoney(st.use))}${r("Недостачи и&nbsp;потери", "", bigMoney(st.loss))}</div>
    ${b && b.month === m && b.revenue ? `<div class="mlbl">Услуги · ${MON_N[mi(m)]}</div><div class="sum">${r("Выручка", "счета за&nbsp;услуги", bigMoney(b.revenue))}
      ${r("Себестоимость", "материалы, лаборатория, врач", bigMoney(b.cost_total))}${r("Маржа", b.margin_pct != null ? `${b.margin_pct}&nbsp;%` : "", bigMoney(b.margin))}</div>` : ""}
    <div class="mnote">${ico("info")}<span>Доходы и расходы клиники целиком — в программе: «Бухгалтерия» → «ОПиУ».</span></div>`, { back: true });
}

/* «Отчёты»: what was used, received and written off — this month or the last */
function viewReports() {
  const m = S.repM === "prev" ? prevMonth(ym()) : ym(), use = new Map(), loss = new Map(), sup = new Map();
  for (const x of D.moves) {
    if (String(x.at || "").slice(0, 7) !== m || Number(x.qty) >= 0) continue;
    const t = USE.has(x.kind) ? use : x.kind === "writeoff" || x.kind === "inventory" ? loss : null;
    if (!t) continue;
    const g = t.get(x.material_id) || { q: 0, v: 0 };
    g.q += -x.qty; g.v += -x.qty * mprice(x); t.set(x.material_id, g);
  }
  for (const d of D.docs.values()) if (d.kind === "receipt" && String(d.date || "").slice(0, 7) === m) {
    const k = d.supplier_id || "", g = sup.get(k) || { v: 0, n: 0 };
    g.v += Number(d.total || 0); g.n += 1; sup.set(k, g);
  }
  const top = (mp) => [...mp.entries()].sort((a, b) => b[1].v - a[1].v || b[1].q - a[1].q).slice(0, 15);
  const mrow = ([id, g]) => { const mm = D.mats.get(id) || { name: "?", unit: "" }; return `<div class="row"><span class="t"><b>${mname(mm)}</b><small>${qn(g.q, mm.unit)}</small></span>${can("money") ? `<span class="n">${rub(g.v)}</span>` : ""}</div>`; };
  const sec = (t, l, e) => `<div class="sec">${t}</div>${l.length ? `<div class="list">${l.join("")}</div>` : empty(e)}`;
  page("Отчёты", `<div class="seg2"><button data-m="cur" class="${S.repM === "prev" ? "" : "on"}">${MON_N[mi(ym())]}</button><button data-m="prev" class="${S.repM === "prev" ? "on" : ""}">${MON_N[mi(prevMonth(ym()))]}</button></div>
    ${sec("Расход на лечение", top(use).map(mrow), "Расхода не было")}
    ${sec("Приход по поставщикам", [...sup.entries()].sort((a, b) => b[1].v - a[1].v).map(([k, g]) => `<div class="row"><span class="t"><b>${esc((D.sups.get(k) || {}).name || "Без поставщика")}</b>
      <small>${g.n}&nbsp;${plural(g.n, "поставка", "поставки", "поставок")}</small></span>${can("money") ? `<span class="n">${rub(g.v)}</span>` : ""}</div>`), "Поставок не было")}
    ${sec("Списания и недостачи", top(loss).map(mrow), "Списаний не было")}`, { back: true });
  $$("[data-m]").forEach((b) => (b.onclick = () => { S.repM = b.dataset.m; viewReports(); }));
}

/* «Контроль менеджера»: what the stock's manager has open */
function viewCtl() {
  const rq = openRq(), old = rq[rq.length - 1], wo = waitAps(), lw = low().length, ex = expiring().length, mv = D.moves[0];
  const r = (h, sq, i, t, s, n) => `<a class="row tall" href="${h}"><span class="sq ${sq}">${ico(i)}</span><span class="t"><b>${t}</b><small>${s}</small></span>${n ? `<span class="count hot">${n}</span>` : ico("chevr")}</a>`;
  page("Контроль менеджера", `<div class="list">
    ${r("#/mreq", "", "inbox", "Заявки медсестёр", rq.length ? `Самая давняя — ${whenShort(old.created_at)}` : "Все выданы", rq.length)}
    ${r("#/aps", "warn", "broken", "Списания на проверке", wo.length ? `Первое — ${whenShort(wo[0].created_at)}` : "Ничего не ждёт", wo.length)}
    ${r("#/stock?f=low", "", "low", "Ниже минимума", lw ? "Пора заказывать" : "Всё выше минимума", lw)}
    ${r("#/exp", "warn", "hour", "Сроки годности", `Истекли или истекут за ${SOON} дней`, ex)}
    ${r("#/log", "mut", "clip", "Журнал операций", mv ? `Последняя: ${MOVE[mv.kind] || esc(mv.kind)} · ${whenShort(mv.at)} · ${esc(mv.user_name || "")}` : "Операций ещё не было", 0)}
  </div>`, { back: true });
}

/* 3.25: a position the phone has no screens for yet (no rights of the stock or of the equipment): no error — who they are,
   that their workplace is coming, sign-out. «Проверить снова» asks the cloud again (the director may give a right). */
function viewSoon() {
  const u = S.user || {};
  gate(`${brand()}<div class="soon"><span class="soon-ico">${ico("phone")}</span></div>
    <h1>Ваше рабочее место в телефоне скоро появится</h1>
    <p>Экраны для вашей должности ещё готовятся. Пока всё нужное — в программе на компьютере.</p>
    <div class="who own full"><span class="av">${esc(initials(u.name || u.login))}</span><span class="t"><b>${esc(u.name || u.login || "")}</b>
      <small>${esc([u.role_title || "Сотрудник", S.clinic].filter(Boolean).join(" · "))}</small></span></div>
    <div class="list tk-soon"><a class="row tall" href="#/tasks"><span class="t"><b>Мои задачи</b><small>Поставленные вам — отметьте, когда сделаете</small></span>
      <span class="count ${myTasks().length ? "hot" : ""}">${myTasks().length}</span></a></div>
    <div class="acts one"><button class="btn soft" id="upd">Проверить снова</button><button class="btn ghost" id="out">Выйти</button></div>
    <p class="small muted center">${bound() ? "Это ваш телефон: он открывается вашим ПИН-кодом." : "Выйти — чтобы вошёл другой сотрудник."}
      ${LOCAL ? "" : `Не ваш телефон? <a href="#" id="leave">Отключить его</a>`}</p>`);
  $("#upd").onclick = async () => {
    const b = $("#upd"); b.disabled = true; b.textContent = "Проверяю…";
    try { await whoAmI(); if (desk()) { toast("Доступ появился"); go("#/"); sync(); return; } toast("Пока без изменений"); }
    catch (e) { if (!signedOut(e)) toast(e.net ? "Нет связи" : e.message, true); }
    if (b.isConnected) { b.disabled = false; b.textContent = "Проверить снова"; }
  };
  $("#out").onclick = () => { call("/p/logout", {}, "session").catch(() => {}); S.session = null; LS.del("session"); go("#/pin"); };
  const lv = $("#leave");
  if (lv) lv.onclick = async (e) => {
    e.preventDefault();
    if (!confirm("Отключить этот телефон от клиники? Подключить снова можно своим QR-кодом с компьютера.")) return;
    await call("/p/leave", {}, "device").catch(() => {}); await forget(); route();
  };
}

/* ------------------------------------------------------------------------------------------------ 3.27: «Задачи» */
/* The due's state and label by this phone's clock — the rules of app/staff_tasks.py (due_state, due_label). */
const MON = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"];
function dueState(due) {
  if (!due) return "none";
  const d = String(due).slice(0, 10), t = today();
  if (d < t || (d === t && due.length > 10 && due.slice(11, 16) < hmNow())) return "late";
  return d === t ? "today" : days(d) === 1 ? "tomorrow" : "later";
}
function dueLabel(due) {
  if (!due) return "без срока";
  const d = String(due).slice(0, 10), n = days(d), hm = due.length > 10 ? ` до ${due.slice(11, 16)}` : "";
  if (n < 0) return `просрочено на ${-n} ${plural(-n, "день", "дня", "дней")}`;
  if (n === 0) return "сегодня" + hm;
  if (n === 1) return "завтра" + hm;
  const y = Number(d.slice(0, 4));
  return `${Number(d.slice(8, 10))} ${MON[Number(d.slice(5, 7)) - 1]}${y !== Number(today().slice(0, 4)) ? " " + y : ""}${hm}`;
}
const dueShort = (t) => (t.st === "today" && t.due.length > 10 ? `до ${t.due.slice(11, 16)}` : dueLabel(t.due));  // «От директора · до 12:00»
const nbsp = (s) => esc(s).replace(/ (?=\d)|(?<=\d) /g, "&nbsp;");  // «до&nbsp;12:00», «на&nbsp;2&nbsp;дня»: a number keeps its words
const FROM = { "директор": "директора", "управляющий": "управляющего", "администратор": "администратора", "менеджер склада": "менеджера склада",
  "врач": "врача", "медсестра": "медсестры", "кладовщик": "кладовщика", "ассистент": "ассистента", "главный врач": "главного врача" };
function fromLabel(t) {
  const g = FROM[String(t.created_pos || "").trim().toLowerCase()];
  if (g) return "От " + g;
  const w = String(t.created_name || "").split(/\s+/).filter(Boolean);
  return w.length > 1 ? `Задача от: ${w[0]} ${w[1][0]}.` : w.length ? "Задача от: " + w[0] : "Задача";
}
const fio = (n) => { const w = String(n || "").split(/\s+/).filter(Boolean); return w.length > 1 ? `${w[0]} ${w.slice(1, 3).map((x) => x[0] + ".").join("\u00a0")}` : w[0] || ""; };  // «Фамилия И.&nbsp;О.»
const canAssign = () => ((S.user && S.user.perms) || []).includes("tasks_assign");
const ORDER = { late: 0, today: 1, tomorrow: 2, later: 3, none: 4 };
/* my open tasks, the most urgent first; one marked «Сделано» while offline (in the queue) is not shown again */
function myTasks() {
  const me = myLogin(), dq = new Set(S.queue.filter((q) => q.body.kind === "task_done" && !q.error).map((q) => q.body.id));
  return (D.tasks || []).filter((t) => t.status === "open" && String(t.assignee || "").toLowerCase() === me && !dq.has(t.id))
    .map((t) => ({ ...t, st: dueState(t.due) }))
    .sort((a, b) => ORDER[a.st] - ORDER[b.st] || String(a.due || "9").localeCompare(String(b.due || "9")) || String(a.created_at).localeCompare(String(b.created_at)));
}
async function taskDone(t, btn) {
  if (btn) btn.disabled = true;
  const r = await doOp({ kind: "task_done", id: t.id }, "Сделано: " + t.title).catch((e) => { toast(e.message, true); return null; });
  const x = r && !r.queued && S.rows.get("staff_tasks|" + JSON.stringify([t.id]));
  if (x) { x.row = { ...x.row, status: "done", done_at: r.done_at || stamp(), done_by: myLogin() }; await idbPut("rows", [x]).catch(() => {}); index(); }
  route();
}

/* the tab «Задачи»: mine grouped by the due, each with a big «Сделано»; with the right — «Поставить задачу» and the ones I set */
function viewTasks() {
  const mt = myTasks(), me = myLogin(), wk = new Date(Date.now() - 7 * DAY).toISOString().slice(0, 10);
  const item = (t) => `<div class="tki"><b>${esc(t.title)}</b>${t.details ? `<p>${esc(t.details)}</p>` : ""}
      <div class="tki-meta">${esc(fromLabel(t))} · <span class="tkd d-${t.st}">${nbsp(dueLabel(t.due))}</span></div>
      <button class="tki-done" data-done="${esc(t.id)}">${ico("check")}Сделано</button></div>`;
  let body = canAssign() ? `<a class="btn soft tk-add" href="#/tasks/add">${ico("plus")}Поставить задачу</a>` : "";
  for (const [g, gl] of [["late", "Просрочено"], ["today", "Сегодня"], ["tomorrow", "Завтра"], ["later", "Позже"], ["none", "Без срока"]]) {
    const l = mt.filter((t) => t.st === g);
    if (l.length) body += `<div class="tkg ${g}">${gl}</div>${l.map(item).join("")}`;
  }
  if (!mt.length) body += `<div class="tk-none"><span class="sq ok">${ico("check")}</span><b>Задач нет</b><span>Когда вам поставят задачу, она появится здесь.</span></div>`;
  const done = (D.tasks || []).filter((t) => t.status === "done" && String(t.assignee || "").toLowerCase() === me && String(t.done_at || "") >= wk)
    .sort((a, b) => String(b.done_at).localeCompare(String(a.done_at)));
  if (done.length) body += `<details class="more tk-wk"><summary>Сделано за неделю · ${done.length}</summary><div class="list">${done.map((t) => `<div class="ev"><b>${esc(t.title)}</b>
      <small>${esc(fromLabel(t))} · сделано ${esc(when(t.done_at))}</small></div>`).join("")}</div></details>`;
  if (canAssign()) {
    const mine = (D.tasks || []).filter((t) => String(t.created_by || "").toLowerCase() === me && (t.status === "open" || String(t.updated_at || "") >= wk))
      .sort((a, b) => (a.status === "open" ? 0 : 1) - (b.status === "open" ? 0 : 1) || String(b.created_at).localeCompare(String(a.created_at)));
    const pill = (t) => (t.status === "done" ? '<span class="chip ok">сделано</span>' : t.status === "cancelled" ? '<span class="chip">отменена</span>'
      : dueState(t.due) === "late" ? '<span class="chip bad">просрочено</span>' : '<span class="chip acc">в&nbsp;работе</span>');
    if (mine.length) body += `<div class="sec">Поставленные мной · ${mine.length}</div><div class="list">${mine.map((t) => `<div class="ev tk-set"><b>${esc(t.title)}</b>
        <small>${esc(fio(t.assignee_name) || t.assignee)} · ${nbsp(dueLabel(t.due))}</small>${pill(t)}</div>`).join("")}</div>`;
  }
  page("Задачи", body, { tab: "#/tasks", back: !desk() });
  $$("[data-done]").forEach((b) => (b.onclick = () => { const t = mt.find((x) => x.id === b.dataset.done); if (t) taskDone(t, b); }));
}

/* «Поставить задачу» (the right «Задачи сотрудникам: ставить»): what, to whom (the active employees of /p/people), by when */
const tomorrow = () => { const d = new Date(Date.now() + DAY); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };
const fold = (s) => String(s || "").toLowerCase().replace(/ё/g, "е");
async function viewTaskAdd() {
  if (!canAssign()) return go("#/tasks");
  const f = S.taskForm = S.taskForm || { title: "", details: "", who: "", when: "today", date: "", time: "", q: "" };
  const WHEN = [["today", "Сегодня"], ["tomorrow", "Завтра"], ["none", "Без срока"], ["date", "Дата…"]];
  page("Поставить задачу", `<label class="fld"><span>Что сделать</span><textarea class="inp" id="ttl" rows="2" maxlength="200">${esc(f.title)}</textarea></label>
    <label class="fld"><span>Подробности — необязательно</span><textarea class="inp" id="tdt" rows="2" maxlength="1000">${esc(f.details)}</textarea></label>
    <div class="fld"><span>Кому</span><input class="inp" id="tq" placeholder="Найти сотрудника" autocomplete="off" value="${esc(f.q)}"><div class="tk-pick" id="ppl"><p class="small muted">Загружаю список сотрудников…</p></div></div>
    <div class="fld"><span>Срок</span><div class="tkw" id="when">${WHEN.map(([k, l]) => `<button type="button" data-w="${k}" class="${f.when === k ? "on" : ""}">${l}</button>`).join("")}</div>
      <div class="tkdt"><input class="inp" type="date" id="tdate" aria-label="Дата" value="${esc(f.date)}"${f.when === "date" ? "" : " hidden"}>
        <label class="tktm"${f.when === "none" ? " hidden" : ""}><span>К&nbsp;какому времени</span><input class="inp" type="time" id="ttime" value="${esc(f.time)}"></label></div></div>
    <p class="note">Не пишите данные пациентов — задача уходит в телефон сотрудника.</p>
    <button class="bottombtn" id="tsend">${ico("check")}Поставить задачу</button>`, { back: true, flow: true });
  const keep = () => Object.assign(f, { title: $("#ttl").value, details: $("#tdt").value, q: $("#tq").value, date: $("#tdate").value, time: $("#ttime").value });
  ["#ttl", "#tdt", "#tdate", "#ttime"].forEach((x) => ($(x).oninput = keep));
  $$("[data-w]").forEach((b) => (b.onclick = () => {  // in place: a redraw would jump to the top of the form
    f.when = b.dataset.w;
    $$("[data-w]").forEach((x) => x.classList.toggle("on", x === b));
    $("#tdate").hidden = f.when !== "date"; $(".tktm").hidden = f.when === "none";
    if (f.when === "date") $("#tdate").focus();
  }));
  const draw = () => {
    const box = $("#ppl");
    if (!box) return;
    const q = fold(f.q), list = (S.people || []).filter((p) => p.login !== myLogin() && (!q || fold(p.name).includes(q) || fold(p.role_title).includes(q)));
    box.innerHTML = list.length ? list.map((p) => `<button type="button" class="tk-p${p.login === f.who ? " on" : ""}" data-l="${esc(p.login)}"><span class="av">${esc(initials(p.name))}</span>
        <span class="t"><b>${esc(p.name)}</b><small>${esc(p.role_title || "")}</small></span></button>`).join("")
      : `<p class="small muted">${S.people ? "Никого не нашлось" : "Нет списка сотрудников — нужна связь"}</p>`;
    $$("[data-l]", box).forEach((b) => (b.onclick = () => { f.who = b.dataset.l; draw(); }));
  };
  $("#tq").oninput = () => { keep(); draw(); };
  if (S.people) draw();
  call("/p/people", {}, "session").then((r) => { S.people = r.people || []; draw(); }, (e) => { if (!signedOut(e)) draw(); });
  $("#tsend").onclick = async () => {
    keep();
    const title = f.title.replace(/\s+/g, " ").trim();
    if (!title) return toast("Напишите, что сделать", true);
    if (!f.who) return toast("Выберите, кому поставить задачу", true);
    const day0 = { today: today(), tomorrow: tomorrow(), date: f.date, none: "" }[f.when];
    if (f.when === "date" && !day0) return toast("Выберите дату срока", true);
    const b = $("#tsend"); b.disabled = true;
    const r = await doOp({ kind: "task_add", assignee: f.who, title, details: f.details.trim(), due: day0 ? day0 + (f.time ? " " + f.time : "") : "" },
      "Задача: " + title).catch((e) => { toast(e.message, true); return null; });
    if (r) { S.taskForm = null; go("#/tasks"); } else if (b.isConnected) b.disabled = false;
  };
}

/* ------------------------------------------------------------------------------------------------ scanner */
const FORMATS = ["qr_code", "ean_13", "ean_8", "code_128", "code_39", "code_93", "upc_a", "upc_e", "itf", "data_matrix", "codabar"];
async function detector() {
  if (S.det) return S.det;
  let BD = window.BarcodeDetector, formats = FORMATS;
  if (BD) { try { const f = await BD.getSupportedFormats(); formats = FORMATS.filter((x) => f.includes(x)); if (!formats.length) BD = null; } catch { BD = null; } }
  if (!BD) { BD = (await import(window.DD_SCAN_POLYFILL)).BarcodeDetector; formats = FORMATS; }
  return (S.det = new BD({ formats }));
}
function stopCam() { if (S.stopCam) { S.stopCam(); S.stopCam = null; } }
async function camera(box, onCode) {
  stopCam();
  const v = $("video", box), msg = $(".msg", box);
  let stream, done = false, last = 0;
  try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false }); }
  catch { msg.textContent = "Нет доступа к камере. Разрешите камеру для этого сайта или сфотографируйте код."; return; }
  const halt = () => { done = true; stream.getTracks().forEach((t) => t.stop()); };
  S.stopCam = halt;
  v.srcObject = stream; await v.play().catch(() => {});
  let det = null;
  try { det = await detector(); }
  catch { msg.textContent = navigator.onLine === false || LOCAL ? "Сканер не загрузился: без интернета он работает, если склад со сканером хотя бы раз открывали при интернете. Введите код вручную." : "Сканер не загрузился — введите код вручную."; }
  const tick = async (t) => {
    if (done || !v.isConnected) return halt();
    if (det && t - last > 200 && v.readyState >= 2) {
      last = t;
      try { const r = await det.detect(v); if (r.length && !done) { halt(); S.stopCam = null; navigator.vibrate && navigator.vibrate(40); return onCode(r[0].rawValue); } }
      catch { /* a frame that could not be read */ }
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}
async function fromPhoto(file, onCode) {
  let det;
  try { det = await detector(); }
  catch { return toast(!CAM ? "Код по фото здесь читается только при интернете — введите его вручную" : "Сканер не загрузился — введите код вручную", true); }
  try {
    const img = await createImageBitmap(file), r = await det.detect(img);
    if (r.length) onCode(r[0].rawValue); else toast("На фото не найден код. Снимите ближе и ровнее.", true);
  } catch { toast("Не удалось прочитать фото", true); }
}
/* 3.19: the polyfill and its wasm go into the service worker's cache while there is the internet — so the scanner of an iPhone
   (no BarcodeDetector of its own) works later without it too */
async function warmScanner() {
  if (!CAM || window.BarcodeDetector || !navigator.onLine || !(navigator.serviceWorker && navigator.serviceWorker.controller)) return;
  if (LS.get("warm") === today()) return;
  try {
    const det = await detector(), c = document.createElement("canvas");
    c.width = c.height = 16;
    await det.detect(c);
    LS.set("warm", today());
  } catch { /* the next start tries again */ }
}
// the camera's box; without the camera (http of the clinic's Wi-Fi) — a photo of the code or typing it
const camHtml = () => CAM ? `<div class="cam"><video playsinline muted></video><div class="aim"></div><div class="msg">Наведите на штрихкод или QR-код</div></div>
  <div class="acts cam-acts"><label class="btn ghost">Сфотографировать<input type="file" accept="image/*" capture="environment" hidden></label>
  <button class="btn ghost" data-manual>Ввести вручную</button></div>`
  : `<div class="note">${LOCAL ? "<b>Сканер камерой — в режиме со сканером.</b> Здесь склад открыт по простому адресу, а камеру телефон даёт только защищённой странице."
    : "Камера недоступна в этом браузере."} Сфотографируйте код или введите его вручную.</div>
  <div class="acts"><label class="btn">${ico("cam")}Фото кода<input type="file" accept="image/*" capture="environment" hidden></label>
  <button class="btn ghost" data-manual>Ввести вручную</button></div>`;
function bindCam(el, onCode) {
  if (CAM) camera($(".cam", el), onCode);
  $("input[type=file]", el).onchange = (e) => e.target.files[0] && fromPhoto(e.target.files[0], onCode);
  $("[data-manual]", el).onclick = () => { const c = prompt("Штрихкод, инвентарный номер или код материала"); if (c && c.trim()) onCode(c.trim()); };
}

/* what a code is: a label link /e/<инв. №> or /m/<номер материала>, a barcode of a material, an inventory number,
   the number or the code of a material */
function resolve(code) {
  const s = String(code).trim(), m = s.match(/\/e\/([^/?#\s]+)/), mm = s.match(/\/m\/([^/?#\s]+)/);
  if (mm) { const n = D.num.get(decodeURIComponent(mm[1]).toUpperCase()); return n ? { t: "m", id: n } : null; }
  const inv = m ? decodeURIComponent(m[1]) : s;
  if (D.inv.has(inv)) return { t: "e", id: D.inv.get(inv) };
  if (D.num.has(s.toUpperCase())) return { t: "m", id: D.num.get(s.toUpperCase()) };
  if (D.bar.has(s)) return { t: "m", id: D.bar.get(s) };
  const byCode = activeMats().find((x) => x.code && String(x.code).toLowerCase() === s.toLowerCase());
  if (byCode) return { t: "m", id: byCode.id };
  const bySerial = [...D.eq.values()].find((e) => e.serial && e.serial === s);
  return bySerial ? { t: "e", id: bySerial.id } : null;
}
function viewScan() {
  page("Сканер", camHtml() + (CAM ? `<p class="small muted">Код читается сам. Если камера не видит код — сфотографируйте его или введите номер вручную.</p>` : scannerHelp()), { tab: "#/scan" });
  bindCam(app, found);
}
function found(code) {
  if (!LOCAL && /\/j\/?#[A-Za-z0-9-]{20,30}$/.test(String(code).trim()) && joinCode(code)) return;  // 3.32.2: a personal QR
  const r = resolve(code);
  if (r) return go(`#/w/${r.t}/${encodeURIComponent(r.id)}`);  // 3.31 «Что сделать?» (it opens the card when there is nothing else)
  const own = `#/inv/${encodeURIComponent(code)}`;  // its own address, so a redraw after a sync keeps this screen
  if (location.hash !== own) return go(own);
  page("Код не найден", `<div class="tag"><div class="code">${esc(code)}</div><h2>Такого кода нет в справочнике</h2>
      <p>Это не штрихкод материала и не этикетка оборудования клиники.</p></div>
    ${can("newmat") ? `<a class="btn" href="#/newmat?bar=${encodeURIComponent(code)}">${ico("cam")}Новый материал по фото</a>` : ""}
    ${can("barcode") ? `<button class="btn ${can("newmat") ? "soft" : ""}" id="bind">Привязать к материалу</button>` : `<div class="note">Привязать штрихкод к материалу может менеджер склада.</div>`}
    <div class="acts"><a class="btn ghost" href="#/scan">Сканировать ещё</a><a class="btn ghost" href="#/stock">Найти в списке</a></div>`, { back: true });
  const b = $("#bind");
  if (b) b.onclick = () => pickMaterial("", async (mid) => {
    try { await doOp({ kind: "barcode", id: mid, barcode: code }, "Штрихкод"); go(`#/m/${encodeURIComponent(mid)}`); } catch (e) { toast(e.message, true); }
  });
}

/* ------------------------------------------------------------------------------------------------ 3.32: a new material by a photo */
/* «Новый материал по фото» (stock_edit — the stock manager, the управляющий, the director): the photo of a package goes to the
   clinic's computer — on its Wi-Fi straight to it, over the internet through the cloud's queue — which reads it (Windows OCR, then
   the program's own AI) and answers a draft of the card. The fields fill as the answer comes, what the person typed stays theirs;
   «Похоже, уже есть» when the list has the barcode or the name; «Принять сразу» receives the package in hand. Nothing waits for the
   reading: the card can be filled and added by hand, the photo becomes its photo. */
const NM_UNITS = ["шт", "уп", "мл", "г", "фл", "амп", "карп", "набор", "пара", "м"];
const NM_F = ["name", "manufacturer", "form", "unit", "category", "barcode", "description", "shelf_life", "storage"];
const NM_SIDE = 1600, NM_POLL = 1500, NM_GIVEUP = 4 * 60 * 1000;
const nmNew = (bar) => ({ op: opId(), rid: "", st: "start", f: { unit: "шт", barcode: bar || "" }, mine: new Set(bar ? ["barcode"] : []),
  got: new Set(), qty: 0, img: "", data: "", note: "", done: false, sent: false });
const nmKey = (s) => fold(s).replace(/[^a-zа-я0-9]/g, "");
const nmExp = (s) => (/^\d{4}-\d\d$/.test(s || "") ? `${s.slice(5, 7)}.${s.slice(0, 4)}` : /^\d{4}-\d\d-\d\d$/.test(s || "") ? fmtDate(s) : s || "");
function nmCats(cur) {  // the clinic's own categories, the most used first, and the one read on the package
  const n = new Map();
  activeMats().forEach((m) => m.category && n.set(m.category, (n.get(m.category) || 0) + 1));
  const l = [...n].sort((a, b) => b[1] - a[1]).map(([c]) => c).slice(0, 5);
  if (cur && !l.includes(cur)) l.unshift(cur);
  return l;
}
function nmSimilar(f) {  // the cards it may be already: the same barcode; the first word of the name (4+ letters)
  const bar = String(f.barcode || "").trim(), w = fold(f.name).match(/[a-zа-я]{4,}/), mk = nmKey(f.manufacturer), out = [];
  for (const m of activeMats()) {
    if (bar && m.barcode === bar) out.unshift({ m, why: "тот же штрихкод" });
    else if (w && fold(m.name).includes(w[0])) out.push({ m, why: mk && nmKey(m.manufacturer) === mk ? "тот же производитель" : "похожее название" });
  }
  return out.slice(0, 2);
}
function viewNewMat(qs) {
  if (!can("newmat")) return page("Нет доступа", empty("У вашей должности нет на это права", "Новые материалы добавляет менеджер склада."), { back: true });
  const bar = qs.get("bar") || "";
  if (!S.nm || (bar && S.nm.st === "start" && S.nm.f.barcode !== bar)) S.nm = nmNew(bar);
  const N = S.nm;
  if (!N.hello) {  // the screen is open: the computers of the clinic look for its photo every few seconds now, not once a minute
    N.hello = true;
    call("/p/recog_hello", {}, "session").then((r) => { N.ready = r.ready !== false; }, () => {});
  }
  if (N.st === "start") return nmStart(N);
  nmForm(N);
  if (N.st === "wait") nmPoll(N);
}
const nmPick = (cap, cls, label, icon) => `<label class="${cls}">${icon ? ico(icon) : ""}${label}<input type="file" accept="image/*"${cap ? ' capture="environment"' : ""} hidden data-nmph></label>`;
function nmStart(N) {
  page("", `${shTop("Новый материал", "по фото упаковки")}
    <label class="mp-box"><span class="big">${ico("cam")}</span><b>Сфотографируйте упаковку</b><small>Чтобы в кадре были название, фасовка и&nbsp;штрихкод</small><input type="file" accept="image/*" capture="environment" hidden data-nmph></label>
    <div class="acts ph-acts">${nmPick(true, "btn", "Сфотографировать", "cam")}${nmPick(false, "btn ghost", "Из галереи", "pic")}</div>
    <p class="nm-hint">Компьютер клиники прочитает название, производителя и фасовку — вы проверите и добавите материал.</p>
    <a class="mrow" href="#/newmat" id="nmhand"><span class="sq mut">${ico("pen")}</span><span class="t"><b>Заполнить без фото</b><small>Ввести название самому</small></span>${ico("chevr")}</a>`,
  { bare: true, notabs: true });
  nmBindPhoto(N);
  $("#nmhand").onclick = (e) => { e.preventDefault(); N.st = "form"; nmForm(N); };
}
function nmBindPhoto(N) {
  $$("[data-nmph]").forEach((inp) => (inp.onchange = () => { const f = inp.files && inp.files[0]; inp.value = ""; if (f) nmPhoto(N, f); }));
}
async function nmPhoto(N, file) {
  let ph;
  try { ph = await shrink(file, NM_SIDE); } catch (e) { return toast(e.message, true); }
  clearTimeout(N.timer);
  Object.assign(N, { data: ph.data, img: "data:image/jpeg;base64," + ph.data, st: "wait", rid: opId(), t0: Date.now(), note: "", done: false, sent: false });
  N.got = new Set();
  nmForm(N);
  try {
    const r = await call("/p/recog", { op: N.rid, data: N.data, barcode: N.f.barcode || "" }, "session");
    N.ready = r.ready !== false; N.sent = true;
    if (S.nm === N) nmPoll(N);
  } catch (e) {
    if (signedOut(e)) return;
    N.st = "form";
    N.note = e.net ? `${LOCAL ? "Нет связи с компьютером клиники" : "Нет связи"} — заполните поля сами, фото сохранится в карточке.` : e.message;
    nmDraw(N);
  }
}
function nmPoll(N) {
  clearTimeout(N.timer);
  N.timer = setTimeout(async () => {
    if (S.nm !== N || N.st !== "wait" || !/^#\/newmat/.test(location.hash)) return;  // (back on the screen, it asks again)
    let r;
    try { r = await call("/p/recog_get", { id: N.rid }, "session"); }
    catch (e) {
      if (signedOut(e)) return;
      if (e.status === 404) { N.st = "form"; N.sent = false; N.note = e.message; nmDraw(N); return; }
      return nmPoll(N);  // no network a moment: it asks again
    }
    if (S.nm !== N) return;
    N.ready = r.ready !== false;
    if (r.result) nmFill(N, r.result);
    if (r.status === "done") {
      N.st = "form"; N.done = true;
      if (!N.got.size) N.note = "Не удалось прочитать упаковку — заполните поля сами. Фото сохранится в карточке.";
    } else if (Date.now() - N.t0 > NM_GIVEUP) {
      N.st = "form"; N.note = "Компьютер клиники не прочитал фото — заполните поля сами. Фото сохранится в карточке.";
    }
    nmDraw(N);
    if (N.st === "wait") nmPoll(N);
  }, NM_POLL);
}
function nmFill(N, res) {  // what was read, into the fields the person has not touched
  const f = res.fields || {};
  for (const k of [...NM_F, "expires", "lot"]) if (f[k] && !N.mine.has(k)) { N.f[k] = String(f[k]); N.got.add(k); }
}
const nmAi = (k) => `<i class="nm-ai" data-ai="${k}" hidden title="распознано">${ico("check")}</i>`;
const nmFld = (k, label, input) => `<label class="fld"><span>${label}${nmAi(k)}</span>${input}</label>`;
function nmForm(N) {
  const rec = can("receive");
  page("", `${shTop("Новый материал", N.img ? "по фото упаковки" : "без фото")}
    <div class="nm">
    ${N.img ? `<div class="mp-shot"><img src="${N.img}" alt="Фото упаковки">${nmPick(true, "mp-again", "Переснять", "cam")}
      <div class="mp-wait" id="nmwait" hidden><b><span class="mp-spin"></span>Читаю упаковку…</b><small id="nmwhy"></small><div class="mp-bar"><i></i></div></div></div>` : ""}
    <div id="nmst"></div><div id="nmsim"></div>
    ${nmFld("name", "Название", `<textarea class="inp big nm-name" data-k="name" rows="1" maxlength="200" placeholder="Например: Флоурест A2, композит текучий"></textarea>`)}
    ${nmFld("manufacturer", "Производитель", `<input class="inp" data-k="manufacturer" maxlength="120">`)}
    <div class="nm-2">${nmFld("form", "Фасовка", `<input class="inp" data-k="form" maxlength="120" placeholder="2 шприца по 2 г">`)}
      ${nmFld("unit", "Учёт в", `<select class="inp" data-k="unit"></select>`)}</div>
    <div class="fld"><span>Категория${nmAi("category")}</span><div class="seg nm-segw" id="nmcat"></div></div>
    <div class="fld"><span>Штрихкод${nmAi("barcode")}</span><div class="nm-bar"><input class="inp" data-k="barcode" maxlength="60" inputmode="numeric" aria-label="Штрихкод">
      <button class="sc" id="nmscan" aria-label="Сканировать штрихкод">${ico("scan")}</button></div></div>
    ${rec ? `<div class="nm-qty"><div class="row1"><span class="t"><b>Принять сразу</b><small id="nmlot"></small></span>
      <span class="ostep"><button data-q="-1" aria-label="Меньше">${ico("minus")}</button><b id="nmq">0</b><button class="plus" data-q="1" aria-label="Больше">${ico("plus")}</button></span></div>
      <div class="nm-2" id="nmexp" hidden>${nmFld("expires", "Годен до", `<input class="inp" data-k="expires" maxlength="10" placeholder="06.2028">`)}
        ${nmFld("lot", "Серия", `<input class="inp" data-k="lot" maxlength="40">`)}</div></div>` : ""}
    </div>
    <button class="bottombtn" id="nmadd">${ico("check")}Добавить материал</button>`, { bare: true, notabs: true, flow: true });
  nmBindPhoto(N);
  $$("[data-k]").forEach((x) => {
    if (x.tagName === "TEXTAREA") x.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); x.blur(); } };  // one line
    x.oninput = x.onchange = () => {
      const k = x.dataset.k;
      if (x.tagName === "TEXTAREA" && /\n/.test(x.value)) x.value = x.value.replace(/\s*\n\s*/g, " ");
      N.f[k] = x.value; N.mine.add(k); N.got.delete(k);
      nmDraw(N, x);
    };
  });
  $("#nmscan").onclick = () => sheet(`<h3>Наведите камеру на штрихкод</h3>${camHtml()}<button class="btn ghost" data-close>Отмена</button>`, (el, close) =>
    bindCam(el, (code) => { close(); N.f.barcode = code; N.mine.add("barcode"); N.got.delete("barcode"); nmDraw(N); }));
  $$("[data-q]").forEach((b) => (b.onclick = () => { N.qty = Math.max(0, N.qty + Number(b.dataset.q)); nmDraw(N); }));
  $("#nmadd").onclick = () => nmAdd(N);
  nmDraw(N);
}
/* in place: the values (never the one being typed in), the marks of what was read, the state, the similar cards */
function nmDraw(N, typing) {
  if (!$("#nmadd")) return;
  const w = N.st === "wait";
  $$("[data-k]").forEach((x) => {
    const k = x.dataset.k;
    if (k === "unit") {
      const u = N.f.unit || "шт", l = NM_UNITS.includes(u) ? NM_UNITS : [u, ...NM_UNITS];
      if (x.options.length !== l.length) x.innerHTML = l.map((v) => `<option>${esc(v)}</option>`).join("");
      x.value = u;
    } else if (x !== typing && x !== document.activeElement) x.value = k === "expires" ? nmExp(N.f[k]) : N.f[k] || "";
    x.classList.toggle("skel", w && !x.value);
    if (x.tagName === "TEXTAREA") { x.style.height = "auto"; x.style.height = x.scrollHeight + 2 + "px"; }  // the whole name shows
  });
  $$("[data-ai]").forEach((i) => (i.hidden = !N.got.has(i.dataset.ai)));
  const cats = nmCats(N.f.category);
  $("#nmcat").innerHTML = cats.map((c) => `<button type="button" data-cat="${esc(c)}" class="${c === N.f.category ? "on" : ""}">${esc(c)}</button>`).join("")
    + `<button type="button" data-cat="">${cats.length ? "Другая…" : "Указать…"}</button>`;
  $$("[data-cat]").forEach((b) => (b.onclick = () => {
    let c = b.dataset.cat;
    if (!c) { c = (prompt("Категория материала", N.f.category || "") || "").trim(); if (!c) return; }
    N.f.category = N.f.category === c && b.dataset.cat ? "" : c; N.mine.add("category"); N.got.delete("category"); nmDraw(N);
  }));
  const wait = $("#nmwait");
  if (wait) {
    wait.hidden = !w;
    $("#nmwhy").textContent = N.ready === false ? "Компьютер клиники сейчас не на связи — фото прочитается, когда он включится. Поля можно заполнять самому."
      : "Обычно до минуты. Поля можно заполнять самому.";
  }
  $("#nmst").innerHTML = N.note ? `<div class="mp-ok warn">${ico("alert")}<span>${esc(N.note)}</span></div>`
    : N.done && N.got.size ? `<div class="mp-ok">${ico("check")}<span>Распознано — поля с галочкой. Проверьте.</span></div>`
    : w && N.got.size ? `<div class="mp-ok">${ico("check")}<span>Текст прочитан — уточняю…</span></div>` : "";
  const sim = nmSimilar(N.f);
  $("#nmsim").innerHTML = sim.length ? `<div class="nm-lbl">Похоже, уже есть в справочнике</div>${sim.map(({ m, why }) => `<div class="nm-sim"><span class="th">${matPic(m)}</span>
      <span class="t"><b>${mname(m)}</b><small>${esc(m.number || m.code || "")}${m.number || m.code ? " · " : ""}<span class="why">${why}</span></small></span>
      <button type="button" data-same="${esc(m.id)}">Это он</button></div>`).join("")}<div class="nm-lbl">Или это новый материал</div>` : "";
  $$("[data-same]").forEach((b) => (b.onclick = () => nmSame(N, b.dataset.same)));
  const q = $("#nmq");
  if (q) {
    q.textContent = N.qty;
    $("#nmexp").hidden = !N.qty;
    $("#nmlot").innerHTML = N.f.expires || N.f.lot ? [N.f.expires ? `Годен до&nbsp;${esc(nmExp(N.f.expires))}` : "", N.f.lot ? `серия&nbsp;${esc(N.f.lot)}` : ""].filter(Boolean).join(" · ")
      : "Если упаковка уже у вас — сколько принять на склад";
  }
  const b = $("#nmadd");
  b.disabled = !String(N.f.name || "").trim() || !!N.busy;
  b.innerHTML = N.busy ? "Добавляю…" : `${ico("check")}${N.qty ? `Добавить и принять ${N.qty}&nbsp;${esc(N.f.unit || "шт")}` : "Добавить материал"}`;
}
async function nmSame(N, mid) {  // «Это он»: the barcode goes to that card if it has none, and its card opens
  const m = D.mats.get(mid), bar = String(N.f.barcode || "").trim();
  clearTimeout(N.timer); S.nm = null;
  if (m && bar && !m.barcode && can("barcode")) { try { await doOp({ kind: "barcode", id: mid, barcode: bar }, "Штрихкод"); } catch (e) { toast(e.message, true); } }
  location.replace(`#/m/${encodeURIComponent(mid)}`);
}
async function nmAdd(N) {
  const f = N.f, name = String(f.name || "").trim();
  if (!name) return toast("Укажите название материала", true);
  const body = { kind: "material_new", op: N.op, taken_at: stamp() };
  NM_F.forEach((k) => { body[k] = String(f[k] || "").trim(); });
  if (N.sent) body.recog = N.rid; else if (N.data) body.data = N.data;  // the photo already sent for reading, or this one
  if (N.qty > 0) Object.assign(body, { qty: N.qty, expires: nmExp(f.expires), lot: String(f.lot || "").trim() });
  N.busy = true; nmDraw(N);
  try {
    const r = await doOp(body, `Новый материал: ${name}`);
    if (!r) return;
    clearTimeout(N.timer); S.nm = null;
    if (r.queued) return location.replace("#/");
    for (let i = 0; i < 25 && !D.mats.has(r.id); i++) { await new Promise((ok) => setTimeout(ok, 400)); if (!S.syncing) await sync(); }  // its row comes with the next pull
    location.replace(D.mats.has(r.id) ? `#/m/${encodeURIComponent(r.id)}` : "#/");
  } catch (e) { toast(e.message, true); }
  finally { N.busy = false; if (S.nm === N) nmDraw(N); }
}

/* ------------------------------------------------------------------------------------------------ materials */
function matRow(m, loc) {
  const t = loc === undefined ? total(m.id) : at(m.id, loc), lowq = Number(m.min_qty) > 0 && total(m.id) < Number(m.min_qty);
  return `<a class="row" href="#/m/${encodeURIComponent(m.id)}"><span class="t"><b>${mname(m)}</b><small>${esc([m.code, m.category].filter(Boolean).join(" · "))}</small></span>
    <span class="n${lowq ? " c-warn" : ""}">${qty(t)} <small>${esc(m.unit || "")}</small></span></a>`;
}
function viewStock(qs) {
  const f = qs.get("f") || "", term = (S.term || "").toLowerCase(), loc = qs.has("loc") ? qs.get("loc") || "" : undefined;
  let list = loc !== undefined ? activeMats().filter((m) => at(m.id, loc) > 0) : f === "low" ? low() : activeMats();
  if (term) list = list.filter((m) => [m.name, m.code, m.barcode, m.category].some((x) => String(x || "").toLowerCase().includes(term)));
  const seg = loc !== undefined ? `<p class="small muted my10">${esc(placeName(loc))} · что сейчас лежит здесь</p>`
    : `<div class="seg my10"><button data-f="" class="${f ? "" : "on"}">Все</button><button data-f="low" class="${f === "low" ? "on" : ""}">Ниже минимума</button>
      <button data-f="exp">Сроки</button></div>`;
  page(loc === undefined ? "Склад" : nurse() || doctor() ? "Материалы кабинета" : placeName(loc), `<input id="q" class="inp" type="search" placeholder="Название, код или штрихкод" value="${esc(S.term || "")}">
    ${seg}
    ${list.length ? `<div class="list">${list.slice(0, 300).map((m) => matRow(m, loc)).join("")}</div>` : empty(loc !== undefined && !term ? "Здесь пока ничего нет" : f === "low" ? "Всё выше минимума" : "Ничего не найдено", term ? "Проверьте название или отсканируйте штрихкод." : "")}
    ${loc === undefined && can("newmat") && (term || !f) ? `<a class="mrow mt10" href="#/newmat"><span class="sq ok">${ico("cam")}</span><span class="t"><b>${term && !list.length ? "Добавить новый материал" : "Нет нужного материала?"}</b><small>По фото упаковки — карточка в справочник</small></span>${ico("chevr")}</a>` : ""}`,
    loc !== undefined ? { back: true } : { tab: "#/stock" });
  const q = $("#q");
  q.oninput = () => { S.term = q.value; clearTimeout(S.tq); S.tq = setTimeout(() => { viewStock(qs); const n = $("#q"); n.focus(); n.setSelectionRange(n.value.length, n.value.length); }, 250); };
  $$("[data-f]").forEach((b) => (b.onclick = () => go(b.dataset.f === "exp" ? "#/exp" : b.dataset.f ? "#/stock?f=low" : "#/stock")));
}
const MOVE = { service: "Расход по приёмам", consume: "Расход", receipt: "Приход", writeoff: "Списание", transfer: "Перемещение", inventory: "Инвентаризация", adjust: "Корректировка", visit: "Расход в приёме", opening: "Начальный остаток" };
function viewMaterial(id) {
  const m = D.mats.get(id);
  if (!m) return page("Материал", empty("Материал не найден", "Обновите данные в профиле."), { back: true });
  const t = total(id), ll = lotsOf(id), by = places().map((p) => ({ ...p, q: at(id, p.id) })).filter((p) => p.q);
  const mv = D.moves.filter((x) => x.material_id === id).slice(0, 12);
  const lotState = (g) => !g.expires ? "" : g.state === "expired" ? `<span class="chip bad">истёк ${-g.days} ${plural(-g.days, "день", "дня", "дней")} назад</span>`
    : g.state === "soon" ? `<span class="chip warn">${g.days ? `через ${g.days} ${plural(g.days, "день", "дня", "дней")}` : "сегодня последний день"}</span>` : `<span class="chip ok">годен</span>`;
  const act = (h, l) => `<a class="btn soft" href="${h}">${l}</a>`;
  const ref = `?m=${encodeURIComponent(id)}`;
  page("Материал", `<div class="tag"><div class="code">${esc([m.code, m.barcode].filter(Boolean).join(" · ") || "без кода")}</div><h2>${mname(m)}</h2>
      <p>${esc([m.category, m.unit].filter(Boolean).join(" · "))}</p>
      <div class="big"><b class="${Number(m.min_qty) > 0 && t < Number(m.min_qty) ? "c-warn" : ""}">${qty(t)}</b><span>${esc(m.unit || "")} на складе${Number(m.min_qty) > 0 ? ` · минимум ${qty(m.min_qty)}` : ""}</span></div></div>
    <div class="acts">${can("use") ? (nurse() || doctor() ? act(`#/use?m=${encodeURIComponent(id)}`, "Записать расход") : act("#/do/use" + ref, "Расход")) : ""}${can("use") ? act("#/do/writeoff" + ref, "Списать") : ""}
      ${can("receive") ? act("#/do/receive" + ref, "Приход") : ""}${can("request") ? act((doctor() ? "#/order" : "#/do/request") + ref, "В заявку") : ""}
      ${can("transfer") ? act("#/do/transfer" + ref, "Выдать в кабинет") : ""}${can("barcode") ? `<button class="btn ghost" id="bar">${m.barcode ? "Заменить штрихкод" : "Привязать штрихкод"}</button>` : ""}</div>
    ${can("photo_mat") && Number(m.active ?? 1) ? photoBlock(S.photos.filter((p) => p.mid === id), "Фото материала") : ""}
    ${mediaBlock("m", m)}
    ${by.length > 1 || (by[0] && by[0].id) ? `<div class="sec">По местам</div><div class="list">${by.map((p) => `<div class="row"><span class="t"><b>${esc(p.name)}</b></span><span class="n">${qty(p.q)} <small>${esc(m.unit || "")}</small></span></div>`).join("")}</div>` : ""}
    <div class="sec">Партии и сроки</div>
    ${ll.lots.length ? `<div class="list">${ll.lots.filter((g) => g.left > 0).map((g) => `<div class="row"><span class="t"><b>${esc(g.lot || "без номера")}${g.expires ? " · до " + fmtDate(g.expires) : ""}</b>
      <small>${esc([g.received && fmtDate(g.received), g.doc && "№ " + g.doc, g.supplier].filter(Boolean).join(" · "))}</small></span>${lotState(g)}<span class="n">${qty(g.left)}</span></div>`).join("")}
      ${ll.noLot > 0 ? `<div class="row"><span class="t"><b>Без партии</b><small>приходы без срока, начальный остаток</small></span><span class="n">${qty(ll.noLot)}</span></div>` : ""}</div>
      <p class="small muted">Расходуется сначала то, что истекает раньше.</p>` : empty("Партий нет", "Номер партии и срок годности указываются при приходе.")}
    <div class="sec">Движение</div>
    ${mv.length ? `<div class="list">${mv.map((x) => `<div class="row"><span class="t"><b>${MOVE[x.kind] || esc(x.kind)}${x.reason && x.kind !== "receipt" ? " · " + esc(x.reason) : ""}</b>
      <small>${fmtDate((x.at || "").slice(0, 10))} · ${esc(placeName(x.location_id))} · ${esc(x.user_name || "")}</small></span>
      <span class="n ${x.qty > 0 ? "c-ok" : "c-ink2"}">${x.qty > 0 ? "+" : ""}${qty(x.qty)}</span></div>`).join("")}</div>` : empty("Движений ещё не было")}
    ${can("money") && m.price ? `<p class="small muted">Цена по последней закупке: ${money(m.price)}</p>` : ""}`, { back: true });
  $$("[data-ph]").forEach((inp) => (inp.onchange = () => { const f = inp.files && inp.files[0]; inp.value = ""; if (f) sendPhoto(matTarget(m), f); }));
  bindMedia("m", m);  // 3.33: its videos and instructions
  const b = $("#bar");
  if (b) b.onclick = () => sheet(`<h3>Отсканируйте штрихкод упаковки</h3>${camHtml()}<button class="btn ghost" data-close>Отмена</button>`, (el, close) =>
    bindCam(el, async (code) => { close(); try { await doOp({ kind: "barcode", id, barcode: code }, "Штрихкод"); } catch (e) { toast(e.message, true); } }));
}
function viewExp() {
  const list = expiring();
  page("Сроки годности", list.length ? `<div class="list">${list.map((g) => `<a class="row" href="#/m/${encodeURIComponent(g.m.id)}"><span class="t"><b>${esc(g.m.name)}</b>
    <small>партия ${esc(g.lot || "—")} · годен до ${fmtDate(g.expires)}</small></span><span class="chip ${g.state === "expired" ? "bad" : "warn"}">${g.days < 0 ? "истёк" : g.days + " дн."}</span>
    <span class="n">${qty(g.left)}</span></a>`).join("")}</div>
    ${can("use") ? `<p class="small muted">Просроченное списывается с причиной «Истёк срок годности» — откройте материал и нажмите «Списать».</p>` : ""}`
    : empty("Со сроками всё в порядке", `Нет партий, которые истекли или истекут за ${SOON} дней.`), { back: true });
}

/* the picker of a material for a form: search or scan */
function pickMaterial(loc, onPick) {
  sheet(`<h3>Материал</h3><input class="inp" type="search" id="pq" placeholder="Название, код или штрихкод">
    <div class="acts"><button class="btn ghost" id="pscan">Сканировать</button><button class="btn ghost" data-close>Отмена</button></div>
    <div id="pcam"></div><div class="list" id="pl"></div>`, (el, close) => {
    const draw = () => {
      const t = $("#pq", el).value.toLowerCase();
      const l = activeMats().filter((m) => !t || [m.name, m.code, m.barcode].some((x) => String(x || "").toLowerCase().includes(t))).slice(0, 80);
      $("#pl", el).innerHTML = l.map((m) => `<button class="row" data-m="${esc(m.id)}"><span class="t"><b>${mname(m)}</b><small>${esc(m.code || "")}</small></span>
        <span class="n">${qty(loc === null ? total(m.id) : at(m.id, loc))} <small>${esc(m.unit || "")}</small></span></button>`).join("") || '<div class="empty">Ничего не найдено</div>';
      $$("[data-m]", el).forEach((b) => (b.onclick = () => { close(); onPick(b.dataset.m); }));
    };
    $("#pq", el).oninput = draw; draw();
    $("#pscan", el).onclick = () => {
      $("#pcam", el).innerHTML = camHtml();
      bindCam($("#pcam", el), (code) => { const r = resolve(code); if (r && r.t === "m") { close(); onPick(r.id); } else toast(`Код ${code} не найден среди материалов`, true); });
    };
  });
}

/* ------------------------------------------------------------------------------------------------ operation forms */
const FORMS = {
  use: { title: "Расход в лечении", btn: "Списать расход", loc: "location_id" },
  writeoff: { title: "Списание", btn: "Списать", loc: "location_id" },
  receive: { title: "Приход поставки", btn: "Принять поставку", loc: "location_id" },
  request: { title: "Заявка на склад", btn: "Отправить заявку", loc: "location_id" },
  transfer: { title: "Выдать в кабинет", btn: "Выдать", loc: "from_id" },
};
const REASONS = ["Брак", "Истёк срок годности", "Повреждено", "Утеряно"];
function viewForm(kind, qs) {
  const cfg = FORMS[kind];
  const need = { use: "use", writeoff: "use", receive: "receive", request: "request", transfer: "transfer" }[kind];
  if (!cfg || !can(need)) return page("Нет доступа", empty("У вашей должности нет на это права"), { back: true });
  let F = S.form;
  if (!F || F.kind !== kind || qs.get("new")) {
    F = S.form = { kind, lines: [], location_id: "", from_id: "", to_id: "", reason: "", comment: "", priority: "normal", need_date: "", number: "", supplier_id: "", request_ids: [] };
    if (qs.get("m")) F.lines.push({ material_id: qs.get("m"), qty: kind === "receive" ? "" : 1 });
    for (const [q, k] of [["loc", "location_id"], ["from", "from_id"], ["to", "to_id"]]) if (qs.has(q)) F[k] = qs.get(q) || "";  // 3.26: the nurse's cabinet
    if (qs.get("rq")) {
      const r = D.reqs.find((x) => x.id === qs.get("rq"));
      if (r) {
        let rl = [], iss = {};
        try { rl = JSON.parse(r.lines || "[]"); iss = JSON.parse(r.issued || "{}") || {}; } catch { /* broken JSON */ }
        F.to_id = r.location_id || ""; F.request_ids = [r.id]; F.comment = `По заявке № ${r.number || ""}`;
        F.lines = rl.map((l) => ({ material_id: l.material_id, qty: q3(Math.max(0, Number(l.qty) - Number(iss[l.material_id] || 0))) })).filter((l) => l.qty > 0);
      }
    }
    if (kind === "transfer" && !F.to_id && !qs.has("to")) { const c = places().find((p) => p.id); F.to_id = c ? c.id : ""; }
  }
  // 3.26: the nurse's words for the same forms
  const nt = nurse() || doctor() ? { writeoff: ["Испорчено или просрочено", "Отправить на списание"], request: ["Заказать материалы", "Отправить заявку"],
    use: ["Записать расход", "Записать"], transfer: F.to_id ? ["Взять со склада", "Взять в кабинет"] : ["Вернуть на склад", "Вернуть на склад"] }[kind] : null;
  const title = nt ? nt[0] : cfg.title, btnText = nt ? nt[1] : cfg.btn;
  const P = places(), src = kind === "transfer" ? F.from_id : F.location_id;
  const sel = (name, val, list) => `<select class="inp" data-f="${name}">${list.map((p) => `<option value="${esc(p.id)}" ${p.id === val ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select>`;
  const lineHtml = (l, i) => {
    const m = D.mats.get(l.material_id) || { name: "?", unit: "" }, have = at(l.material_id, src);
    const over = kind !== "receive" && kind !== "request" && Number(l.qty) > have;
    return `<div class="line"><span><b>${mname(m)}</b><small class="${over ? "c-bad" : ""}">${kind === "receive" ? "сейчас " + qty(total(l.material_id), m.unit) : "в наличии " + qty(have, m.unit)}</small></span>
      <input class="inp" inputmode="decimal" data-l="${i}" data-k="qty" value="${esc(l.qty)}" placeholder="кол-во" aria-label="Количество">
      <button class="x" data-del="${i}" aria-label="Убрать">×</button>
      ${kind === "receive" ? `<div class="more"><input class="inp" inputmode="decimal" data-l="${i}" data-k="price" value="${esc(l.price ?? "")}" placeholder="цена, ₽">
        <input class="inp" data-l="${i}" data-k="lot" value="${esc(l.lot || "")}" placeholder="партия"><input class="inp" data-l="${i}" data-k="expires" value="${esc(l.expires || "")}" placeholder="годен до"></div>` : ""}</div>`;
  };
  page(title, `
    ${kind === "transfer" ? `<label class="fld"><span>Откуда</span>${sel("from_id", F.from_id, P)}</label><label class="fld"><span>Куда</span>${sel("to_id", F.to_id, P)}</label>`
      : `<label class="fld"><span>${kind === "request" ? "Для кабинета" : kind === "receive" ? "Куда принять" : "Откуда"}</span>${sel("location_id", F.location_id, P)}</label>`}
    ${kind === "receive" ? `<label class="fld"><span>Поставщик</span><select class="inp" data-f="supplier_id"><option value="">— не указан —</option>${[...D.sups.values()].filter((s) => Number(s.active ?? 1))
      .map((s) => `<option value="${esc(s.id)}" ${s.id === F.supplier_id ? "selected" : ""}>${esc(s.name)}</option>`).join("")}</select></label>
      <label class="fld"><span>Номер накладной</span><input class="inp" data-f="number" value="${esc(F.number)}"></label>` : ""}
    ${kind === "writeoff" ? `<div class="fld"><span>Причина</span><div class="seg">${REASONS.map((r) => `<button data-reason="${esc(r)}" class="${F.reason === r ? "on" : ""}">${r}</button>`).join("")}</div>
      <input class="inp mt8" data-f="reason" value="${esc(F.reason)}" placeholder="или напишите свою"></div>` : ""}
    ${kind === "request" ? `<div class="fld"><span>Срочность</span><div class="seg">${[["normal", "Обычная"], ["urgent", "Срочно"], ["critical", "Критично"]]
      .map(([v, l]) => `<button data-pr="${v}" class="${F.priority === v ? "on" : ""}">${l}</button>`).join("")}</div></div>
      <label class="fld"><span>Нужно к дате</span><input class="inp" type="date" data-f="need_date" value="${esc(F.need_date)}"></label>` : ""}
    <div class="sec">Материалы</div>
    <div class="list">${F.lines.map(lineHtml).join("") || '<div class="empty">Добавьте материал — из списка или сканером</div>'}</div>
    <button class="btn ghost mt10" id="add">+ Добавить материал</button>
    <label class="fld"><span>Комментарий</span><textarea class="inp" data-f="comment">${esc(F.comment)}</textarea></label>
    ${kind === "use" && !can("direct") ? `<div class="note">Расход уйдёт менеджеру склада на согласование и спишется после проверки.</div>` : ""}
    ${kind === "writeoff" && !can("direct") ? `<div class="note">Списание уйдёт менеджеру склада на согласование.</div>` : ""}
    <div id="ferr" class="note bad" hidden></div>
    <button class="btn mt6" id="send">${btnText}</button>`, { back: true });
  $$("[data-f]").forEach((el) => (el.onchange = el.oninput = () => { F[el.dataset.f] = el.value; if (el.tagName === "SELECT") viewForm(kind, new URLSearchParams()); }));
  $$("[data-l]").forEach((el) => (el.oninput = () => { F.lines[+el.dataset.l][el.dataset.k] = el.value; }));
  $$("[data-del]").forEach((b) => (b.onclick = () => { F.lines.splice(+b.dataset.del, 1); viewForm(kind, new URLSearchParams()); }));
  $$("[data-reason]").forEach((b) => (b.onclick = () => { F.reason = b.dataset.reason; viewForm(kind, new URLSearchParams()); }));
  $$("[data-pr]").forEach((b) => (b.onclick = () => { F.priority = b.dataset.pr; viewForm(kind, new URLSearchParams()); }));
  $("#add").onclick = () => pickMaterial(kind === "receive" || kind === "request" ? null : src, (mid) => {
    const ex = F.lines.find((l) => l.material_id === mid);
    if (ex) ex.qty = q3(Number(String(ex.qty).replace(",", ".")) + 1); else F.lines.push({ material_id: mid, qty: kind === "receive" ? "" : 1 });
    viewForm(kind, new URLSearchParams());
  });
  $("#send").onclick = async () => {
    const err = $("#ferr"), b = $("#send");
    const lines = F.lines.map((l) => ({ ...l, qty: String(l.qty).replace(",", ".") })).filter((l) => Number(l.qty) > 0);
    const fail = (m) => { err.hidden = false; err.textContent = m; };
    if (!lines.length) return fail("Укажите количество хотя бы у одного материала");
    if (kind === "writeoff" && !F.reason.trim()) return fail("Укажите причину списания");
    const body = { kind: kind === "writeoff" ? "use" : kind, lines, comment: F.comment };
    if (kind === "writeoff") Object.assign(body, { what: "writeoff", reason: F.reason });
    if (kind === "transfer") Object.assign(body, { from_id: F.from_id, to_id: F.to_id, request_ids: F.request_ids });
    else body.location_id = F.location_id;
    if (kind === "receive") Object.assign(body, { supplier_id: F.supplier_id, number: F.number });
    if (kind === "request") Object.assign(body, { priority: F.priority, need_date: F.need_date });
    b.disabled = true; b.textContent = "Отправляю…";
    try {
      const r = await doOp(body, title);
      if (r) { S.form = null; go(kind === "request" ? "#/reqs" : kind === "use" && r.status === "pending" ? "#/aps" : "#/"); }
    } catch (e) { b.disabled = false; b.textContent = btnText; fail(e.message); }
  };
}

/* ------------------------------------------------------------------------------------------------ approvals, requests */
const AP_ST = { pending: ["На согласовании", "acc"], recount: ["На пересчёт", "warn"], approved: ["Согласовано", "ok"], done: ["Списано", "ok"], rejected: ["Отклонено", "bad"], cancelled: ["Отменено", ""], draft: ["Черновик", ""] };
const RQ_ST = { new: ["Новая", "acc"], accepted: ["Принята", "acc"], partial: ["Выдана частично", "warn"], done: ["Выдана", "ok"], rejected: ["Отклонена", "bad"], cancelled: ["Отменена", ""], draft: ["Черновик", ""] };
const chip = (map, s) => `<span class="chip ${(map[s] || ["", ""])[1]}">${(map[s] || [s])[0]}</span>`;
const when = (s) => (s ? `${fmtDate(s.slice(0, 10))} ${s.slice(11, 16)}` : "");
function viewAps() {
  if (manager() || chief() || director()) return viewMgrAps();
  const pend = pendingAps(), rest = D.aps.filter((a) => a.status !== "pending" && (can("approve") || mine(a))).slice(0, 15);
  const card = (a) => `<div class="ev"><b>${esc(a.summary || "—")}</b> ${chip(AP_ST, a.status)}
    <small>${a.kind === "writeoff" ? "Списание" : "Расход"} · ${esc(placeName(a.location_id))} · ${esc(a.created_name || a.created_by)} · ${when(a.created_at)}${can("money") && a.total ? " · " + money(a.total) : ""}</small>
    ${a.answer ? `<small>Ответ: ${esc(a.answer)}</small>` : ""}
    ${a.status === "pending" ? `<div class="acts">${can("approve") ? `<button class="btn" data-ok="${esc(a.id)}">Согласовать</button><button class="btn bad" data-no="${esc(a.id)}">Отклонить</button>`
      : `<button class="btn ghost" data-cancel="${esc(a.id)}">Отменить</button>`}</div>` : ""}</div>`;
  page(can("approve") ? "На согласовании" : "Мои списания", `${pend.length ? `<div class="list">${pend.map(card).join("")}</div>` : empty("Ничего не ждёт согласования")}
    ${rest.length ? `<div class="sec">Недавние</div><div class="list">${rest.map(card).join("")}</div>` : ""}`, { back: true });
  const act = (sel, fn) => $$(sel).forEach((b) => (b.onclick = async () => { b.disabled = true; try { await fn(b); } catch (e) { toast(e.message, true); b.disabled = false; } }));
  act("[data-ok]", (b) => doOp({ kind: "decide", id: b.dataset.ok, action: "approve" }, "Согласование"));
  act("[data-no]", async (b) => { const answer = prompt("Причина отказа — сотрудник увидит её"); if (!answer) { b.disabled = false; return; } await doOp({ kind: "decide", id: b.dataset.no, action: "reject", answer }, "Отказ"); });
  act("[data-cancel]", (b) => doOp({ kind: "approval_cancel", id: b.dataset.cancel }, "Отмена списания"));
}
/* 3.28: «Списания на проверке» of the manager — every write-off waiting, each as on the home; without the right to approve they
   are seen, and who decides is said */
function viewMgrAps() {
  const pend = waitAps(), rest = D.aps.filter((a) => a.status !== "pending").slice(0, 15);
  page("Списания на проверке", `${can("approve") ? "" : `<div class="mnote">${ico("info")}<span>Списания утверждает директор или сотрудник, которому директор
      разрешил это: в программе «Сотрудники» → сотрудник → «Может утверждать списания».</span></div>`}
    ${pend.length ? `<div class="decs">${pend.map((a) => decCard(a)).join("")}</div>`
      : `<div class="tk-none"><span class="sq ok">${ico("check")}</span><b>Ничего не ждёт проверки</b><span>Списание медсестры появится здесь.</span></div>`}
    ${rest.length ? `<div class="sec">Недавние</div><div class="list">${rest.map((a) => `<div class="ev"><b>${esc(a.summary || "—")}</b> ${chip(AP_ST, a.status)}
      <small>${a.kind === "writeoff" ? "Списание" : "Расход"} · ${esc(placeName(a.location_id))} · ${esc(a.created_name || a.created_by)} · ${when(a.created_at)}</small>
      ${a.answer ? `<small>Ответ: ${esc(a.answer)}</small>` : ""}</div>`).join("")}</div>` : ""}`, { back: true });
  bindDecisions();
}
function viewReqs() {
  const open = openReqs(), rest = D.reqs.filter((r) => !open.includes(r) && (can("handle_requests") || mine(r))).slice(0, 15);
  const card = (r) => {
    let rl = [], iss = {};
    try { rl = JSON.parse(r.lines || "[]"); iss = JSON.parse(r.issued || "{}") || {}; } catch { /* broken JSON */ }
    const lines = rl.map((l) => { const m = D.mats.get(l.material_id) || { name: "?" }; return `${mname(m)} — ${qty(l.qty)}${iss[l.material_id] ? ` (выдано ${qty(iss[l.material_id])})` : ""}`; }).join("<br>");
    const h = can("handle_requests"), op = ["new", "accepted", "partial"].includes(r.status);
    return `<div class="ev"><b>Заявка № ${esc(r.number || "—")} · ${esc(placeName(r.location_id))}</b> ${chip(RQ_ST, r.status)}${r.priority !== "normal" ? ` <span class="chip bad">${r.priority === "critical" ? "критично" : "срочно"}</span>` : ""}
      <small>${esc(r.created_name || r.created_by)} · ${when(r.created_at)}${r.need_date ? " · нужно к " + fmtDate(r.need_date) : ""}</small>
      <div class="small mt6">${lines}</div>${r.comment ? `<small>${esc(r.comment)}</small>` : ""}${r.answer ? `<small>Ответ: ${esc(r.answer)}</small>` : ""}
      ${op && (h || (mine(r) && r.status === "new")) ? `<div class="acts">${h && can("transfer") ? `<a class="btn" href="#/do/transfer?new=1&rq=${encodeURIComponent(r.id)}">Выдать</a>` : ""}
        ${h && r.status === "new" ? `<button class="btn soft" data-acc="${esc(r.id)}">Принять</button>` : ""}${h ? `<button class="btn bad" data-rej="${esc(r.id)}">Отклонить</button>` : ""}
        ${mine(r) && r.status === "new" ? `<button class="btn ghost" data-can="${esc(r.id)}">Отменить</button>` : ""}</div>` : ""}</div>`;
  };
  page(can("handle_requests") ? "Заявки из кабинетов" : "Мои заявки", `${can("request") ? `<a class="btn soft mb12" href="#/do/request?new=1">Новая заявка</a>` : ""}
    ${open.length ? `<div class="list">${open.map(card).join("")}</div>` : empty("Открытых заявок нет")}
    ${rest.length ? `<div class="sec">Недавние</div><div class="list">${rest.map(card).join("")}</div>` : ""}`, { back: true });
  const act = (sel, fn) => $$(sel).forEach((b) => (b.onclick = async () => { b.disabled = true; try { await fn(b); } catch (e) { toast(e.message, true); b.disabled = false; } }));
  act("[data-acc]", (b) => doOp({ kind: "request_accept", id: b.dataset.acc }, "Заявка"));
  act("[data-can]", (b) => doOp({ kind: "request_cancel", id: b.dataset.can }, "Отмена заявки"));
  act("[data-rej]", async (b) => { const answer = prompt("Причина — медсестра увидит её в своих заявках"); if (!answer) { b.disabled = false; return; } await doOp({ kind: "request_reject", id: b.dataset.rej, answer }, "Заявка"); });
}

/* ------------------------------------------------------------------------------------------------ equipment */
const EQ_ST = { in_use: ["В работе", "ok"], repair: ["В ремонте", "bad"], storage: ["На складе", ""], written_off: ["Списано", ""] };
const EQ_CO = { ok: ["Исправно", "ok"], service: ["Требует обслуживания", "warn"], faulty: ["Неисправно", "bad"] };
const EV = { service: "Техобслуживание", repair: "Ремонт", note: "Заметка", move: "Перемещение", condition: "Состояние", status: "Статус", inventory: "Инвентаризация", writeoff: "Выбытие", doc: "Фото и документы" };

/* 3.16: a photo of equipment — made smaller here (1200 px JPEG, the phone's own orientation), sent through the queue (without
   the network it waits there), a small preview stays on this phone with where the photo is now */
const PHOTO_SIDE = 1200, THUMB_SIDE = 320;
const stamp = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 19).replace("T", " "); };
async function picture(file) {
  try { return await createImageBitmap(file, { imageOrientation: "from-image" }); } catch { /* an old browser: through <img> */ }
  const url = URL.createObjectURL(file);
  try {
    return await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error("bad")); i.src = url; });
  } finally { setTimeout(() => URL.revokeObjectURL(url), 1000); }
}
function jpegOf(src, side, q) {
  const w0 = src.naturalWidth || src.width, h0 = src.naturalHeight || src.height, k = Math.min(1, side / Math.max(w0, h0));
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(w0 * k)); c.height = Math.max(1, Math.round(h0 * k));
  const g = c.getContext("2d");
  g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);  // a transparent picture on white, not on black
  g.drawImage(src, 0, 0, c.width, c.height);
  return c.toDataURL("image/jpeg", q);
}
async function shrink(file, side = PHOTO_SIDE) {
  if (!file || !/^image\//.test(file.type || "image/")) throw new Error("Выберите фото");
  let src;
  try { src = await picture(file); } catch { throw new Error("Не удалось открыть фото — сфотографируйте ещё раз"); }
  let q = 0.85, data = jpegOf(src, side, q);  // 3.32: a package to be read is sent bigger (NM_SIDE)
  while (data.length > 2_600_000 && q > 0.5) { q -= 0.15; data = jpegOf(src, side, q); }
  const thumb = jpegOf(src, THUMB_SIDE, 0.7);
  if (src.close) src.close();
  return { data: data.slice(data.indexOf(",") + 1), thumb };
}
function photoState(p) {
  if (p.mid ? D.mdocs.has("MDP-" + p.op) : D.edocs.has("EDP-" + p.op)) return ["в карточке", "ok"];
  const q = S.queue.find((x) => x.op === p.op);
  if (q) return q.error ? ["не прошло", "bad"] : ["ждёт сети", "warn"];
  return ["отправлено", "acc"];
}
// what a photo is of: equipment (3.16) or a material (3.19) — the operation, the preview's key, the screen to redraw
const eqTarget = (e) => ({ kind: "equipment_photo", id: e.id, name: e.name, key: "eid", hash: `#/e/${encodeURIComponent(e.id)}`, draw: () => viewEq(e.id) });
const matTarget = (m) => ({ kind: "material_photo", id: m.id, name: m.name, key: "mid", hash: `#/m/${encodeURIComponent(m.id)}`, draw: () => viewMaterial(m.id) });
async function sendPhoto(tg, file) {
  toast("Готовлю снимок…");
  let ph;
  try { ph = await shrink(file); } catch (er) { return toast(er.message, true); }
  const op = opId(), rec = { op, [tg.key]: tg.id, thumb: ph.thumb, at: Date.now() };
  S.photos.push(rec); await idbPut("photos", [rec]).catch(() => {});
  if (location.hash === tg.hash) tg.draw();
  let r = null;
  try { r = await doOp({ op, kind: tg.kind, id: tg.id, data: ph.data, taken_at: stamp() }, `Фото: ${tg.name}`); }
  catch (er) { toast(er.message, true); }
  if (r === null) { S.photos = S.photos.filter((x) => x.op !== op); await idbDel("photos", [op]).catch(() => {}); }  // refused: no preview
  if (location.hash === tg.hash) tg.draw();
}
// the two ways to add a photo, then the previews of what this phone sent, with where each is now
function photoBlock(list, alt) {
  const shots = [...list].sort((a, b) => b.at - a.at);
  return `<div class="sec">Фото</div>
    <div class="acts ph-acts"><label class="btn soft">${ico("cam")}Сфотографировать<input type="file" accept="image/*" capture="environment" hidden data-ph></label>
      <label class="btn ghost">${ico("pic")}Из галереи<input type="file" accept="image/*" hidden data-ph></label></div>
    ${shots.length ? `<div class="ph-strip">${shots.map((p) => { const [t, c] = photoState(p); return `<figure class="ph"><img src="${esc(p.thumb)}" alt="${esc(alt)}"><figcaption><span class="chip ${c}">${t}</span></figcaption></figure>`; }).join("")}</div>` : ""}
    <p class="small muted ph-note">Снимок уменьшается на телефоне и появляется в карточке на компьютере клиники. Без связи он подождёт в очереди и уйдёт сам.</p>`;
}
function viewEqList() {
  const term = (S.eterm || "").toLowerCase();
  const list = [...D.eq.values()].filter((e) => e.status !== "written_off" && (!term || [e.name, e.model, e.inv_number, e.serial, e.location].some((x) => String(x || "").toLowerCase().includes(term))))
    .sort((a, b) => String(a.inv_number || "").localeCompare(String(b.inv_number || ""), "ru", { numeric: true }));
  page("Оборудование", `<input id="q" class="inp mb10" type="search" placeholder="Название, инв. № или кабинет" value="${esc(S.eterm || "")}">
    ${list.length ? `<div class="list">${list.map((e) => `<a class="row" href="#/e/${encodeURIComponent(e.id)}"><span class="t"><b>${nmb(e.name)}</b><small><span class="mono">${esc(e.inv_number || "")}</span> · ${esc(e.location || "место не указано")}</small></span>${chip(EQ_ST, e.status)}</a>`).join("")}</div>` : empty("Ничего не найдено")}`, { tab: "#/eq" });
  const q = $("#q");
  q.oninput = () => { S.eterm = q.value; clearTimeout(S.tq); S.tq = setTimeout(() => { viewEqList(); const n = $("#q"); n.focus(); n.setSelectionRange(n.value.length, n.value.length); }, 250); };
}
function viewSvc() {
  const l = serviceDue();
  page("Техобслуживание", l.length ? `<div class="list">${l.map((e) => { const d = days(e.next_service); return `<a class="row" href="#/e/${encodeURIComponent(e.id)}"><span class="t"><b>${esc(e.name)}</b>
    <small><span class="mono">${esc(e.inv_number || "")}</span> · ${esc(e.location || "")}</small></span><span class="chip ${d < 0 ? "bad" : "warn"}">${d < 0 ? "просрочено" : fmtDate(e.next_service)}</span></a>`; }).join("")}</div>`
    : empty("Всё обслужено", `ТО в ближайшие ${SOON} дней не нужно.`), { back: true });
}
function viewEq(id, qs) {
  const e = D.eq.get(id);
  if (!e) return page("Оборудование", empty("Оборудование не найдено", "Обновите данные в профиле или проверьте этикетку."), { back: true });
  if (e.section === "instrument" || e.section === "set") return viewInsCard(e);  // 3.33 «Инструменты»
  const ev = (D.ev.get(id) || []).slice(0, 20), live = e.status !== "written_off", ed = can("equipment_edit") && live;
  const ns = e.next_service ? days(e.next_service) : null;
  const photos = (can("photo") || can("equipment_edit")) && live ? photoBlock(S.photos.filter((p) => p.eid === id), "Фото оборудования") : "";
  page("Оборудование", `<div class="tag"><div class="code">ИНВ. № ${esc(e.inv_number || "—")}${e.serial ? " · S/N " + esc(e.serial) : ""}</div><h2>${esc(e.name)}</h2>
      <p>${esc([e.model, e.category].filter(Boolean).join(" · "))}</p>
      <div class="chips">${chip(EQ_ST, e.status)}${chip(EQ_CO, e.condition || "ok")}</div></div>
    <dl class="kv"><dt>Где</dt><dd>${esc(e.location || "—")}</dd><dt>Ответственный</dt><dd>${esc(e.responsible || "—")}</dd>
      <dt>Следующее ТО</dt><dd class="${ns !== null && ns <= SOON ? (ns < 0 ? "c-bad" : "c-warn") : ""}">${e.next_service ? fmtDate(e.next_service) : "—"}</dd>
      ${can("money") && e.price ? `<dt>Стоимость</dt><dd>${money(e.price)}</dd>` : ""}</dl>
    ${ed ? `<div class="acts"><button class="btn" id="inv">На месте</button><button class="btn soft" id="state">Состояние и место</button>
      <button class="btn soft" id="svc">Записать ТО или ремонт</button><button class="btn ghost" id="lost">Не найдено</button></div>` : ""}
    ${photos}
    ${mediaBlock("e", e)}
    <div class="sec">История</div>
    ${ev.length ? `<div class="list">${ev.map((x) => `<div class="ev"><b>${EV[x.kind] || esc(x.kind)}</b> <small>${fmtDate(x.date)} · ${esc(x.user_name || "")}${can("money") && x.cost ? " · " + money(x.cost) : ""}</small>${esc(x.text || "")}</div>`).join("")}</div>` : empty("Событий ещё не было")}`, { back: true });
  $$("[data-ph]").forEach((inp) => (inp.onchange = () => { const f = inp.files && inp.files[0]; inp.value = ""; if (f) sendPhoto(eqTarget(e), f); }));
  bindMedia("e", e);  // 3.33
  if (!ed) return;
  const run = async (body, title) => { try { await doOp({ id, ...body }, title); } catch (er) { toast(er.message, true); } };
  $("#inv").onclick = () => run({ kind: "equipment_inventory", found: true }, "Инвентаризация");
  $("#lost").onclick = () => { if (confirm("Отметить, что оборудования нет на месте?")) run({ kind: "equipment_inventory", found: false }, "Инвентаризация"); };
  const segs = (name, map, val) => `<div class="seg" data-seg="${name}">${Object.entries(map).filter(([k]) => k !== "written_off").map(([k, [l]]) => `<button data-v="${k}" class="${k === val ? "on" : ""}">${l}</button>`).join("")}</div>`;
  const bindSeg = (el) => $$("[data-seg]", el).forEach((g) => $$("button", g).forEach((b) => (b.onclick = () => { $$("button", g).forEach((x) => x.classList.remove("on")); b.classList.add("on"); })));
  const segVal = (el, n) => ($(`[data-seg="${n}"] .on`, el) || {}).dataset?.v;
  $("#state").onclick = () => sheet(`<h3>Состояние и место</h3><div class="fld"><span>Состояние</span>${segs("condition", EQ_CO, e.condition || "ok")}</div>
    <div class="fld"><span>Статус</span>${segs("status", EQ_ST, e.status)}</div>
    <label class="fld"><span>Где стоит</span><select class="inp" id="sl"><option value="">— как сейчас: ${esc(e.location || "не указано")} —</option>
      ${[...D.locs.values()].filter((p) => Number(p.active ?? 1)).map((p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("")}</select></label>
    <label class="fld"><span>Комментарий</span><input class="inp" id="st"></label><button class="btn" id="ss">Сохранить</button>
    <button class="btn ghost mt8" data-close>Отмена</button>`, (el, close) => {
    bindSeg(el);
    $("#ss", el).onclick = () => { const b = { kind: "equipment_set", condition: segVal(el, "condition"), status: segVal(el, "status"), text: $("#st", el).value };
      if ($("#sl", el).value) b.location_id = $("#sl", el).value; close(); run(b, "Оборудование"); };
  });
  $("#svc").onclick = () => sheet(`<h3>Записать в историю</h3><div class="fld"><span>Что сделано</span>${segs("event", { service: ["Техобслуживание"], repair: ["Ремонт"], note: ["Заметка"] }, "service")}</div>
    <label class="fld"><span>Описание</span><textarea class="inp" id="et" placeholder="Например: замена фильтров, калибровка"></textarea></label>
    ${can("money") ? `<label class="fld"><span>Стоимость, ₽</span><input class="inp" id="ec" inputmode="decimal"></label>` : ""}
    <label class="fld"><span>Следующее ТО</span><input class="inp" type="date" id="en" value="${esc(e.next_service || "")}"></label>
    ${e.status === "repair" ? `<label class="fld check"><input type="checkbox" id="eb" checked><span>Вернуть в работу — исправно</span></label>` : ""}
    <button class="btn" id="es">Записать</button><button class="btn ghost mt8" data-close>Отмена</button>`, (el, close) => {
    bindSeg(el);
    $("#es", el).onclick = () => {
      const text = $("#et", el).value.trim();
      if (!text) return toast("Опишите, что сделано", true);
      const b = { kind: "equipment_event", event: segVal(el, "event"), text, cost: ($("#ec", el) || {}).value || 0, back_in_use: !!($("#eb", el) || {}).checked };
      if ($("#en", el).value !== (e.next_service || "")) b.next_service = $("#en", el).value;
      close(); run(b, "Событие оборудования");
    };
  });
  const d = qs && qs.get("do");  // 3.31: from «Что сделать?» — the sheet opened at once (once: the address loses it)
  if (d === "svc" || d === "state") { history.replaceState(null, "", `#/e/${encodeURIComponent(id)}`); $("#" + d).click(); }
}

/* ------------------------------------------------------------------------------------------------ profile */
function viewMe() {
  const u = S.user || {};
  page("Профиль", `<div class="tag"><div class="code">${esc(S.clinic)}</div><h2>${esc(u.name || u.login || "")}</h2><p>${esc(u.role_title || "")}</p></div>
    <dl class="kv"><dt>Обновлено</dt><dd>${S.last ? new Date(S.last).toLocaleString("ru-RU") : "—"}</dd><dt>В очереди</dt><dd>${S.queue.length}</dd>
      <dt>Материалов</dt><dd>${D.mats.size}</dd><dt>Оборудования</dt><dd>${D.eq.size}</dd></dl>
    ${S.queue.length ? `<div class="sec">Очередь операций</div><div class="list">${S.queue.map((q) => `<div class="ev"><b>${esc(q.title)}</b>
      <small>${new Date(q.at).toLocaleString("ru-RU")}${q.error ? " · не прошло: " + esc(q.error) : " · ждёт связи"}</small>
      <button class="btn ghost mt8 short" data-drop="${esc(q.op)}">Убрать из очереди</button></div>`).join("")}</div>` : ""}
    <div class="acts mt16"><button class="btn soft" id="upd">Обновить данные</button><button class="btn ghost" id="out">Выйти</button></div>
    ${bound() && !LOCAL ? `<button class="btn ghost mb10" id="newpin">Сменить ПИН-код</button>` : ""}
    ${LOCAL ? `<div class="sec">Через Wi-Fi клиники</div>
      <p class="small muted">Склад открыт прямо с компьютера клиники${window.DD_SECURE ? ", со сканером" : ", без сканера"} — интернет не нужен.
        Операции уходят на компьютер, оттуда — в облако и на другие компьютеры клиники.${bound() ? " Сменить ПИН-код можно в складе через интернет." : ""}</p>
      <a class="btn soft mb10" href="${esc(CLOUD_APP)}/">Склад через интернет</a>${scannerHelp()}`
    : lanTargets().length ? `<div class="sec">Без интернета</div>
      <p class="small muted">В клинике без интернета склад открывается через Wi-Fi клиники, прямо с компьютера, — тем же ПИН-кодом.</p>
      <button class="btn soft mb10" id="lan">Склад через Wi-Fi клиники</button>` : ""}
    <button class="btn bad mt10" id="leave">${LOCAL ? "Забыть телефон здесь" : "Отключить телефон от клиники"}</button>
    <p class="small muted">${bound() ? "Это ваш телефон: вход сохраняется, пока вы открываете склад хотя бы раз в 30 дней. Выйти — закрыть склад до следующего ввода ПИН." : "Выйти — вернуться ко входу по ПИН-коду (например, чтобы вошёл другой сотрудник)."}
      ${LOCAL ? "Забыть — стереть данные склада через Wi-Fi с этого телефона; в складе через интернет он останется подключён." : "Отключить — стереть данные склада с этого телефона."}</p>`, { tab: "#/me" });
  if ($("#newpin")) $("#newpin").onclick = newPinSheet;
  if ($("#lan")) $("#lan").onclick = lanSheet;
  $("#upd").onclick = () => sync(true);
  $("#out").onclick = () => { call("/p/logout", {}, "session").catch(() => {}); S.session = null; LS.del("session"); go("#/pin"); };
  $("#leave").onclick = async () => {
    if (!confirm(LOCAL ? "Забыть телефон в складе через Wi-Fi? Данные склада здесь сотрутся; в складе через интернет телефон останется подключён."
      : "Отключить телефон? Данные склада на нём будут стёрты, для входа снова понадобится код клиники.")) return;
    await call("/p/leave", {}, "device").catch(() => {}); await forget(); go("#/");
  };
  $$("[data-drop]").forEach((b) => (b.onclick = async () => { await dropQ(b.dataset.drop); viewMe(); }));
}

function newPinSheet() {
  sheet(`<h3>Сменить ПИН-код</h3>
    <label class="fld"><span>Текущий ПИН</span><input class="inp pinin" id="p0" type="password" inputmode="numeric" maxlength="6" autocomplete="off"></label>
    <label class="fld"><span>Новый ПИН из 6 цифр</span><input class="inp pinin" id="p1" type="password" inputmode="numeric" maxlength="6" autocomplete="off"></label>
    <label class="fld"><span>Новый ПИН ещё раз</span><input class="inp pinin" id="p2" type="password" inputmode="numeric" maxlength="6" autocomplete="off"></label>
    <div id="perr" class="note bad" hidden></div>
    <button class="btn" id="psave">Сменить</button><button class="btn ghost mt8" data-close>Отмена</button>`, (el, close) => {
    const v = (id) => $(id, el).value.replace(/\D/g, "");
    const err = (m) => { const e = $("#perr", el); e.hidden = false; e.textContent = m; };
    $$(".pinin", el).forEach((i) => (i.oninput = () => { i.value = i.value.replace(/\D/g, "").slice(0, 6); }));
    $("#p0", el).focus();
    $("#psave", el).onclick = async () => {
      const [a, b, c] = [v("#p0"), v("#p1"), v("#p2")];
      if (a.length !== 6 || b.length !== 6) return err("ПИН-код — 6 цифр");
      if (b !== c) return err("Новые ПИН-коды не совпали");
      if (weakPin(b)) return err("Слишком простой ПИН-код (одинаковые цифры или подряд) — придумайте другой");
      try { await call("/p/pin", { old: a, pin: b }, "session"); close(); toast("ПИН-код изменён — на всех ваших телефонах"); }
      catch (e) { if (!signedOut(e)) err(e.net ? "Нет связи. Для смены ПИН нужен интернет." : e.message); }
    };
  });
}

/* ------------------------------------------------------------------------------------------------ router */
function route() {
  kbLeave();  // 3.34: a lesson being watched keeps where it stopped
  const h = location.hash.slice(1) || "/", [path, qstr] = h.split("?"), qs = new URLSearchParams(qstr || ""), p = path.split("/").filter(Boolean);
  if (p[0] === "link") return takeLink(p[1] || "");  // 3.19: handed over from the app through the internet
  if (p[0] === "tohttps") {  // 3.19: from the certificate's page — the same phone into the app with the scanner
    const port = Number(window.DD_HTTPS_PORT) || 0;
    if (LOCAL && !window.DD_SECURE && port) {
      const url = `https://${location.hostname}:${port}${BASE}`;
      location.replace(S.device ? handOver(url) : url);
      return;
    }
    history.replaceState(null, "", BASE + "#/");
    return route();
  }
  if (S.pair) return viewPair();
  if (S.switchTo) return viewSwitch();
  if (!S.device) {
    if (["inv", "mat", "e", "m"].includes(p[0])) S.after = location.hash;  // a label scanned before the phone was connected
    return LOCAL ? viewLocalCode() : viewCode();
  }
  if (p[0] === "who") return viewPin(true);
  if (p[0] === "pw" && !S.session) return viewPassword();  // 3.25: the login and password of the program
  if (!S.session) {
    if (p[0] && p[0] !== "pin") S.after = location.hash;  // a label scanned before signing in opens after the PIN
    return viewPin();
  }
  if (p[0] === "pin") return viewPin();
  if (!desk()) return p[0] === "tasks" ? (p[1] === "add" ? viewTaskAdd() : viewTasks()) : viewSoon();  // 3.25: no screens yet; 3.27: its tasks
  const id = decodeURIComponent(p[1] || "");
  switch (p[0]) {
    case undefined: return nurse() ? viewNurse() : director() ? viewDirector() : chief() ? viewChief() : manager() ? viewManager() : doctor() ? viewDoctor() : viewHome();
    case "order": return viewOrder(qs);             // 3.31: the doctor's «Заказать материалы»
    case "newmat": return viewNewMat(qs);           // 3.32 «Новый материал по фото»
    case "myreqs": return viewMyReqs();             // 3.31: his «Мои заявки»
    case "w": return viewWhat(p[1] === "e" ? "e" : "m", decodeURIComponent(p[2] || ""));  // 3.31 «Что сделать?» after a scan
    case "media": return viewMedia(p[1] === "m" ? "m" : "e", decodeURIComponent(p[2] || ""));  // 3.33: a video or an instruction
    case "learn": return viewLearn(p[1] === "m" ? "m" : "e", decodeURIComponent(p[2] || ""), decodeURIComponent(p[3] || ""));  // 3.34
    case "dec": return viewDec(qs);                 // 3.30: «Ждут решения» of the управляющий and the director
    case "places": return viewPlaces();
    case "cabs": return viewCabs();
    case "invs": return viewInvs();
    case "norms": return viewNorms();
    case "budget": return viewBudget();
    case "bydoc": return viewByDoc();
    case "cost": return viewCost();
    case "losses": return viewLosses();
    case "fin": return viewFin();
    case "reports": return viewReports();
    case "ctl": return viewCtl();
    case "mreq": return viewMreq();                 // 3.28: the manager's «Заявки медсестёр»
    case "all": return viewAll();
    case "log": return viewLog();
    case "use": return viewUse(qs);                 // 3.26: the nurse's «Записать расход»
    case "get": return viewGet();
    case "n": return nurseGo(p[1]);
    case "scan": return viewScan();
    case "stock": return viewStock(qs);
    case "m": return viewMaterial(id);
    case "e": return viewEq(id, qs);
    case "inv": { const e = D.inv.get(id); return e ? location.replace(`#/w/e/${encodeURIComponent(e)}`) : found(id); }
    case "mat": { const m = D.num.get(id.toUpperCase()); return m ? location.replace(`#/w/m/${encodeURIComponent(m)}`) : found(id); }
    case "eq": return viewEqList();
    case "svc": return viewSvc();
    case "exp": return viewExp();
    case "aps": return viewAps();
    case "reqs": return viewReqs();
    case "do": return viewForm(p[1], qs);
    case "me": return viewMe();
    case "tasks": return p[1] === "add" ? viewTaskAdd() : viewTasks();  // 3.27
    case "shift": return p[1] === "list" ? viewShiftList() : p[1] === "results" ? viewShiftResults() : p[1] === "history" ? viewShiftHistory(qs) : viewShift();  // 3.29
  }
  return viewHome();
}
let rt;
function render() {  // after new data: redraw the screen, except a form being filled or a camera
  if (S.pair || S.stopCam || /^#\/(do|pin|who|pw|use|order|newmat|media|learn|n\/|tasks\/add)/.test(location.hash) || $(".sheet") || document.activeElement?.matches("input,textarea,select")) return badge();
  clearTimeout(rt); rt = setTimeout(route, 30);
}

async function boot() {
  // /e/<инв. №> from the QR label and /j#<код клиники> from the QR in the program (3.19: under the app's base, / or /s/)
  const path = location.pathname.startsWith(BASE) ? "/" + location.pathname.slice(BASE.length) : location.pathname;
  if (path.startsWith("/e/")) history.replaceState(null, "", BASE + "#/inv/" + path.slice(3).split("/")[0]);
  else if (path.startsWith("/m/")) history.replaceState(null, "", BASE + "#/mat/" + path.slice(3).split("/")[0]);
  else if (path === "/j" || path === "/j/") {
    const code = decodeURIComponent(location.hash.slice(1)).toUpperCase().replace(/[^A-Z0-9]/g, "");
    history.replaceState(null, "", BASE + "#/");
    const pretty = code.slice(0, 4) + "-" + code.slice(4);
    if (code.length === 20) S.pair = code;  // 3.18.3: the personal QR «Подключить мой телефон»
    else if (code.length === 8 && bound()) { /* a phone of one person: the clinic's QR changes nothing */ }
    else if (code.length === 8 && !S.device) S.code = pretty;
    else if (code.length === 8 && LS.get("pcode") === null) LS.set("pcode", code);  // connected before 3.18.2: the same clinic
    else if (code.length === 8 && LS.get("pcode") !== code) S.switchTo = pretty;     // the QR of another clinic: ask first
  }
  try {
    for (const r of await idbAll("rows")) S.rows.set(r.id, r);
    S.queue = await idbAll("queue");
    // previews of the photos sent from here: a month, the last 60
    const ph = (await idbAll("photos")).sort((a, b) => b.at - a.at), keep = ph.filter((p, i) => i < 60 && Date.now() - p.at < 30 * DAY);
    S.photos = keep;
    if (keep.length < ph.length) await idbDel("photos", ph.filter((p) => !keep.includes(p)).map((p) => p.op));
  } catch { /* no IndexedDB (private mode): works online */ }
  index();
  window.addEventListener("hashchange", route);
  window.addEventListener("online", () => { badge(); sync(); });
  window.addEventListener("offline", badge);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") sync(); else stopCam(); });
  setInterval(() => navigator.onLine && document.visibilityState === "visible" && sync(), 60000);
  route();
  if (S.session) sync();
  if (bound()) keepStorage();  // 3.32.2 (phones bound before it ask once now)
  // no service worker on http (the clinic's Wi-Fi without the certificate): a browser keeps them only for secure pages
  if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register(BASE + "sw.js").catch(() => {});
  setTimeout(warmScanner, 4000);
}
boot();
