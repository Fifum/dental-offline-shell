// Dental Desk — the cloud of the stock (Supabase edge function «stock»).
//
// Laptops of a clinic push their stock and equipment rows here (JSON with the same versions as between the computers of the
// clinic, see app/replica.py) and pull what others changed. Rows of patients never come here: the laptops leave `patient_id`
// out, and this function drops it again if one slips through. Phones of the staff sign in with the clinic code (once) and a
// personal 6-digit PIN (its hash comes from the laptops), read the rows their position may see and do stock operations,
// which this function checks against the rights of the position and writes as new versions of the rows.
//
// Laptop:  POST /v1/register {keys, create, demo, name, clinic, version, tz} — 3.18.2: no code; the secret of the clinic
//          (from the key of the clinic network) finds its clinic or, with `create`, makes one · /v1/join {code, …} — a code
//          (the provider's DDS-… or one from /v1/invite) · /v1/status {keys} · /v1/push {changes} · /v1/pull {since} ·
//          /v1/staff · /v1/invite (a code for another computer, 24 h) · /v1/leave · /v1/pair {login} (3.18.3: a one-time
//          token of one person for «Подключить мой телефон», 15 min)   (header X-DD-Token: the laptop's token)
// Phone:   POST /p/hello {code, name} → device token · /p/login {login, pin} (X-DD-Device) → session ·
//          /p/me · /p/pull {since} · /p/op {op, kind, id, …} · /p/logout (X-DD-Session)
//          3.18.3: /p/pair_info {token} · /p/pair {token, pin, name} → a phone bound to that person, signed in at once ·
//          /p/login {pin} on a bound phone (the person is the phone's) · /p/pin {old, pin} (X-DD-Session) — a new PIN
//          3.25: every active employee signs in, with every right of their position (`me().perms`); the rows of the stock
//          still go only to the rights of the stock (`can`, ppull). /p/login {login, password} — the login and password of the
//          program (its PBKDF2 hash comes from the laptops like the PIN's; on a bound phone only as the phone's person); a
//          wrong password counts with the wrong PINs. No hash is ever in an answer to a phone.
// Shift:   3.26 /p/op kind «shift» {what: in|out, location_id} — a row of shift_marks; the laptops put it into their
//          timesheet (app/timesheet.py apply_phone_marks). The doctors' hours by chair come from a laptop as stock_settings
//          «doc_hours» (no patients).
// Tasks:   3.27 «Задачи» — staff_tasks rows (app/staff_tasks.py). Every employee pulls (/p/pull no longer refuses a position
//          without the stock: it gets its own personal rows only): the tasks given to them or set by them, every task with
//          «tasks_assign». /p/op kind «task_done» {id} (the assignee only) · «task_add» {assignee, title, details, due} (with
//          tasks_assign; the id is «ST-<op>») · /p/people (with tasks_assign) — whom a task can be given. No patients.
// My shift: 3.29 «Моя смена» — /p/op kind «shift» {what: break|back} (a break: more rows of shift_marks) and {what: check, item,
//          done} (a tick of the shift's checklist: a row of shift_checks «login|date|item», only an item of the person's
//          list of today). The laptops write shift_days (each employee's plan, fact and checklist by day); a phone pulls only
//          its own person's shift_days and shift_checks.
// Control: 3.30 the управляющий and the director — stock_approvals of the kinds «purchase» (an order to a supplier waiting for
//          approval, its payload the order's form) and «shortage» (an inventory found less than the book). /p/op «decide»
//          {id, action: approve|reject|recount}: «stock_control» up to the limit the director sets (stock_settings
//          «purchase_limit», 30 000 ₽ by default), «stock_control_all» above it; an approved purchase becomes the row of
//          stock_orders its payload names (the laptops take it from here; no phone pulls the orders), an approved shortage the
//          moves of the count, «recount» a task «Пересчитать» to the one who counted. «pass» {id}: «Передать директору».
// Doctor:  3.31 the right «stock_request» (the built-in «Врач»): requests and consumption of his cabinet as the nurse's
//          («use», «request», «approval_cancel», «request_cancel»); a write-off of his waits for approval. The setting
//          «boss:norms» reaches him too, without the money («cost») for anyone without «accounting».
// Photos:  a phone sends a photo of equipment (/p/op kind «equipment_photo»); it waits in the private bucket «dd-photos» until
//          a laptop takes it: /v1/photos (the list, claimed for this laptop) · /v1/photo {id} · /v1/photo_done {ids}.
// New:     3.32 a new material by the photo of its package («stock_edit»). /p/recog_hello — the screen is open: for the next
//          minutes the laptops look for photos every few seconds (/v1/photos says «hot») · /p/recog {op, data, barcode} — the
//          photo waits in the bucket (dd.recog) · /p/recog_get {id} — its state and, once a laptop read it, the fields. A laptop
//          3.32 reads it (the OCR of Windows and the program's AI, app/mat_recog.py): /v1/recog {min_age} — the oldest photo,
//          claimed for a while · /v1/recog_done {id, result}. Nothing of the photo is read here. /p/op kind «material_new»
//          {name, unit, category, manufacturer, description, form, barcode, recog | data, qty, lot, expires} — the card (the
//          next number «МТ-…»), the photo of recognition becomes its photo, `qty` a receipt to the main stock.
// Remember: 3.32.2 the phone remembers its person. A session on a phone bound to its person lasts OWN_DAYS since the last use
//          (every request moves it on); a phone of the clinic code (anyone's) keeps SESSION_H. The PIN is one per person: a new
//          one (made at pairing or /p/pin) reaches every phone of theirs. The personal QR of someone who has a PIN already
//          asks only for it: /p/pair_info says `has_pin` and `mine` (X-DD-Device — this phone is theirs already), /p/pair {keep}
//          checks that PIN (5 wrong — the pause of the person, as at sign-in) and binds the phone with it; on a phone of theirs
//          the same device stays (`same`, no new token). A PIN reset by the director, a dismissal or /p/leave revoke the
//          phones — a revoked phone's PIN is never taken again.
// Tools:   3.33 «Инструменты» — an instrument or a set is a row of equipment (section «instrument» / «set», app/instruments.py);
//          how many are where — rows of instrument_moves (the phones with the equipment pull them). /p/op kind
//          «instrument_writeoff» {id, qty, from?, reason} («Сломан или затупился», «equipment»; without `from` — the place that has
//          most), «set_mark» {id, state: processing|in_use|defect, note} and «set_missing» {id, note} («equipment» or
//          «sterilization»): written here as the program writes them — the move, the card's total, the line of the history.
// Media:   3.33 the videos and instructions of the cards («Как обрабатывать») for the phones outside the clinic. A laptop puts
//          the 480 px copy of a video (or the PDF) into the private bucket «dd-media» at <tenant>/<file id>.mp4|.pdf:
//          /v1/media_have {ids} → {have} (which are there) · /v1/media_up {file_id, ext, size} → a signed upload URL it PUTs the
//          file to (20 MB at most) · /v1/media_forget {ids} (the documents were deleted). A phone: /p/media {owner, doc} → a
//          signed URL of an hour (409 while no laptop has sent it). Videos are uploaded from a phone on the clinic's Wi-Fi only
//          (/p/media_begin … answer 400 here).
// Lessons: 3.34 «База знаний» — kb_lessons, kb_versions, kb_links travel to whoever may watch the lessons (kb_view and the
//          rights after it; kb_progress — one's own rows only). The cloud keeps the 480 px copy of the published video of a lesson
//          marked «Вне клиники» and the PDFs of the published lessons (the laptop decides, the same bucket). /v1/media_usage → {used,
//          limit, media, photos}: the clinic's room (the videos and PDFs + the photos waiting) against MEDIA_BYTES, which /v1/media_up
//          checks too. A phone: /p/kb_media {lesson, file?} → a signed URL of an hour of the published version's video (lessons
//          marked «Вне клиники» only: 403 otherwise) or of its PDF · /p/op kind «kb_progress» {version, pos, dur, ended} (where one
//          stopped: the best percent, «изучено» at 90 %, as knowledge.progress_save).
import postgres from "npm:postgres@3.4.5";

const sql = postgres(Deno.env.get("SUPABASE_DB_URL")!, { prepare: false, max: 3, idle_timeout: 20, connect_timeout: 10 });

const API = 1;
const TABLES = ["materials", "suppliers", "stock_locations", "stock_docs", "stock_moves", "stock_lots", "stock_settings",
  "equipment", "equipment_events", "equipment_docs", "instrument_moves", "stock_requests", "stock_approvals", "material_docs", "shift_marks",
  "staff_tasks", "shift_days", "shift_checks", "stock_orders",
  "kb_lessons", "kb_versions", "kb_links", "kb_progress"];  // 3.34 «База знаний»  // 3.30: stock_orders — written here when a phone approves a purchase; phones never get them
// (3.33: instrument_moves — «Инструменты», how many instruments are where)
const SHIFT_T = "shift_marks";  // 3.26: «Я на месте» / «Ухожу» of a phone — each phone sees only its own person's marks
const TASK_T = "staff_tasks";  // 3.27: «Задачи» — each phone sees the tasks of its person (all of them with «tasks_assign»)
const OWN_T = new Set(["shift_days", "shift_checks"]);  // 3.29: «Моя смена» — each phone sees only its own person's rows
const DAYS_T = "shift_days", CHECK_T = "shift_checks";
const KB_T = new Set(["kb_lessons", "kb_versions", "kb_links"]);  // 3.34: the lessons — whoever may watch them
const KB_P = "kb_progress";                                       // and one's own progress only
const KB_ANY = ["kb_view", "kb_propose", "kb_edit", "kb_manage"];
const KB_FINISH = 90;                                             // knowledge.FINISH_PCT
const STOCK_T = new Set(["materials", "suppliers", "stock_locations", "stock_docs", "stock_moves", "stock_lots", "stock_settings",
  "stock_requests", "stock_approvals", "material_docs"]);
const EQUIP_T = new Set(["equipment", "equipment_events", "equipment_docs", "stock_locations", "stock_settings",
  "instrument_moves"]);  // 3.33
const EQ_MONEY = ["price", "salvage", "market_value", "replace_cost", "reserve_monthly", "disposal_amount", "residual"];
const PHONE_PERMS = ["stock_view", "stock_ops", "stock_edit", "stock_approve", "equipment", "accounting"];  // a list before 3.25
const PERM_RE = /^[a-z][a-z0-9_]{1,39}$/;   // 3.25: every right of the position (app/auth.py PERM_KEYS) — `can` reads the stock's
const HASH_RE = /^pbkdf2\$\d+\$[0-9a-f]+\$[0-9a-f]+$/;
const PASS_MAX = 256;
const MAX_PUSH = 500;
const PIN_FAILS = 5;
const LOCK_MIN = 15;
const SESSION_H = 12;                 // a session of a phone of the clinic code (anyone's)
const OWN_DAYS = 30;                  // 3.32.2: a session on one's own phone, since its last use
const MAIN = "Основной склад";
const BUCKET = "dd-photos";
const PHOTO_MAX = 3_000_000;          // bytes of one photo (the phone sends ~1200 px JPEG, 150–300 KB)
const PHOTO_WAITING = 300;            // photos of a clinic no laptop has taken yet
const PHOTO_BYTES = 250_000_000;      // and their bytes (the free plan has 1 GB of storage)
const PHOTO_CLAIM_MIN = 10;           // a laptop that took the list has the photos to itself this long
const PHOTO_KEEP_DAYS = 30;           // a photo nobody took is not kept for ever
const MEDIA_BUCKET = "dd-media";      // 3.33: videos (a 480 px copy) and PDF instructions of the cards: <tenant>/<file id>.mp4|.pdf
const MEDIA_MAX = 20 * 1024 * 1024;   // bytes of one file (the bucket's own limit too)
const MEDIA_BYTES = 1_000_000_000;    // 3.34: of a clinic — its videos and PDFs and the photos waiting (the plan has 1 GB of storage)
const MEDIA_DEMO_BYTES = 60_000_000;  // of a demo clinic
const MEDIA_URL_S = 3600;             // a phone plays or opens one by a signed URL of an hour
const MEDIA_EXT: Record<string, string> = { mp4: "video/mp4", pdf: "application/pdf" };
const FID_RE = /^[A-Za-z0-9_-]{3,80}$/;  // the id of a file of the program (patient_files.id)
const RECOG_KEEP_H = 24;              // 3.32: a photo of a package no card was made of
const RECOG_CLAIM_S = 180;            // a laptop reading a photo has it to itself this long (Gemma on a processor: about a minute)
const RECOG_WAITING = 20;             // photos of a clinic waiting to be read at once
const RECOG_HOT_MIN = 10;             // after «Новый материал» opens on a phone, the laptops look for photos every few seconds
const RECOG_READY_MIN = 3;            // a laptop that read photos (or said it can) this recently answers soon
const NEW_PER_IP = 5;                 // new clinics from one address a day (3.18.2: a laptop makes its clinic itself)
const NEW_PER_HOUR = 60;              // and from everywhere an hour
const DEMO_KEEP_DAYS = 30;            // a demo clinic no laptop has opened this long goes
const INVITE_H = 24;                  // a code for another computer of the clinic
const PAIR_MIN = 15;                  // 3.18.3: the personal QR «Подключить мой телефон»
const PIN_ROUNDS = 240_000;           // the PIN a person makes up on a bound phone: PBKDF2-SHA256, as the laptops hash theirs
// 3.25: an unknown login costs the same PBKDF2 as a known one — the answer's time does not tell which logins exist
const DUMMY_HASH = `pbkdf2$${PIN_ROUNDS}$${"00".repeat(16)}$${"00".repeat(32)}`;
const LOCKED = (w: number) => `Слишком много неудачных попыток входа. Подождите ${w} мин.`;

// ------------------------------------------------------------------------------------------------------------- helpers --
class E extends Error {
  constructor(msg: string, public code = 400) { super(msg); }
}

const ORIGINS = [/^https:\/\/dental-desk-stock(-[a-z0-9-]+)?\.vercel\.app$/, /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/];
// 3.24.7: more addresses of the phone app (a build's own domain, app/brand.json «phone_url») are rows of dd.origins, not code:
// the repository stays without a clinic's name. Read at most once a minute; a failed read keeps the last list.
let extraOrigins = new Set<string>(), originsAt = 0;
async function loadOrigins() {
  if (Date.now() - originsAt < 60_000) return;
  originsAt = Date.now();
  try {
    const rows = await sql`select origin from dd.origins`;
    extraOrigins = new Set(rows.map((r: any) => String(r.origin)));
  } catch { /* the table is not there yet: the built-in addresses only */ }
}

function cors(req: Request): Record<string, string> {
  const o = req.headers.get("origin") || "";
  const h: Record<string, string> = { "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "content-type, x-dd-token, x-dd-device, x-dd-session", "Access-Control-Max-Age": "86400",
    "Vary": "Origin" };
  if (ORIGINS.some((r) => r.test(o)) || extraOrigins.has(o)) h["Access-Control-Allow-Origin"] = o;
  return h;
}

function json(req: Request, obj: unknown, code = 200) {
  return new Response(JSON.stringify(obj), { status: code,
    headers: { ...cors(req), "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" } });
}

const hex = (b: ArrayBuffer | Uint8Array) => [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
const sha = async (s: string) => hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)));
const rnd = (n: number) => { const b = new Uint8Array(n); crypto.getRandomValues(b); return b; };
const token = () => btoa(String.fromCharCode(...rnd(32))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const hid = (n: number) => hex(rnd(n));
const norm = (code: unknown) => String(code ?? "").toUpperCase().replace(/[^A-Z0-9]/g, "");
const clean = (v: unknown, n = 300) => String(v ?? "").trim().slice(0, n);
const r3 = (x: number) => Math.round(x * 1000) / 1000;
const r2 = (x: number) => Math.round(x * 100) / 100;
const ks = (key: unknown[]) => JSON.stringify(key);

function num(v: unknown, name = "Количество"): number {
  if (v === null || v === undefined || v === "") return 0;
  const x = Number(String(v).replace(",", ".").replace(/\s/g, ""));
  if (!Number.isFinite(x)) throw new E(`${name}: введите число`);
  return r3(x);
}

function day(v: unknown, name = "Дата"): string {
  const s = String(v ?? "").trim();
  if (!s) return "";
  let m, y = 0, mo = 0, d = 0;
  if ((m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/))) [y, mo, d] = [+m[1], +m[2], +m[3]];
  else if ((m = s.match(/^(\d{1,2})\.(\d{1,2})\.(\d{4})$/))) [y, mo, d] = [+m[3], +m[2], +m[1]];
  else if ((m = s.match(/^(\d{4})-(\d{1,2})$/))) { [y, mo] = [+m[1], +m[2]]; d = new Date(Date.UTC(y, mo, 0)).getUTCDate(); }
  else if ((m = s.match(/^(\d{1,2})\.(\d{4})$/))) { [y, mo] = [+m[2], +m[1]]; d = new Date(Date.UTC(y, mo, 0)).getUTCDate(); }
  else throw new E(`${name}: укажите дату, например 31.12.2027`);
  const t = new Date(Date.UTC(y, mo - 1, d));
  if (mo < 1 || mo > 12 || t.getUTCDate() !== d) throw new E(`${name}: такой даты нет`);
  return t.toISOString().slice(0, 10);
}

async function checkPin(pin: string, stored: string | null): Promise<boolean> {
  const p = String(stored || "").split("$");
  if (p.length !== 4 || p[0] !== "pbkdf2") return false;
  const salt = new Uint8Array(p[2].match(/../g)!.map((x) => parseInt(x, 16)));
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(pin), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations: Number(p[1]) }, key, 256);
  const got = hex(bits);
  let diff = got.length ^ p[3].length;
  for (let i = 0; i < got.length && i < p[3].length; i++) diff |= got.charCodeAt(i) ^ p[3].charCodeAt(i);
  return diff === 0;
}

// 3.18.3: the PIN a person makes up on their phone — hashed here (PBKDF2-SHA256, the format of the laptops: checkPin reads it).
async function makePin(pin: string): Promise<string> {
  const salt = rnd(16);
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(pin), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations: PIN_ROUNDS }, key, 256);
  return `pbkdf2$${PIN_ROUNDS}$${hex(salt)}$${hex(bits)}`;
}

// Same digits, a run up or down («123456», «987654») or a repeated pair/triple («121212», «123123») — as app/auth.py _weak_pin.
function weakPin(pin: string): boolean {
  return new Set(pin).size <= 2 || "01234567890123".includes(pin) || "98765432109876".includes(pin)
    || pin.slice(0, 3) === pin.slice(3) || pin.slice(0, 2).repeat(3) === pin;
}

function checkNewPin(pin: unknown): string {
  const p = String(pin ?? "");
  if (!/^\d{6}$/.test(p)) throw new E("ПИН-код — 6 цифр");
  if (weakPin(p)) throw new E("Слишком простой ПИН-код (одинаковые цифры или подряд) — придумайте другой");
  return p;
}

// Rows of patients never stay here: `patient_id`/`patient_name` are dropped (in stock_approvals.payload they are emptied —
// the laptops read the keys).
function hide(t: string, row: any): any {
  if (!row || typeof row !== "object") return row ?? null;
  const r = { ...row };
  delete r.patient_id;
  delete r.patient_name;
  if (t === "stock_approvals" && typeof r.payload === "string") {
    try {
      const p = JSON.parse(r.payload);
      if (p && typeof p === "object" && (p.patient_id || p.patient_name)) {
        p.patient_id = ""; p.patient_name = "";
        r.payload = JSON.stringify(p);
      }
    } catch { /* not JSON: left as it is */ }
  }
  return r;
}

// ------------------------------------------------------------------------------------------------- photos: the bucket --
const SB_URL = (Deno.env.get("SUPABASE_URL") || "").replace(/\/+$/, "");
function storageAuth(): Record<string, string> {
  let secret = "";
  try { secret = JSON.parse(Deno.env.get("SUPABASE_SECRET_KEYS") || "{}").default || ""; } catch { /* no new keys */ }
  if (secret) return { apikey: secret };
  const legacy = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") || "";
  return { apikey: legacy, Authorization: `Bearer ${legacy}` };
}
async function storage(method: string, path: string, body?: BodyInit, headers: Record<string, string> = {}) {
  const r = await fetch(`${SB_URL}/storage/v1/${path}`, { method, headers: { ...storageAuth(), ...headers }, body });
  if (!r.ok) throw new Error(`storage ${method} ${path.split("/")[0]}: ${r.status} ${(await r.text().catch(() => "")).slice(0, 200)}`);
  return r;
}
const putObject = (p: string, bytes: Uint8Array) =>
  storage("POST", `object/${BUCKET}/${p}`, bytes, { "Content-Type": "image/jpeg", "x-upsert": "true", "Cache-Control": "no-store" });
const getObject = async (p: string) => new Uint8Array(await (await storage("GET", `object/authenticated/${BUCKET}/${p}`)).arrayBuffer());
const dropObjects = (paths: string[]) => paths.length
  ? storage("DELETE", `object/${BUCKET}`, JSON.stringify({ prefixes: paths }), { "Content-Type": "application/json" }) : null;

// 3.33: the videos and instructions of a clinic in MEDIA_BUCKET — the names in its folder («F-….mp4») and their sizes
async function mediaList(tenant: string): Promise<{ name: string; size: number }[]> {
  const out: { name: string; size: number }[] = [];
  for (let off = 0; off < 20000; off += 1000) {
    const page = await (await storage("POST", `object/list/${MEDIA_BUCKET}`, JSON.stringify({ prefix: `${tenant}/`, limit: 1000,
      offset: off, sortBy: { column: "name", order: "asc" } }), { "Content-Type": "application/json" })).json();
    const list = Array.isArray(page) ? page : [];
    for (const o of list) if (o && o.id && o.name) out.push({ name: String(o.name), size: Number(o.metadata?.size) || 0 });
    if (list.length < 1000) break;
  }
  return out;
}
const dropMedia = async (paths: string[]): Promise<number> => {
  if (!paths.length) return 0;
  const r = await storage("DELETE", `object/${MEDIA_BUCKET}`, JSON.stringify({ prefixes: paths }), { "Content-Type": "application/json" });
  const gone = await r.json().catch(() => []);
  return Array.isArray(gone) ? gone.length : 0;
};
// a signed URL of an object for a phone; null — there is no such object (no laptop has sent it yet)
async function signedMedia(path: string): Promise<string | null> {
  const r = await fetch(`${SB_URL}/storage/v1/object/sign/${MEDIA_BUCKET}/${path}`, { method: "POST",
    headers: { ...storageAuth(), "Content-Type": "application/json" }, body: JSON.stringify({ expiresIn: MEDIA_URL_S }) });
  const text = await r.text().catch(() => "");
  if (!r.ok) {
    if (r.status === 404 || /not.?found/i.test(text)) return null;
    throw new Error(`storage sign ${MEDIA_BUCKET}: ${r.status} ${text.slice(0, 200)}`);
  }
  let u = "";
  try { const j = JSON.parse(text); u = String(j.signedURL || j.signedUrl || ""); } catch { /* not JSON */ }
  if (!u) throw new Error(`storage sign ${MEDIA_BUCKET}: no URL`);
  return `${SB_URL}/storage/v1${u.startsWith("/") ? "" : "/"}${u}`;
}

function unb64(s: string): Uint8Array {
  const bin = atob(s), u = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  return u;
}
function b64(u: Uint8Array): string {
  let s = "";
  for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000));
  return btoa(s);
}
/** The width and height of a JPEG from its frame header, or null when the bytes are not a JPEG. */
function jpegSize(u: Uint8Array): { w: number; h: number } | null {
  if (u.length < 64 || u[0] !== 0xff || u[1] !== 0xd8 || u[2] !== 0xff) return null;
  let i = 2;
  while (i + 9 < u.length) {
    if (u[i] !== 0xff) return null;
    const m = u[i + 1];
    if (m === 0xff) { i++; continue; }
    if (m === 0xd8 || m === 0x01 || (m >= 0xd0 && m <= 0xd7)) { i += 2; continue; }
    const len = (u[i + 2] << 8) | u[i + 3];
    if (len < 2) return null;
    if (m >= 0xc0 && m <= 0xcf && m !== 0xc4 && m !== 0xc8 && m !== 0xcc) {
      const h = (u[i + 5] << 8) | u[i + 6], w = (u[i + 7] << 8) | u[i + 8];
      return w > 0 && h > 0 ? { w, h } : null;
    }
    i += 2 + len;
  }
  return null;
}

function ip(req: Request) {
  return (req.headers.get("x-forwarded-for") || "").split(",")[0].trim() || "?";
}

// --------------------------------------------------------------------------------------------------------- the clinic --
type Ctx = { tenant: any; device: any; user?: any; perms: Set<string>; node: string };

async function laptop(req: Request): Promise<Ctx> {
  const t = req.headers.get("x-dd-token") || "";
  if (!t) throw new E("Компьютер не подключён к облаку склада", 401);
  const [d] = await sql`select d.*, row_to_json(t.*) as tenant from dd.devices d join dd.tenants t on t.id = d.tenant_id
                        where d.token_hash = ${await sha(t)} and d.kind = 'laptop' and not d.revoked`;
  if (!d) throw new E("Этот компьютер отключён от облака склада. Подключите его заново.", 401);
  if (d.tenant.status !== "active") throw new E("Облако склада клиники отключено. Свяжитесь с поддержкой.", 403);
  sql`update dd.devices set last_seen = now() where id = ${d.id}`.catch(() => {});
  return { tenant: d.tenant, device: d, perms: new Set(), node: "" };
}

async function phoneDevice(req: Request) {
  const t = req.headers.get("x-dd-device") || "";
  if (!t) throw new E("Телефон не подключён к клинике", 401);
  const [d] = await sql`select d.*, row_to_json(t.*) as tenant from dd.devices d join dd.tenants t on t.id = d.tenant_id
                        where d.token_hash = ${await sha(t)} and d.kind = 'phone' and not d.revoked`;
  if (!d || d.tenant.status !== "active")
    throw new E("Телефон отключён от клиники. Подключите его заново: на компьютере «Подключить мой телефон».", 401);
  return d;
}

async function phone(req: Request): Promise<Ctx> {
  const s = req.headers.get("x-dd-session") || "";
  if (!s) throw new E("Войдите по ПИН-коду", 401);
  const [r] = await sql`select s.*, row_to_json(st.*) as staff, row_to_json(t.*) as tenant, row_to_json(d.*) as device
                        from dd.sessions s join dd.staff st on st.tenant_id = s.tenant_id and st.login = s.login
                        join dd.tenants t on t.id = s.tenant_id join dd.devices d on d.id = s.device_id
                        where s.token_hash = ${await sha(s)} and s.expires_at > now()`;
  // 3.18.3: the person is still active and still has the way the session was opened: the PIN made at the computer or this
  // phone bound to them; 3.25: or the password of the program («password»)
  const bound = r && r.device.login === r.login && !!r.device.pin_hash;
  const way = r && (r.via === "password" ? !!r.staff.pass_hash : !!(r.staff.pin_hash || bound));
  if (!r || !r.staff.active || !way || r.device.revoked || r.tenant.status !== "active")
    throw new E("Войдите заново", 401);
  // 3.32.2: on one's own phone the session goes on while it is used (a dismissal and the rights still end it above, at once)
  (bound ? sql`update dd.sessions set last_seen = now(), expires_at = greatest(expires_at, now() + ${OWN_DAYS + " days"}::interval)
               where token_hash = ${r.token_hash}`
    : sql`update dd.sessions set last_seen = now() where token_hash = ${r.token_hash}`).catch(() => {});
  return { tenant: r.tenant, device: r.device, user: r.staff, perms: new Set(r.staff.perms || []), node: "p" + r.device.id };
}

function localNow(ctx: Ctx) {
  const t = new Date(Date.now() + Number(ctx.tenant.tz_offset ?? 180) * 60000).toISOString();
  return t.slice(0, 10) + " " + t.slice(11, 19);
}

function need(ctx: Ctx, ...any: string[]) {
  if (!any.some((p) => ctx.perms.has(p))) throw new E("У вашей должности нет на это права", 403);
}

// ---------------------------------------------------------------------------------------------------- laptop routes --
// The secrets of its clinic a laptop sends (3.18.2): only their hashes are kept.
async function keyHashes(f: any): Promise<string[]> {
  const keys = (Array.isArray(f.keys) ? f.keys : []).slice(0, 4).map((k: unknown) => String(k ?? ""))
    .filter((k: string) => /^[A-Za-z0-9_-]{40,100}$/.test(k));
  return [...new Set(await Promise.all(keys.map((k: string) => sha("DDK" + k))))];
}

// (the hashes go as one string: hex, no commas — a text[] parameter reaches the database as a bare string)
const hashArr = (hs: string[]) => hs.join(",");

async function bindKeys(tenant: string, f: any) {
  const hs = await keyHashes(f);
  if (hs.length) await sql`select dd.bind_keys(${tenant}, string_to_array(${hashArr(hs)}::text, ','))`;
}

async function newLaptop(t: any, f: any) {
  const id = hid(8), tok = token();
  await sql`insert into dd.devices(id, tenant_id, kind, name, token_hash, version, last_seen)
            values (${id}, ${t.id}, 'laptop', ${clean(f.name, 80) || "Компьютер"}, ${await sha(tok)}, ${clean(f.version, 20)}, now())`;
  if (Number.isFinite(Number(f.tz))) await sql`update dd.tenants set tz_offset = ${Math.round(Number(f.tz))} where id = ${t.id}`;
  const pc = String(t.phone_code || "");
  return { device: id, token: tok, tenant: t.id, name: t.name, demo: !!t.demo, phone_code: pc ? pc.slice(0, 4) + "-" + pc.slice(4) : "",
    api: API };
}

async function join(req: Request, f: any) {
  const code = norm(f.code);
  const bad = await sql`select n, since from dd.ip_fails where ip = ${"j:" + ip(req)}`;
  if (bad[0] && bad[0].n >= 10 && Date.now() - new Date(bad[0].since).getTime() < LOCK_MIN * 60000)
    throw new E(`Слишком много неверных кодов. Подождите ${LOCK_MIN} минут.`, 429);
  // the provider's code (DDS + 16) or one a laptop of the clinic made for another computer (DDS + 12, a day)
  const h = await sha(code);
  const [t] = code.length >= 15 ? await sql`select * from dd.tenants where join_hash = ${h}
                                            union all select t.* from dd.invites i join dd.tenants t on t.id = i.tenant_id
                                            where i.hash = ${h} and i.expires_at > now() limit 1` : [];
  if (!t) {
    await sql`insert into dd.ip_fails(ip, n, since) values (${"j:" + ip(req)}, 1, now()) on conflict (ip) do update set
              n = case when dd.ip_fails.since < now() - interval '15 minutes' then 1 else dd.ip_fails.n + 1 end,
              since = case when dd.ip_fails.since < now() - interval '15 minutes' then now() else dd.ip_fails.since end`;
    throw new E("Код подключения не подходит или устарел. Проверьте его.", 403);
  }
  if (t.status !== "active") throw new E("Облако склада клиники отключено. Свяжитесь с поддержкой.", 403);
  if (!!t.demo !== !!f.demo)
    throw new E(t.demo ? "Это код демо-склада: настоящий склад к нему не подключить." : "Программа в демо-режиме: к настоящему складу её не подключить.", 409);
  await bindKeys(t.id, f);
  return await newLaptop(t, f);
}

// 3.18.2: a laptop connects by the secret of its clinic. Found — it joins that clinic (another computer of the clinic made
// it); not found — with `create` a new clinic is made (a few a day from one address), without it the laptop learns there
// is none yet (it asks again later: a computer of the clinic may make it meanwhile).
async function register(req: Request, f: any) {
  const hs = await keyHashes(f);
  if (!hs.length) throw new E("Обновите программу: этот компьютер не знает ключа клиники", 400);
  const demo = !!f.demo;
  const name = clean(f.clinic, 100);
  const reg = async (create: boolean) =>
    (await sql`select dd.register(string_to_array(${hashArr(hs)}::text, ','), ${demo ? (name ? "Демо · " + name : "Демо-клиника") : name}::text, ${demo}::boolean, ${create}::boolean) as r`)[0].r;
  let r = await reg(false);
  if (!r.tenant) {
    if (!f.create) return { tenant: null };
    const key = "r:" + ip(req);
    const [b] = await sql`select n, since from dd.ip_fails where ip = ${key}`;
    if (b && b.n >= NEW_PER_IP && Date.now() - new Date(b.since).getTime() < 864e5)
      throw new E("С этого адреса сегодня уже подключили много новых клиник. Попробуйте завтра или напишите в поддержку.", 429);
    const [n] = await sql`select count(*)::int as n from dd.tenants where created_at > now() - interval '1 hour'`;
    if (n.n >= NEW_PER_HOUR) throw new E("Облако склада сейчас перегружено подключениями. Попробуйте через час.", 429);
    await cleanDemo();
    r = await reg(true);
    if (r.created)
      await sql`insert into dd.ip_fails(ip, n, since) values (${key}, 1, now()) on conflict (ip) do update set
                n = case when dd.ip_fails.since < now() - interval '1 day' then 1 else dd.ip_fails.n + 1 end,
                since = case when dd.ip_fails.since < now() - interval '1 day' then now() else dd.ip_fails.since end`;
  }
  const [t] = await sql`select * from dd.tenants where id = ${r.tenant}`;
  if (t.status !== "active") throw new E("Облако склада клиники отключено. Свяжитесь с поддержкой.", 403);
  if (!!t.demo !== demo) throw new E("Демо-склад и настоящий склад не смешиваются. Обновите программу.", 409);
  return { ...(await newLaptop(t, f)), created: !!r.created };
}

// Demo clinics nobody has opened for a month go with their rows and photos.
async function cleanDemo() {
  const old = await sql`select t.id from dd.tenants t where t.demo and t.created_at < now() - ${DEMO_KEEP_DAYS + " days"}::interval
                        and not exists (select 1 from dd.devices d where d.tenant_id = t.id
                                        and coalesce(d.last_seen, d.created_at) > now() - ${DEMO_KEEP_DAYS + " days"}::interval)
                        limit 20`;
  for (const t of old) await dropTenant(t.id).catch((e) => console.error("demo clean", e));
}

async function dropTenant(id: string) {
  const ph = await sql`select path from dd.photos where tenant_id = ${id}`;
  if (ph.length) await dropObjects(ph.map((r: any) => r.path));
  // 3.33: its videos and instructions (a bucket not made yet: nothing to drop)
  const md = await mediaList(id).catch(() => []);
  if (md.length) await dropMedia(md.map((o) => `${id}/${o.name}`)).catch((e) => console.error("media: drop", e));
  await sql`delete from dd.tenants where id = ${id}`;
}

// A code for another computer of the clinic that is not in its network: typed there once, works a day.
async function invite(ctx: Ctx) {
  await sql`delete from dd.invites where expires_at < now()`;
  const [n] = await sql`select count(*)::int as n from dd.invites where tenant_id = ${ctx.tenant.id}`;
  if (n.n >= 20) throw new E("Кодов уже много — подождите, пока старые истекут (сутки)", 429);
  const [r] = await sql`select dd.rand_code(12) as c`;
  const raw = String(r.c);
  await sql`insert into dd.invites(hash, tenant_id, device_id, expires_at)
            values (${await sha("DDS" + raw)}, ${ctx.tenant.id}, ${ctx.device.id}, now() + ${INVITE_H + " hours"}::interval)`;
  return { code: `DDS-${raw.slice(0, 4)}-${raw.slice(4, 8)}-${raw.slice(8, 12)}`, hours: INVITE_H };
}

async function status(ctx: Ctx, f: any) {
  const t = ctx.tenant;
  if (f.version) await sql`update dd.devices set version = ${clean(f.version, 20)} where id = ${ctx.device.id}`;
  if (Number.isFinite(Number(f.tz))) await sql`update dd.tenants set tz_offset = ${Math.round(Number(f.tz))} where id = ${t.id}`;
  if (clean(f.clinic, 120)) await sql`update dd.tenants set name = ${clean(f.clinic, 120)} where id = ${t.id} and name = ''`;
  await bindKeys(t.id, f);  // 3.18.2: a laptop connected by a code tells the secret of its clinic — its other computers come here by themselves
  const devices = await sql`select id, kind, name, version, created_at, last_seen, login from dd.devices
                            where tenant_id = ${t.id} and not revoked order by kind, created_at`;
  const pc = String(t.phone_code || "");
  const [ph] = await sql`select count(*)::int as n from dd.photos where tenant_id = ${t.id}`;
  return { tenant: t.id, name: t.name, seq: Number(t.seq), phone_code: pc ? pc.slice(0, 4) + "-" + pc.slice(4) : "",
    device: ctx.device.id, devices, photos: ph.n, demo: !!t.demo, api: API };
}

function checkKey(k: unknown) {
  if (typeof k !== "string" || k.length > 300 || !k.startsWith("[")) throw new E("Неверная строка");
  try { if (!Array.isArray(JSON.parse(k))) throw 0; } catch { throw new E("Неверная строка"); }
}

async function push(ctx: Ctx, f: any) {
  const ch = f.changes;
  if (!Array.isArray(ch) || ch.length > MAX_PUSH) throw new E("Слишком много изменений за раз");
  const out = [];
  const skipped = [];
  for (const c of ch) {
    if (!TABLES.includes(c?.t) || typeof c.ver !== "string" || !c.ver || c.ver.length > 80) { skipped.push([c?.t, c?.k]); continue; }
    checkKey(c.k);
    if (c.row !== null && typeof c.row !== "object") { skipped.push([c.t, c.k]); continue; }
    out.push({ t: c.t, k: c.k, ver: c.ver, base: c.base ?? null, vv: c.vv ?? null, row: hide(c.t, c.row), pbase: hide(c.t, c.pbase),
      pvv: c.pvv ?? null, origin: clean(c.origin, 40) });
  }
  const [r] = await sql`select dd.push(${ctx.tenant.id}, ${ctx.device.id}, ${sql.json(out)}::jsonb) as r`;
  return { ...r.r, skipped };
}

async function pullRows(tenant: string, since: number, limit: number) {
  const [r] = await sql`select dd.pull(${tenant}, ${since}, ${limit}) as r`;
  return r.r as { rows: any[]; seq: number };
}

async function lpull(ctx: Ctx, f: any) {
  const lim = Math.max(1, Math.min(Number(f.limit) || 500, 1000));
  const r = await pullRows(ctx.tenant.id, Number(f.since) || 0, lim);
  return { rows: r.rows, seq: r.seq, more: r.rows.length >= lim };
}

const hashOf = (v: unknown) => { const s = String(v || ""); return s.length <= 300 && HASH_RE.test(s) ? s : null; };

async function staff(ctx: Ctx, f: any) {
  const v = Math.max(0, Math.min(Math.trunc(Number(f.v) || 0), 9));
  const list = (Array.isArray(f.staff) ? f.staff : []).slice(0, 500).map((u: any) => ({
    login: clean(u.login, 60).toLowerCase(), name: clean(u.name, 120), role: clean(u.role, 40), role_title: clean(u.role_title, 80),
    perms: [...new Set((Array.isArray(u.perms) ? u.perms : []).map((p: unknown) => String(p))
      .filter((p: string) => v >= 3 ? PERM_RE.test(p) : PHONE_PERMS.includes(p)))].slice(0, 100),
    pin_hash: hashOf(u.pin_hash), pin_at: clean(u.pin_at, 20) || null,
    // 3.25 (`v` 3): who may sign in, and the hash of the password of the program
    active: v >= 3 ? u.active === true : undefined, pass_hash: v >= 3 && u.active === true ? hashOf(u.pass_hash) : null,
  })).filter((u: any) => u.login);
  // 3.18.3: `v` 2 — the whole list (everyone with rights of the stock); 3.25: `v` 3 — everyone, every right, the password's hash
  const [r] = await sql`select dd.set_staff(${ctx.tenant.id}, ${sql.json(list)}::jsonb, ${v >= 2}::boolean, ${v}::int) as n`;
  return { ok: true, staff: r.n };
}

// 3.18.3 «Подключить мой телефон»: a one-time token of the person signed in at the laptop (the laptop sent the staff just
// before, so the cloud knows their rights). A new one replaces the person's unused ones; only its hash is kept.
async function pair(ctx: Ctx, f: any) {
  const lg = clean(f.login, 60).toLowerCase();
  const [u] = await sql`select login, name, active from dd.staff where tenant_id = ${ctx.tenant.id} and login = ${lg}`;
  if (!u || !u.active) throw new E("Учётная запись сотрудника не активна — телефон не подключить", 403);
  await sql`delete from dd.pairs where expires_at < now() - interval '1 day'`;
  await sql`delete from dd.pairs where tenant_id = ${ctx.tenant.id} and login = ${lg} and used_at is null`;
  const [r] = await sql`select dd.rand_code(20) as c`;
  const raw = String(r.c);
  await sql`insert into dd.pairs(hash, tenant_id, login, expires_at)
            values (${await sha("DDP" + raw)}, ${ctx.tenant.id}, ${lg}, now() + ${PAIR_MIN + " minutes"}::interval)`;
  return { token: raw, minutes: PAIR_MIN, name: u.name };
}

// The photos of equipment waiting for a laptop, oldest first. Those given are claimed for this laptop for a while, so another
// laptop syncing at the same moment does not take the same photo too.
async function photos(ctx: Ctx, f: any) {
  const lim = Math.max(1, Math.min(Number(f.limit) || 10, 50));
  const old = await sql`delete from dd.photos where tenant_id = ${ctx.tenant.id}
                        and created_at < now() - ${PHOTO_KEEP_DAYS + " days"}::interval returning path`;
  if (old.length) await Promise.resolve(dropObjects(old.map((r: any) => r.path))).catch((e) => console.error("photos: old", e));
  const rows = await sql`update dd.photos p set claimed_by = ${ctx.device.id}, claimed_at = now()
                         where p.tenant_id = ${ctx.tenant.id} and p.id in (
                           select id from dd.photos where tenant_id = ${ctx.tenant.id}
                           and (${!!f.materials}::boolean or material_id = '')
                           and (claimed_by is null or claimed_by = ${ctx.device.id}
                                or claimed_at < now() - ${PHOTO_CLAIM_MIN + " minutes"}::interval)
                           order by created_at limit ${lim} for update skip locked)
                         returning id, equipment_id, material_id, inv_number, size, width, height, taken_by, taken_name, taken_role, taken_at, created_at`;
  const [n] = await sql`select count(*)::int as n from dd.photos where tenant_id = ${ctx.tenant.id}`;
  rows.sort((a: any, b: any) => String(a.created_at).localeCompare(String(b.created_at)));
  if (!f.recog) return { photos: rows, waiting: n.n };
  // 3.32: a laptop that reads packages says so with every sync — the phones then wait for it; it hears of a photo waiting
  await sql`update dd.tenants set recog_at = now() where id = ${ctx.tenant.id}`;
  return { photos: rows, waiting: n.n, ...(await recogState(ctx)) };
}

// ------------------------------------------------------------------------------------- 3.32: the photo of a package --
async function recogState(ctx: Ctx) {
  const [r] = await sql`select (select count(*)::int from dd.recog where tenant_id = ${ctx.tenant.id} and status = 'new') as n,
                               coalesce((select recog_until > now() from dd.tenants where id = ${ctx.tenant.id}), false) as hot`;
  return { recog: r.n, hot: r.hot };
}
async function recogReady(ctx: Ctx): Promise<boolean> {
  const [t] = await sql`select coalesce(recog_at > now() - ${RECOG_READY_MIN + " minutes"}::interval, false) as ok
                        from dd.tenants where id = ${ctx.tenant.id}`;
  return !!t?.ok;
}
async function recogHello(ctx: Ctx) {
  need(ctx, "stock_edit");
  await sql`update dd.tenants set recog_until = now() + ${RECOG_HOT_MIN + " minutes"}::interval where id = ${ctx.tenant.id}`;
  return { ready: await recogReady(ctx) };
}
// the photo waits for a laptop; its id is the phone's own, so a repeat after a lost answer is one photo
async function recogAdd(ctx: Ctx, f: any) {
  need(ctx, "stock_edit");
  const id = clean(f.op, 80);
  if (!/^[A-Za-z0-9_-]{8,80}$/.test(id)) throw new E("Неверная операция");
  const [had] = await sql`select id from dd.recog where tenant_id = ${ctx.tenant.id} and id = ${id}`;
  if (!had) {
    const bytes = photoBytes(f);
    if (!jpegSize(bytes)) throw new E("Можно отправить только фото в формате JPEG");
    await recogClean(ctx);
    const [w] = await sql`select count(*)::int as n from dd.recog where tenant_id = ${ctx.tenant.id} and status <> 'done'`;
    if (w.n >= RECOG_WAITING) throw new E("Много фото ждут распознавания — подождите минуту", 429);
    await roomForPhoto(ctx, bytes.length);
    const path = `${ctx.tenant.id}/r-${id}.jpg`;
    await putObject(path, bytes);
    await sql`insert into dd.recog(tenant_id, id, login, path, size, barcode)
              values (${ctx.tenant.id}, ${id}, ${ctx.user.login}, ${path}, ${bytes.length}, ${clean(f.barcode, 60).replace(/\s+/g, "")})
              on conflict (tenant_id, id) do nothing`;
  }
  await sql`update dd.tenants set recog_until = now() + ${RECOG_HOT_MIN + " minutes"}::interval where id = ${ctx.tenant.id}`;
  return { id, status: "wait", ready: await recogReady(ctx) };
}
async function recogGet(ctx: Ctx, f: any) {
  need(ctx, "stock_edit");
  const [r] = await sql`select id, status, result, claimed_at > now() - ${RECOG_CLAIM_S + " seconds"}::interval as busy,
                               extract(epoch from now() - created_at)::int as age
                        from dd.recog where tenant_id = ${ctx.tenant.id} and id = ${clean(f.id, 80)}`;
  if (!r) throw new E("Фото уже нет в облаке — сфотографируйте ещё раз", 404);
  if (r.status === "done") return { id: r.id, status: "done", result: r.result };
  return { id: r.id, status: r.busy ? "work" : "wait", age: r.age, ready: await recogReady(ctx), ...(r.result ? { result: r.result } : {}) };
}
// the photos nobody made a card of, a day later (with their pictures)
async function recogClean(ctx: Ctx) {
  const old = await sql`delete from dd.recog where tenant_id = ${ctx.tenant.id}
                        and created_at < now() - ${RECOG_KEEP_H + " hours"}::interval returning path`;
  if (old.length) await Promise.resolve(dropObjects(old.map((r: any) => r.path))).catch((e) => console.error("recog: old", e));
}
// a laptop takes the oldest photo waiting (a laptop without the AI leaves it a few seconds to one with it: `min_age`)
async function lrecog(ctx: Ctx, f: any) {
  await recogClean(ctx);
  await sql`update dd.tenants set recog_at = now() where id = ${ctx.tenant.id}`;
  const age = Math.max(0, Math.min(Number(f.min_age) || 0, 120));
  const [r] = await sql`update dd.recog set claimed_by = ${ctx.device.id}, claimed_at = now()
                        where tenant_id = ${ctx.tenant.id} and id = (
                          select id from dd.recog where tenant_id = ${ctx.tenant.id} and status = 'new'
                          and created_at < now() - ${age + " seconds"}::interval
                          and (claimed_by is null or claimed_at < now() - ${RECOG_CLAIM_S + " seconds"}::interval)
                          order by created_at limit 1 for update skip locked)
                        returning id, path, barcode`;
  const st = await recogState(ctx);
  if (!r) return { item: null, ...st };
  let data = "";
  try { data = b64(await getObject(r.path)); } catch (e) {
    console.error("recog: object", e);
    await sql`update dd.recog set status = 'done', result = ${sql.json({ fields: {}, engine: "none", error: "Фото потерялось в облаке" })}::jsonb
              where tenant_id = ${ctx.tenant.id} and id = ${r.id}`;
    return { item: null, ...st };
  }
  return { item: { id: r.id, data, barcode: r.barcode }, ...st };
}
async function lrecogDone(ctx: Ctx, f: any) {
  const id = clean(f.id, 80), res = f.result && typeof f.result === "object" ? f.result : {};
  const text = JSON.stringify(res);
  if (text.length > 16000) throw new E("Слишком большой ответ", 413);
  const fields: Record<string, string> = {};
  for (const [k, v] of Object.entries(res.fields || {})) if (typeof v === "string" && /^[a-z_]{2,20}$/.test(k)) fields[k] = clean(v, 200);
  const out = { fields, engine: clean(res.engine, 10), error: clean(res.error, 300), seconds: Number(res.seconds) || 0, by: ctx.device.name };
  // `partial` — the reading of the text, in a second, while the AI still looks: the phone fills the fields with it at once
  const d = f.partial
    ? await sql`update dd.recog set result = ${sql.json(out)}::jsonb, claimed_at = now()
                where tenant_id = ${ctx.tenant.id} and id = ${id} and status <> 'done' and claimed_by = ${ctx.device.id} returning id`
    : await sql`update dd.recog set status = 'done', result = ${sql.json(out)}::jsonb, done_at = now()
                where tenant_id = ${ctx.tenant.id} and id = ${id} and status <> 'done' returning id`;
  return { done: d.length };
}

async function photo(ctx: Ctx, f: any) {
  const [p] = await sql`select id, path from dd.photos where tenant_id = ${ctx.tenant.id} and id = ${clean(f.id, 80)}`;
  if (!p) throw new E("Снимка уже нет в облаке", 404);
  return { id: p.id, data: b64(await getObject(p.path)) };
}

// The laptop has the photos in the gallery of their cards: the cloud forgets them (the picture first, then the row, so a
// failure leaves the row and the laptop confirms again next time).
async function photoDone(ctx: Ctx, f: any) {
  const ids = (Array.isArray(f.ids) ? f.ids : []).slice(0, 100).map((x: unknown) => clean(x, 80)).filter(Boolean);
  if (!ids.length) return { done: 0 };
  const rows = await sql`select id, path from dd.photos where tenant_id = ${ctx.tenant.id} and id = any(${sql.array(ids)}::text[])`;
  await dropObjects(rows.map((r: any) => r.path));
  const del = await sql`delete from dd.photos where tenant_id = ${ctx.tenant.id} and id = any(${sql.array(rows.map((r: any) => r.id))}::text[])
                        returning id`;
  return { done: del.length };
}

// ------------------------------------------------------------------------- 3.33: videos and instructions of the cards --
const fileIds = (v: unknown, n: number): string[] =>
  [...new Set((Array.isArray(v) ? v : []).slice(0, n).map((x: unknown) => clean(x, 80)).filter((x: string) => FID_RE.test(x)))];

// 3.34: the clinic's room — the bytes of its videos and PDFs and of its photos waiting (both buckets, measured here).
async function photoList(tenant: string): Promise<{ name: string; size: number }[]> {
  const out: { name: string; size: number }[] = [];
  for (let off = 0; off < 20000; off += 1000) {
    const page = await (await storage("POST", `object/list/${BUCKET}`, JSON.stringify({ prefix: `${tenant}/`, limit: 1000,
      offset: off, sortBy: { column: "name", order: "asc" } }), { "Content-Type": "application/json" })).json();
    const list = Array.isArray(page) ? page : [];
    for (const o of list) if (o && o.id && o.name) out.push({ name: String(o.name), size: Number(o.metadata?.size) || 0 });
    if (list.length < 1000) break;
  }
  return out;
}
async function usage(ctx: Ctx, but = "") {
  const md = (await mediaList(ctx.tenant.id)).filter((o) => !but || !o.name.startsWith(but + "."));
  const ph = await photoList(ctx.tenant.id).catch(() => []);
  const media = md.reduce((s, o) => s + o.size, 0), photos = ph.reduce((s, o) => s + o.size, 0);
  return { used: media + photos, limit: ctx.tenant.demo ? MEDIA_DEMO_BYTES : MEDIA_BYTES, media, photos };
}
async function mediaUsage(ctx: Ctx) {
  return await usage(ctx);
}

// Which of these files the cloud has (a laptop sends only the others; one another laptop sent already is not sent twice).
async function mediaHave(ctx: Ctx, f: any) {
  const ids = new Set(fileIds(f.ids, 500));
  if (!ids.size) return { have: [] };
  const have = new Set<string>();
  for (const o of await mediaList(ctx.tenant.id)) {
    const id = o.name.replace(/\.(mp4|pdf)$/, "");
    if (ids.has(id)) have.add(id);
  }
  return { have: [...have] };
}

// A signed upload URL (two hours) for one file: the laptop PUTs the 480 px copy of a video or the PDF there itself, so the file
// never passes through this function. The bucket refuses more than MEDIA_MAX too.
async function mediaUp(ctx: Ctx, f: any) {
  const id = clean(f.file_id, 80), ext = String(f.ext ?? "");
  if (!FID_RE.test(id)) throw new E("Неверный файл");
  if (!MEDIA_EXT[ext]) throw new E("В облако склада идут только видео MP4 и инструкции PDF");
  const size = Math.trunc(Number(f.size) || 0);
  if (size <= 0) throw new E("Пустой файл");
  if (size > MEDIA_MAX) throw new E(`Файл больше ${MEDIA_MAX / 1024 / 1024} МБ — в облако склада он не поместится`, 413);
  const room = await usage(ctx, id);
  if (room.used + size > room.limit)
    throw new E("В облаке клиники не осталось места — выключите «Вне клиники» у уроков, которые не нужны вне клиники", 507);
  const path = `${ctx.tenant.id}/${id}.${ext}`;
  const r = await (await storage("POST", `object/upload/sign/${MEDIA_BUCKET}/${path}`, "{}",
    { "Content-Type": "application/json", "x-upsert": "true" })).json();
  const u = String(r?.url || "");
  if (!u) throw new Error(`storage upload sign ${MEDIA_BUCKET}: no URL`);
  const url = `${SB_URL}/storage/v1${u.startsWith("/") ? "" : "/"}${u}`;
  return { url, token: new URL(url).searchParams.get("token") || "", path, mime: MEDIA_EXT[ext], max: MEDIA_MAX };
}

// The documents were deleted in the program: their copies go (a file of either kind — the laptop may not know which it sent).
async function mediaForget(ctx: Ctx, f: any) {
  const ids = fileIds(f.ids, 200);
  return { done: await dropMedia(ids.flatMap((id) => Object.keys(MEDIA_EXT).map((x) => `${ctx.tenant.id}/${id}.${x}`))) };
}

// A phone: a video or an instruction of a card by a signed URL of an hour — the rights of the program's «media_open» (equipment,
// instruments and sets, materials alike: Api._media_owner; phone_lan answers the same on the Wi-Fi).
async function pmedia(ctx: Ctx, f: any) {
  const owner = f.owner === "material" ? "material" : "equipment";
  need(ctx, "equipment", "stock_view", "stock_ops", "stock_edit", "stock_request");
  const d = await one(ctx, owner === "material" ? "material_docs" : "equipment_docs", clean(f.doc, 80));
  if (!d || Number(d.data.deleted || 0) || !["video", "manual"].includes(d.data.kind) || (owner === "equipment" && Number(d.data.archived || 0)))
    throw new E("Видео или инструкция не найдены — обновите данные", 404);
  const card = owner === "material" ? await one(ctx, "materials", String(d.data.material_id ?? ""))
    : await one(ctx, "equipment", String(d.data.equipment_id ?? ""));
  if (!card || (owner === "material" && Number(card.data.active ?? 1) !== 1))
    throw new E(owner === "material" ? "Материал не найден или убран из справочника" : "Карточка не найдена", 404);
  const video = d.data.kind === "video", ext = video ? "mp4" : "pdf", fid = String(d.data.file_id ?? "");
  let info: any = {};
  try { info = JSON.parse(String(d.data.media || "{}")) || {}; } catch { info = {}; }
  const url = FID_RE.test(fid) ? await signedMedia(`${ctx.tenant.id}/${fid}.${ext}`) : null;
  if (!url) throw new E(video ? "Видео ещё не загружено в облако — откройте его в Wi-Fi клиники"
    : "Инструкция ещё не загружена в облако — откройте её в Wi-Fi клиники", 409);
  return { id: d.data.id, url, video, mime: MEDIA_EXT[ext], title: String(d.data.title || ""), dur: Number(info?.dur) || 0,
    pages: Number(info?.pages) || 0 };
}

// 3.34: a lesson's video or PDF outside the clinic — the version every card shows (the published one). The video only of a lesson
// marked «Вне клиники» (the others: title, description and PDF); a draft is never given to a phone.
async function pkbMedia(ctx: Ctx, f: any) {
  if (!KB_ANY.some((x) => ctx.perms.has(x))) throw new E("У вашей должности нет на это права", 403);
  const l = await one(ctx, "kb_lessons", clean(f.lesson, 80));
  if (!l || Number(l.data.deleted || 0) || l.data.status !== "published" || !l.data.pub_version)
    throw new E("Урок не найден — обновите данные", 404);
  const v = await one(ctx, "kb_versions", String(l.data.pub_version));
  if (!v || Number(v.data.deleted || 0)) throw new E("Урок не найден — обновите данные", 404);
  let pdfs: any[] = [];
  try { pdfs = JSON.parse(String(v.data.pdfs || "[]")) || []; } catch { pdfs = []; }
  const fid = clean(f.file, 80) || String(v.data.video_file_id || "");
  const pdf = pdfs.find((p: any) => p && p.file_id === fid);
  const video = !pdf && fid === String(v.data.video_file_id || "");
  if (!FID_RE.test(fid) || (!pdf && !video)) throw new E("Файл урока не найден", 404);
  if (video && !Number(l.data.outside || 0)) throw new E("Видео этого урока смотрят в Wi-Fi клиники", 403);
  const url = await signedMedia(`${ctx.tenant.id}/${fid}.${video ? "mp4" : "pdf"}`);
  if (!url) throw new E(video ? "Видео ещё не загружено в облако — откройте его в Wi-Fi клиники"
    : "PDF ещё не загружен в облако — откройте его в Wi-Fi клиники", 409);
  let info: any = {};
  try { info = JSON.parse(String(v.data.media || "{}")) || {}; } catch { info = {}; }
  return video ? { url, video: true, mime: "video/mp4", title: String(l.data.title || ""), dur: Number(info?.dur) || 0, version: v.data.id }
    : { url, video: false, mime: "application/pdf", title: String(pdf.title || ""), pages: Number(pdf.pages) || 0 };
}

// 3.34 «Где я остановился»: a phone's progress of a lesson (knowledge.progress_save: a later percent never goes back).
async function opKbProgress(ctx: Ctx, f: any) {
  if (!KB_ANY.some((x) => ctx.perms.has(x))) throw new E("У вашей должности нет на это права", 403);
  const v = await one(ctx, "kb_versions", clean(f.version, 80));
  if (!v || Number(v.data.deleted || 0)) throw new E("Версия урока не найдена", 404);
  let info: any = {};
  try { info = JSON.parse(String(v.data.media || "{}")) || {}; } catch { info = {}; }
  const pos = Math.max(0, Number(f.pos) || 0), dur = Math.max(0, Number(f.dur) || Number(info?.dur) || 0), ended = !!f.ended;
  if (!isFinite(pos) || !isFinite(dur)) throw new E("Неверная позиция видео");
  const pct = ended ? 100 : (dur ? Math.min(100, Math.trunc(pos * 100 / dur)) : 0);
  const login = String(ctx.user.login);
  const id = `${login}:${v.data.id}`;
  const old = await one(ctx, KB_P, id);
  const at = localNow(ctx);
  const best = Math.max(pct, Number(old?.data.pct) || 0);
  const fin = String(old?.data.finished_at || "") || (pct >= KB_FINISH ? at : "");
  const row = { id, login, lesson_id: String(v.data.lesson_id || ""), version_id: v.data.id, pos: ended ? 0 : Math.round(pos * 10) / 10,
    dur: Math.round(dur * 10) / 10, pct: best, finished_at: fin, updated_at: at };
  await write(ctx, [{ t: KB_P, k: ks([id]), expect: old ? old.ver : undefined, row }]);
  return { pos: row.pos, pct: best, done: !!fin, finished_at: fin, message: "" };
}

// 3.19: the phones of the clinic for a laptop's own copy — a phone on the clinic's Wi-Fi signs in at the computer by the same
// PIN without the internet (the laptop checks the device's token and the PIN's hash; the rights come from its own staff).
async function phones(ctx: Ctx) {
  const rows = await sql`select id, name, login, pin_hash, token_hash, revoked, bound_at from dd.devices
                         where tenant_id = ${ctx.tenant.id} and kind = 'phone' order by created_at`;
  return { phones: rows.map((r: any) => ({ id: r.id, name: r.name || "", login: r.login || "", pin_hash: r.pin_hash || "",
    token_hash: r.token_hash || "", revoked: !!r.revoked || !r.token_hash, bound_at: r.bound_at || null })) };
}

// ----------------------------------------------------------------------------------------------------- phone routes --
async function hello(req: Request, f: any) {
  const key = "p:" + ip(req);
  const bad = await sql`select n, since from dd.ip_fails where ip = ${key}`;
  if (bad[0] && bad[0].n >= 10 && Date.now() - new Date(bad[0].since).getTime() < LOCK_MIN * 60000)
    throw new E(`Слишком много неверных кодов. Подождите ${LOCK_MIN} минут.`, 429);
  const code = norm(f.code);
  const [t] = code.length === 8 ? await sql`select * from dd.tenants where phone_code = ${code} and status = 'active'` : [];
  if (!t) {
    await sql`insert into dd.ip_fails(ip, n, since) values (${key}, 1, now()) on conflict (ip) do update set
              n = case when dd.ip_fails.since < now() - interval '15 minutes' then 1 else dd.ip_fails.n + 1 end,
              since = case when dd.ip_fails.since < now() - interval '15 minutes' then now() else dd.ip_fails.since end`;
    throw new E("Код клиники не подходит. Он есть в программе: Склад → Телефон.", 403);
  }
  const id = hid(8), tok = token();
  await sql`insert into dd.devices(id, tenant_id, kind, name, token_hash, last_seen)
            values (${id}, ${t.id}, 'phone', ${clean(f.name, 80) || "Телефон"}, ${await sha(tok)}, now())`;
  return { device: id, token: tok, clinic: t.name, staff: await staffList(t.id) };
}

async function staffList(tenant: string) {
  return (await sql`select login, name, role_title from dd.staff where tenant_id = ${tenant} and pin_hash is not null
                    and active order by name`)
    .map((r: any) => ({ login: r.login, name: r.name, role_title: r.role_title }));
}

async function login(req: Request, f: any) {
  const d = await phoneDevice(req);
  const wait = (u: string | null) => u && new Date(u).getTime() > Date.now() ? Math.ceil((new Date(u).getTime() - Date.now()) / 60000) : 0;
  // 3.25: the login and password of the program instead of the PIN
  const byPass = f.password !== undefined && f.password !== null;
  const pass = byPass ? String(f.password).slice(0, PASS_MAX) : "";
  if (byPass && !pass) throw new E("Введите пароль");
  if (byPass && !d.login && !clean(f.login, 60)) throw new E("Введите логин");
  let w = wait(d.locked_until);
  if (w) throw new E(LOCKED(w), 429);
  // 3.18.3: a phone bound to a person signs in only as them, by the PIN they made up on it (3.25: or by their password)
  const own = !!(d.login && d.pin_hash);
  const [u] = await sql`select * from dd.staff where tenant_id = ${d.tenant_id} and login = ${own ? d.login : clean(f.login, 60).toLowerCase()}`;
  if (u && (w = wait(u.locked_until))) throw new E(LOCKED(w), 429);
  if (u && !u.active && !byPass) throw new E("Ваша учётная запись отключена. Обратитесь к директору.", 403);
  const pin = String(f.pin ?? "");
  const ok = byPass ? await checkPin(pass, u && u.active && u.pass_hash ? u.pass_hash : DUMMY_HASH) && !!(u && u.active && u.pass_hash)
    : !!u && /^\d{6}$/.test(pin) && await checkPin(pin, own ? d.pin_hash : u.pin_hash);
  if (!ok) {
    // 5 wrong PINs or passwords — on this phone (whoever was tried) or for this person (on any phone) — and a pause of 15 minutes
    await sql`update dd.devices set fails = case when fails + 1 >= ${PIN_FAILS} then 0 else fails + 1 end,
              locked_until = case when fails + 1 >= ${PIN_FAILS} then now() + interval '15 minutes' else locked_until end
              where id = ${d.id}`;
    if (u) await sql`update dd.staff set fails = case when fails + 1 >= ${PIN_FAILS} then 0 else fails + 1 end,
                     locked_until = case when fails + 1 >= ${PIN_FAILS} then now() + interval '15 minutes' else locked_until end
                     where tenant_id = ${u.tenant_id} and login = ${u.login}`;
    throw new E(byPass ? "Неверный логин или пароль" : "Неверный ПИН-код", 403);
  }
  await sql`update dd.devices set fails = 0, locked_until = null, last_seen = now() where id = ${d.id}`;
  await sql`update dd.staff set fails = 0, locked_until = null where tenant_id = ${u.tenant_id} and login = ${u.login}`;
  const tok = token(), via = byPass ? "password" : own ? "own" : "pin", hours = own ? OWN_DAYS * 24 : SESSION_H;
  await sql`insert into dd.sessions(token_hash, tenant_id, device_id, login, expires_at, last_seen, via)
            values (${await sha(tok)}, ${d.tenant_id}, ${d.id}, ${u.login}, now() + ${hours + " hours"}::interval, now(), ${via})`;
  return { session: tok, hours, user: me({ user: u, perms: new Set(u.perms), tenant: d.tenant } as Ctx) };
}

// 3.18.3: the personal QR. Wrong tokens count against the address, as wrong clinic codes do.
async function pairFail(req: Request) {
  await sql`insert into dd.ip_fails(ip, n, since) values (${"q:" + ip(req)}, 1, now()) on conflict (ip) do update set
            n = case when dd.ip_fails.since < now() - interval '15 minutes' then 1 else dd.ip_fails.n + 1 end,
            since = case when dd.ip_fails.since < now() - interval '15 minutes' then now() else dd.ip_fails.since end`;
}

const AGAIN = "Нажмите на компьютере «Подключить мой телефон» ещё раз.";

async function pairOf(req: Request, f: any) {
  const [b] = await sql`select n, since from dd.ip_fails where ip = ${"q:" + ip(req)}`;
  if (b && b.n >= 10 && Date.now() - new Date(b.since).getTime() < LOCK_MIN * 60000)
    throw new E(`Слишком много попыток. Подождите ${LOCK_MIN} минут.`, 429);
  const raw = norm(f.token);
  const [p] = raw.length === 20 ? await sql`select p.*, row_to_json(t.*) as tenant, row_to_json(st.*) as staff from dd.pairs p
                                            join dd.tenants t on t.id = p.tenant_id
                                            left join dd.staff st on st.tenant_id = p.tenant_id and st.login = p.login
                                            where p.hash = ${await sha("DDP" + raw)}` : [];
  if (!p) { await pairFail(req); throw new E("QR-код не подходит. " + AGAIN, 403); }
  if (p.used_at) throw new E("Этот QR-код уже использован. " + AGAIN, 410);
  if (new Date(p.expires_at).getTime() < Date.now()) throw new E("QR-код устарел. " + AGAIN, 410);
  if (p.tenant.status !== "active") throw new E("Облако склада клиники отключено. Свяжитесь с поддержкой.", 403);
  if (!p.staff || !p.staff.active) throw new E("Ваша учётная запись отключена. Обратитесь к директору.", 403);
  return p;
}

// 3.32.2: this phone (X-DD-Device), when it is bound to the person of the QR already
async function myPhone(req: Request, p: any) {
  const t = req.headers.get("x-dd-device") || "";
  if (!t) return null;
  const [d] = await sql`select * from dd.devices where token_hash = ${await sha(t)} and kind = 'phone' and not revoked
                        and tenant_id = ${p.tenant_id} and login = ${p.login} and pin_hash is not null`;
  return d || null;
}
// the person's PIN: that of their newest phone still connected (a reset, a dismissal or «Отключить» revoke the phones — a PIN
// of a revoked phone is never taken again)
async function personPin(tenant: string, login: string) {
  const [d] = await sql`select id, pin_hash from dd.devices where tenant_id = ${tenant} and kind = 'phone' and login = ${login}
                        and pin_hash is not null and not revoked order by bound_at desc nulls last, created_at desc limit 1`;
  return d || null;
}

async function pairInfo(req: Request, f: any) {
  const p = await pairOf(req, f);
  const mine = await myPhone(req, p);
  return { clinic: p.tenant.name, demo: !!p.tenant.demo, name: p.staff.name, role_title: p.staff.role_title,
    minutes: Math.max(1, Math.ceil((new Date(p.expires_at).getTime() - Date.now()) / 60000)),
    has_pin: !!(mine || await personPin(p.tenant_id, p.login)), mine: !!mine };
}

// The person made up a PIN (or, 3.32.2 `keep`, typed the one they have): the token is spent (one phone per QR), the phone is
// bound to them and signed in. On a phone of theirs already the same device stays (`same`).
async function pairPhone(req: Request, f: any) {
  const p = await pairOf(req, f), st = p.staff;
  let mine: any = null, hash = "";
  if (f.keep) {
    mine = await myPhone(req, p);
    const left = [st.locked_until, mine && mine.locked_until].map((u) => u ? new Date(u).getTime() - Date.now() : 0);
    if (Math.max(...left) > 0) throw new E(LOCKED(Math.ceil(Math.max(...left) / 60000)), 429);
    const cur = mine || await personPin(p.tenant_id, p.login);
    if (!cur) throw new E("У вас ещё нет ПИН-кода — придумайте его", 409);
    const pin = String(f.pin ?? "");
    if (!/^\d{6}$/.test(pin) || !(await checkPin(pin, cur.pin_hash))) {
      // as at sign-in: 5 wrong ones — the pause of the person (and of this phone)
      await sql`update dd.staff set fails = case when fails + 1 >= ${PIN_FAILS} then 0 else fails + 1 end,
                locked_until = case when fails + 1 >= ${PIN_FAILS} then now() + interval '15 minutes' else locked_until end
                where tenant_id = ${p.tenant_id} and login = ${p.login}`;
      if (mine) await sql`update dd.devices set fails = case when fails + 1 >= ${PIN_FAILS} then 0 else fails + 1 end,
                          locked_until = case when fails + 1 >= ${PIN_FAILS} then now() + interval '15 minutes' else locked_until end
                          where id = ${mine.id}`;
      throw new E("Неверный ПИН-код", 403);
    }
    hash = cur.pin_hash;
  } else hash = await makePin(checkNewPin(f.pin));
  const [ok] = await sql`update dd.pairs set used_at = now() where hash = ${p.hash} and used_at is null and expires_at > now()
                         returning hash`;
  if (!ok) throw new E("Этот QR-код уже использован. " + AGAIN, 410);
  if (f.keep) await sql`update dd.staff set fails = 0, locked_until = null where tenant_id = ${p.tenant_id} and login = ${p.login}`;
  let id = "", tok = "";
  if (mine) {
    id = mine.id;
    await sql`update dd.devices set fails = 0, locked_until = null, last_seen = now() where id = ${id}`;
  } else {
    id = hid(8); tok = token();
    await sql`insert into dd.devices(id, tenant_id, kind, name, token_hash, last_seen, login, pin_hash, bound_at)
              values (${id}, ${p.tenant_id}, 'phone', ${clean(f.name, 80) || "Телефон"}, ${await sha(tok)}, now(), ${st.login},
                      ${hash}, now())`;
  }
  // one PIN per person: a new one reaches the other phones of theirs too
  if (!f.keep) await sql`update dd.devices set pin_hash = ${hash} where tenant_id = ${p.tenant_id} and kind = 'phone'
                         and login = ${p.login} and not revoked and pin_hash is not null and id <> ${id}`;
  const ses = token();
  await sql`insert into dd.sessions(token_hash, tenant_id, device_id, login, expires_at, last_seen, via)
            values (${await sha(ses)}, ${p.tenant_id}, ${id}, ${st.login}, now() + ${OWN_DAYS + " days"}::interval, now(), 'own')`;
  return { device: id, token: tok, same: !!mine, clinic: p.tenant.name, demo: !!p.tenant.demo, login: st.login, session: ses,
    hours: OWN_DAYS * 24, user: me({ user: st, perms: new Set(st.perms), tenant: p.tenant } as Ctx) };
}

// A new PIN on a bound phone: the old one first (5 wrong ones lock the phone, as at sign-in).
async function newPin(ctx: Ctx, f: any) {
  const d = ctx.device;
  if (d.login !== ctx.user.login || !d.pin_hash)
    throw new E("Этот телефон не привязан к вам. Подключите его: на компьютере «Подключить мой телефон».", 400);
  const [x] = await sql`select locked_until from dd.devices where id = ${d.id}`;
  if (x.locked_until && new Date(x.locked_until).getTime() > Date.now()) throw new E("Слишком много неудачных попыток. Подождите.", 429);
  if (!/^\d{6}$/.test(String(f.old ?? "")) || !(await checkPin(String(f.old), d.pin_hash))) {
    await sql`update dd.devices set fails = case when fails + 1 >= ${PIN_FAILS} then 0 else fails + 1 end,
              locked_until = case when fails + 1 >= ${PIN_FAILS} then now() + interval '15 minutes' else locked_until end
              where id = ${d.id}`;
    throw new E("Текущий ПИН-код указан неверно", 403);
  }
  const pin = checkNewPin(f.pin), h = await makePin(pin);
  // 3.32.2: one PIN per person — every phone of theirs still connected opens by the new one
  await sql`update dd.devices set pin_hash = ${h} where tenant_id = ${ctx.tenant.id} and kind = 'phone' and login = ${d.login}
            and not revoked and pin_hash is not null`;
  await sql`update dd.devices set pin_hash = ${h}, fails = 0, locked_until = null where id = ${d.id}`;
  return { ok: true, message: "ПИН-код изменён" };
}

// 3.25: `perms` — every right of the position (the phone picks the screens of a role by them); `can` — what the stock lets
// this person see and do, keyed on the rights of the stock as before
function me(ctx: Ctx) {
  const p = ctx.perms;
  return { login: ctx.user.login, name: ctx.user.name, role_title: ctx.user.role_title, perms: [...p], clinic: ctx.tenant.name,
    can: { stock: ["stock_view", "stock_ops", "stock_edit", "stock_approve", "stock_control", "stock_control_all", "stock_request"].some((x) => p.has(x)),
      equipment: p.has("equipment") || p.has("stock_view"), equipment_edit: p.has("equipment"), money: p.has("accounting"),
      receive: p.has("stock_edit") || p.has("stock_ops"), use: p.has("stock_edit") || p.has("stock_ops") || p.has("stock_request"),
      direct: p.has("stock_edit") || p.has("stock_approve"), approve: p.has("stock_approve"),
      request: p.has("stock_edit") || p.has("stock_ops") || p.has("stock_request"),  // 3.31: the doctor's
      handle_requests: p.has("stock_edit") || p.has("stock_approve"),
      transfer: p.has("stock_edit") || p.has("stock_ops"), barcode: p.has("stock_edit"), photo: p.has("equipment"),
      photo_mat: p.has("stock_edit") || p.has("stock_ops"), newmat: p.has("stock_edit"),  // 3.32 «Новый материал по фото»
      sets: p.has("equipment") || p.has("sterilization"),
      kb: KB_ANY.some((x) => p.has(x)),  // 3.34 «Смотреть обучение»  // 3.33: a set «На стерилизацию» / «Не хватает инструмента» (set_mark, set_missing)
      // 3.30: purchases and shortages — the управляющий up to the limit, the director above it
      control: p.has("stock_control") || p.has("stock_control_all"), control_all: p.has("stock_control_all") } };
}

async function ppull(ctx: Ctx, f: any) {
  const m = me(ctx);  // 3.27: everyone pulls — without the rights of the stock only their own marks and tasks
  const lim = 1000;
  const r = await pullRows(ctx.tenant.id, Number(f.since) || 0, lim);
  const all = ["stock_edit", "stock_approve", "stock_control", "stock_control_all"].some((x) => ctx.perms.has(x));  // 3.30: + control
  const rows = [];
  for (const x of r.rows) {
    if (x.t === SHIFT_T || OWN_T.has(x.t)) {  // 3.26: one's own marks only (a deleted row goes to everyone: it carries nobody's data)
      if (!x.row || String(x.row.login || "").toLowerCase() === String(ctx.user.login).toLowerCase()) rows.push({ t: x.t, k: x.k, row: x.row, seq: x.seq });
      continue;
    }
    if (x.t === KB_P) {  // 3.34: one's own progress of the lessons
      if (m.can.kb && (!x.row || String(x.row.login || "").toLowerCase() === String(ctx.user.login).toLowerCase()))
        rows.push({ t: x.t, k: x.k, row: x.row, seq: x.seq });
      continue;
    }
    if (KB_T.has(x.t)) {  // 3.34: the lessons (the phone shows the published ones)
      if (m.can.kb) rows.push({ t: x.t, k: x.k, row: x.row, seq: x.seq });
      continue;
    }
    if (x.t === TASK_T) {  // 3.27: given to them or set by them; every task with the right to set them
      if (!x.row || taskSeen(ctx, x.row)) rows.push({ t: x.t, k: x.k, row: x.row, seq: x.seq });
      continue;
    }
    const ok = (m.can.stock && STOCK_T.has(x.t)) || (m.can.equipment && EQUIP_T.has(x.t));
    if (!ok) continue;
    if (x.t === "stock_settings" && !bossSees(ctx, x.k)) continue;  // 3.30: the figures of the управляющий and the director
    if ((x.t === "stock_requests" || x.t === "stock_approvals") && !all && x.row && x.row.created_by !== ctx.user.login) continue;
    let row = x.row;
    if (x.t === "stock_settings" && row && !m.can.money && settingKey(x.k) === "boss:norms") row = normsNoMoney(row);  // 3.31
    if (x.t === "equipment" && row && !m.can.money) { row = { ...row }; for (const c of EQ_MONEY) delete row[c]; }
    rows.push({ t: x.t, k: x.k, row, seq: x.seq });
  }
  const last = r.rows.length ? r.rows[r.rows.length - 1].seq : Number(f.since) || 0;
  return { rows, next: last, seq: r.seq, more: r.rows.length >= lim, user: m };
}

// 3.30: the settings «boss:*» a computer publishes (stock_cloud._publish_boss): the month's money for the director only, the
// norms for the управляющий too; every other setting of the stock for everyone of the stock (phone_lan.boss_sees is the same)
// 3.31: and the norms for the doctor («stock_request»), whose copy loses the money (normsNoMoney)
function settingKey(k: string) {
  try { return String(JSON.parse(k)[0]); } catch { return String(k); }
}
function bossSees(ctx: Ctx, k: string) {
  const key = settingKey(k);
  if (!key.startsWith("boss:")) return true;
  if (key === "boss:month") return ctx.perms.has("stock_control_all");
  return ["stock_control", "stock_control_all", ...(key === "boss:norms" ? ["stock_request"] : [])].some((x) => ctx.perms.has(x));
}
function normsNoMoney(row: any) {
  try {
    const v = JSON.parse(row.v || "{}");
    for (const s of Array.isArray(v.services) ? v.services : []) if (s && typeof s === "object") delete s.cost;
    return { ...row, v: JSON.stringify(v) };
  } catch {
    return { ...row, v: "{}" };
  }
}

function taskSeen(ctx: Ctx, row: any) {
  const me = String(ctx.user.login).toLowerCase();
  return ctx.perms.has("tasks_assign") || String(row.assignee || "").toLowerCase() === me || String(row.created_by || "").toLowerCase() === me;
}

// --------------------------------------------------------------------------------------------------- stock operations --
type Row = { k: string; ver: string; data: any };

async function rowsOf(ctx: Ctx, t: string, ids: string[]): Promise<Map<string, Row>> {
  const keys = ids.map((i) => ks([i]));
  const out = new Map<string, Row>();
  if (!keys.length) return out;
  for (const r of await sql`select k, ver, data from dd.rows where tenant_id = ${ctx.tenant.id} and tbl = ${t} and k = any(${sql.array(keys)}::text[])`)
    if (r.data) out.set(JSON.parse(r.k)[0], r as Row);
  return out;
}

async function one(ctx: Ctx, t: string, id: string): Promise<Row | null> {
  return (await rowsOf(ctx, t, [id])).get(id) || null;
}

async function count(ctx: Ctx, t: string, where: (d: any) => boolean) {
  const rows = await sql`select data from dd.rows where tenant_id = ${ctx.tenant.id} and tbl = ${t} and data is not null`;
  return rows.filter((r: any) => where(r.data)).length;
}

async function balances(ctx: Ctx, mids: string[]): Promise<Map<string, Map<string, number>>> {
  const out = new Map<string, Map<string, number>>();
  if (!mids.length) return out;
  for (const r of await sql`select data->>'material_id' as m, coalesce(data->>'location_id', '') as loc,
                                   sum((data->>'qty')::numeric) as q from dd.rows
                            where tenant_id = ${ctx.tenant.id} and tbl = 'stock_moves' and data is not null
                              and data->>'material_id' = any(${sql.array(mids)}::text[]) group by 1, 2`) {
    if (!out.has(r.m)) out.set(r.m, new Map());
    out.get(r.m)!.set(r.loc, Number(r.q));
  }
  return out;
}

async function place(ctx: Ctx, lid: unknown): Promise<{ id: string | null; name: string }> {
  const id = clean(lid, 60);
  if (!id) return { id: null, name: MAIN };
  const p = await one(ctx, "stock_locations", id);
  if (!p || !Number(p.data.active ?? 1)) throw new E("Место хранения не найдено");
  return { id, name: p.data.name || MAIN };
}

async function lines(ctx: Ctx, raw: unknown, positive = true) {
  const want = new Map<string, number>();
  const list = Array.isArray(raw) ? raw : [];
  for (const ln of list) {
    const mid = clean(ln?.material_id, 60);
    if (!mid) continue;
    const q = num(ln.qty);
    if (q <= 0 && positive) throw new E("Укажите количество больше нуля");
    if (q > 0) want.set(mid, r3((want.get(mid) || 0) + q));
  }
  if (!want.size) throw new E("Добавьте хотя бы один материал");
  const mats = await rowsOf(ctx, "materials", [...want.keys()]);
  for (const mid of want.keys()) if (!mats.has(mid)) throw new E("В списке есть материал, которого нет в справочнике");
  return { want, mats };
}

type W = { t: string; k: string; row: any; expect?: string | null };

async function write(ctx: Ctx, items: W[]) {
  try {
    const [r] = await sql`select dd.write(${ctx.tenant.id}, ${ctx.node}, ${ctx.device.id}, ${sql.json(items)}::jsonb) as r`;
    return r.r;
  } catch (e) {
    if (String((e as Error).message || "").includes("changed:")) throw new E("Пока вы заполняли, это изменили на другом устройстве. Обновите и повторите.", 409);
    throw e;
  }
}

const who = (ctx: Ctx) => ctx.user.name || ctx.user.login;

function moveRow(o: any) {
  return { material_id: o.material_id, qty: o.qty, price: o.price ?? 0, kind: o.kind, doc_id: o.doc_id ?? null, invoice_id: null,
    reason: o.reason ?? null, user_name: o.user_name, at: o.at, location_id: o.location_id ?? null, uid: o.uid };
}

function docRow(o: any) {
  return { id: o.id, kind: o.kind, number: o.number ?? "", date: o.date, supplier_id: o.supplier_id ?? null, reason: o.reason ?? "",
    comment: o.comment ?? "", total: o.total ?? 0, user_name: o.user_name, created_at: o.created_at, nodoc: o.nodoc ?? 0,
    location_id: o.location_id ?? null, to_location_id: o.to_location_id ?? null };
}

async function nextNumber(ctx: Ctx, kind: string) {
  return String(await count(ctx, "stock_docs", (d) => d.kind === kind && !Number(d.nodoc || 0)) + 1);
}

async function opReceive(ctx: Ctx, f: any) {
  need(ctx, "stock_edit", "stock_ops");
  const { want: _w, mats } = await lines(ctx, f.lines);
  const at = localNow(ctx);
  const d = f.date ? day(f.date) : at.slice(0, 10);
  const loc = await place(ctx, f.location_id);
  const sup = clean(f.supplier_id, 60);
  if (sup && !(await one(ctx, "suppliers", sup))) throw new E("Поставщик не найден");
  const did = "R-" + hid(5);
  const items: W[] = [];
  let total = 0;
  const price = new Map<string, number>();
  for (const ln of f.lines || []) {
    const mid = clean(ln?.material_id, 60);
    if (!mid) continue;
    const q = num(ln.qty), p = Math.max(0, num(ln.price, "Цена"));
    if (q <= 0) throw new E("Количество в приходе должно быть больше нуля");
    const lot = clean(ln.lot, 60), exp = day(ln.expires, "Годен до");
    const uid = hid(12);
    total += q * p;
    items.push({ t: "stock_moves", k: ks([uid]), row: moveRow({ material_id: mid, qty: q, price: p, kind: "receipt", doc_id: did,
      user_name: who(ctx), at: `${d} ${at.slice(11)}`, location_id: loc.id, uid }) });
    if (lot || exp) {
      const lu = hid(12);
      items.push({ t: "stock_lots", k: ks([lu]), row: { material_id: mid, move_id: { $ref: [uid] }, lot, expires: exp, qty: q,
        created_at: at, uid: lu } });
    }
    if (p > 0) price.set(mid, p);
  }
  items.unshift({ t: "stock_docs", k: ks([did]), row: docRow({ id: did, kind: "receipt", number: clean(f.number, 50), date: d,
    supplier_id: sup || null, comment: clean(f.comment, 500), total: r2(total), user_name: who(ctx), created_at: at,
    nodoc: f.nodoc ? 1 : 0, location_id: loc.id }) });
  for (const [mid, p] of price) {
    const m = mats.get(mid)!;
    if (Number(m.data.price || 0) !== p) items.push({ t: "materials", k: m.k, row: { ...m.data, price: p }, expect: m.ver });
  }
  await write(ctx, items);
  return { doc_id: did, message: "Поставка принята" };
}

// A write-off now: the document A-<id> (or W-…) with moves of fixed ids, as the laptops make it (stock.write_off).
async function writeOffItems(ctx: Ctx, form: any, user: string, did: string, uid: string, mats: Map<string, Row>) {
  const at = localNow(ctx);
  const tm = /^\d{2}:\d{2}$/.test(form.time || "") ? form.time + ":00" : at.slice(11);
  let total = 0;
  const items: W[] = [];
  form.lines.forEach((ln: any, i: number) => {
    const p = Number(mats.get(ln.material_id)?.data.price || 0);
    total += ln.qty * p;
    const u = `${uid}-${i}`.slice(0, 120);
    items.push({ t: "stock_moves", k: ks([u]), row: moveRow({ material_id: ln.material_id, qty: -ln.qty, price: p, kind: "writeoff",
      doc_id: did, reason: form.reason.slice(0, 300), user_name: user, at: `${form.date} ${tm}`, location_id: form.location_id || null, uid: u }) });
  });
  items.unshift({ t: "stock_docs", k: ks([did]), row: docRow({ id: did, kind: "writeoff", number: await nextNumber(ctx, "writeoff"),
    date: form.date, reason: form.reason, comment: form.comment || "", total: r2(total), user_name: user, created_at: at,
    location_id: form.location_id || null }) });
  return items;
}

async function checkBalances(ctx: Ctx, form: any, mats: Map<string, Row>, placeName: string) {
  const bal = await balances(ctx, form.lines.map((l: any) => l.material_id));
  for (const ln of form.lines) {
    const have = r3(bal.get(ln.material_id)?.get(form.location_id || "") || 0);
    if (ln.qty > have + 1e-9) throw new E(`«${mats.get(ln.material_id)?.data.name}»: в месте «${placeName}» ${have}, списать ${ln.qty} нельзя`);
  }
}

async function opUse(ctx: Ctx, f: any) {
  need(ctx, "stock_edit", "stock_ops", "stock_request");
  const kind = f.what === "writeoff" ? "writeoff" : "consume";  // `kind` of the request is the operation («use»)
  const { want, mats } = await lines(ctx, f.lines);
  const loc = await place(ctx, f.location_id);
  const at = localNow(ctx);
  const reason = kind === "consume" ? "Расход в лечении" : clean(f.reason, 300);
  if (!reason) throw new E("Укажите причину списания");
  const form = { kind, date: f.date ? day(f.date) : at.slice(0, 10), time: clean(f.time, 5), location_id: loc.id || "",
    patient_id: "", patient_name: "", service_id: "", service_title: "", reason, comment: clean(f.comment, 500),
    lines: [...want].map(([material_id, qty]) => ({ material_id, qty })) };
  await checkBalances(ctx, form, mats, loc.name);
  const direct = ctx.perms.has("stock_edit") || ctx.perms.has("stock_approve");
  const aid = "AP-" + hid(5);
  const parts = form.lines.slice(0, 6).map((l) => `${mats.get(l.material_id)?.data.name || "?"} — ${l.qty}`);
  const summary = (parts.join("; ") + (form.lines.length > 6 ? ` и ещё ${form.lines.length - 6}` : "")).slice(0, 500);
  const total = r2(form.lines.reduce((s, l) => s + l.qty * Number(mats.get(l.material_id)?.data.price || 0), 0));
  const items: W[] = direct ? await writeOffItems(ctx, form, who(ctx), `A-${aid}`, `a-${aid}`, mats) : [];
  items.push({ t: "stock_approvals", k: ks([aid]), row: { id: aid, kind, status: direct ? "done" : "pending",
    payload: JSON.stringify(form), total, location_id: form.location_id, summary, created_by: ctx.user.login, created_name: who(ctx),
    created_at: at, sent_at: at, updated_at: at, decided_by: direct ? ctx.user.login : null, decided_name: direct ? who(ctx) : null,
    decided_at: direct ? at : null, answer: null, doc_id: direct ? `A-${aid}` : "" } });
  await write(ctx, items);
  return { id: aid, status: direct ? "done" : "pending",
    message: direct ? "Списано" : "Отправлено на согласование — со склада спишется после проверки менеджера" };
}

async function opDecide(ctx: Ctx, f: any) {
  need(ctx, "stock_approve", "stock_control", "stock_control_all");
  const a = await one(ctx, "stock_approvals", clean(f.id, 60));
  if (!a) throw new E("Запись не найдена", 404);
  if (CONTROL.has(a.data.kind)) return decideControl(ctx, a, f);  // 3.30: a purchase or a shortage
  need(ctx, "stock_approve");
  if (a.data.status !== "pending") throw new E("Уже решено на другом устройстве");
  const at = localNow(ctx);
  const items: W[] = [];
  let answer = clean(f.answer, 300);
  if (f.action === "reject") {
    if (!answer) throw new E("Напишите причину отказа — сотрудник увидит её");
    items.push({ t: "stock_approvals", k: a.k, expect: a.ver, row: { ...a.data, status: "rejected", decided_by: ctx.user.login,
      decided_name: who(ctx), decided_at: at, answer, updated_at: at } });
  } else if (f.action === "approve") {
    let form: any = {};
    try { form = JSON.parse(a.data.payload || "{}"); } catch { /* empty */ }
    form.lines = (form.lines || []).map((l: any) => ({ material_id: l.material_id, qty: Number(l.qty) }));
    const did = `A-${a.data.id}`;
    if (!(await one(ctx, "stock_docs", did))) {
      const mats = await rowsOf(ctx, "materials", form.lines.map((l: any) => l.material_id));
      const loc = await place(ctx, form.location_id).catch(() => ({ id: form.location_id || null, name: MAIN }));
      await checkBalances(ctx, form, mats, loc.name);
      const user = `${a.data.created_name || a.data.created_by} (согласовал(а) ${who(ctx)})`.slice(0, 100);
      items.push(...await writeOffItems(ctx, form, user, did, `a-${a.data.id}`, mats));
    }
    items.push({ t: "stock_approvals", k: a.k, expect: a.ver, row: { ...a.data, status: "approved", decided_by: ctx.user.login,
      decided_name: who(ctx), decided_at: at, answer, doc_id: did, updated_at: at } });
  } else throw new E("Неизвестное действие");
  await write(ctx, items);
  return { id: a.data.id, message: f.action === "reject" ? "Отклонено" : "Согласовано и списано" };
}

// 3.30: what the управляющий (up to the limit) and the director (above it) decide — app/stock_flow.py has the same rules
const CONTROL = new Set(["purchase", "shortage"]);
const LIMIT_DEFAULT = 30000;
async function limitOf(ctx: Ctx): Promise<number> {
  const s = await one(ctx, "stock_settings", "purchase_limit");
  const v = Number(String(s?.data?.v ?? "").replace(",", ".").replace(/\s/g, ""));
  return s && String(s.data.v ?? "").trim() !== "" && Number.isFinite(v) && v >= 0 ? v : LIMIT_DEFAULT;
}
const rub = (x: number) => `${Math.round(x).toLocaleString("ru-RU").replace(/\s/g, " ")} ₽`;
const payloadOf = (a: Row) => { try { return JSON.parse(a.data.payload || "{}") || {}; } catch { return {}; } };

async function decideControl(ctx: Ctx, a: Row, f: any) {
  need(ctx, "stock_control", "stock_control_all");
  if (a.data.status !== "pending") throw new E("Уже решено на другом устройстве");
  const lim = await limitOf(ctx);
  if (!ctx.perms.has("stock_control_all") && Number(a.data.total || 0) > lim + 1e-9)
    throw new E(`${a.data.kind === "purchase" ? "Закупку" : "Недостачу"} дороже ${rub(lim)} решает директор`, 403);
  const at = localNow(ctx), answer = clean(f.answer, 300), form = payloadOf(a), items: W[] = [];
  const decided = { decided_by: ctx.user.login, decided_name: who(ctx), decided_at: at, answer, updated_at: at };
  if (f.action === "reject" || (f.action === "recount" && a.data.kind === "shortage")) {
    if (f.action === "reject" && !answer) throw new E("Напишите причину отказа — сотрудник увидит её");
    items.push({ t: "stock_approvals", k: a.k, expect: a.ver, row: { ...a.data, status: f.action === "reject" ? "rejected" : "recount", ...decided } });
    if (f.action === "recount") { const t = await recountTask(ctx, a, answer, at); if (t) items.push(t); }
    await write(ctx, items);
    return { id: a.data.id, message: f.action === "reject" ? "Отклонено" : "Отправлено на пересчёт" };
  }
  if (f.action !== "approve") throw new E("Неизвестное действие");
  let doc = "";
  if (a.data.kind === "purchase") {
    doc = clean(form.order_id, 60) || "PO-" + String(a.data.id).slice(3);
    if (!(await one(ctx, "stock_orders", doc))) {
      const d = at.slice(0, 10);
      let expected = clean(form.expected, 10);
      if (expected && form.date) {  // ordered today, not on the day it was asked: the delivery moves too
        const shift = Date.parse(d) - Date.parse(String(form.date).slice(0, 10)), e = Date.parse(expected) + shift;
        if (Number.isFinite(e)) expected = new Date(e).toISOString().slice(0, 10);
      }
      items.push({ t: "stock_orders", k: ks([doc]), row: { id: doc, number: clean(form.number, 30), supplier_id: clean(form.supplier_id, 60) || null,
        date: d, expected, lines: JSON.stringify(Array.isArray(form.lines) ? form.lines : []), received: "{}", status: "ordered",
        total: r2(Number(a.data.total || 0)), comment: clean(form.comment, 500), doc_ids: "[]",
        user_name: `${a.data.created_name || a.data.created_by} (согласовал(а) ${who(ctx)})`.slice(0, 100), created_at: at, updated_at: at } });
    }
  } else {
    doc = clean(form.doc_id, 60);
    const user = `${a.data.created_name || a.data.created_by} (утвердил(а) ${who(ctx)})`.slice(0, 100);
    const ls = Array.isArray(form.lines) ? form.lines : [];
    const have = await rowsOf(ctx, "stock_moves", ls.map((_: any, i: number) => `n-${a.data.id}-${i}`.slice(0, 120)));
    ls.forEach((ln: any, i: number) => {
      const u = `n-${a.data.id}-${i}`.slice(0, 120);
      if (have.has(u)) return;  // approved at a computer a moment ago: the same moves
      items.push({ t: "stock_moves", k: ks([u]), row: moveRow({ material_id: clean(ln.material_id, 60), qty: -r3(Number(ln.qty) || 0),
        price: Number(ln.price || 0), kind: "inventory", doc_id: doc || null, reason: "Недостача по инвентаризации", user_name: user, at,
        location_id: clean(form.location_id, 60) || null, uid: u }) });
    });
  }
  items.push({ t: "stock_approvals", k: a.k, expect: a.ver, row: { ...a.data, status: "approved", ...decided, doc_id: doc } });
  await write(ctx, items);
  return { id: a.data.id, message: a.data.kind === "purchase" ? "Закупка согласована — заказ записан" : "Недостача утверждена и списана" };
}

// «Пересчитать»: a task to the one who counted (if they still sign in), due today — the same as the program's (main.py _recount_task)
async function recountTask(ctx: Ctx, a: Row, answer: string, at: string): Promise<W | null> {
  const login = String(a.data.created_by || "").toLowerCase();
  const [to] = login ? await sql`select login, name from dd.staff where tenant_id = ${ctx.tenant.id} and login = ${login} and active` : [];
  const id = "ST-rc-" + a.data.id;
  if (!to || await one(ctx, TASK_T, id)) return null;
  const loc = a.data.location_id ? await one(ctx, "stock_locations", String(a.data.location_id)) : null;
  return { t: TASK_T, k: ks([id]), row: { id, created_by: String(ctx.user.login).toLowerCase(), created_name: who(ctx),
    created_pos: ctx.user.role_title || "", assignee: to.login, assignee_name: to.name || to.login,
    title: `Пересчитать: ${a.data.summary || ""}`.slice(0, 190) + ` — ${loc?.data?.name || MAIN}`,
    details: `Недостача по инвентаризации не утверждена${answer ? ": " + answer : ""}. Пересчитайте и проведите инвентаризацию заново.`,
    due: at.slice(0, 10), status: "open", done_at: null, done_by: null, created_at: at, updated_at: at } };
}

// «Передать директору»: a purchase or a shortage above the limit — the director's card says who passed it and when
async function opPass(ctx: Ctx, f: any) {
  need(ctx, "stock_control", "stock_control_all");
  const a = await one(ctx, "stock_approvals", clean(f.id, 60));
  if (!a || !CONTROL.has(a.data.kind)) throw new E("Запись не найдена", 404);
  if (a.data.status !== "pending") throw new E("Уже решено на другом устройстве");
  const form = payloadOf(a);
  if (!form.passed) {
    const at = localNow(ctx);
    form.passed = { by: ctx.user.login, name: who(ctx), at };
    await write(ctx, [{ t: "stock_approvals", k: a.k, expect: a.ver, row: { ...a.data, payload: JSON.stringify(form), updated_at: at } }]);
  }
  return { id: a.data.id, message: "Передано директору" };
}

async function opApprovalCancel(ctx: Ctx, f: any) {
  need(ctx, "stock_edit", "stock_ops", "stock_approve", "stock_request");
  const a = await one(ctx, "stock_approvals", clean(f.id, 60));
  if (!a) throw new E("Запись не найдена", 404);
  if (a.data.created_by !== ctx.user.login && !(ctx.perms.has("stock_edit") || ctx.perms.has("stock_approve")))
    throw new E("Отменить можно только своё");
  if (!["draft", "pending"].includes(a.data.status)) throw new E("Уже решено — отменить нельзя");
  await write(ctx, [{ t: "stock_approvals", k: a.k, expect: a.ver, row: { ...a.data, status: "cancelled", updated_at: localNow(ctx) } }]);
  return { id: a.data.id, message: "Отменено" };
}

async function opRequest(ctx: Ctx, f: any) {
  need(ctx, "stock_edit", "stock_ops", "stock_request");
  const { want } = await lines(ctx, f.lines);
  const loc = await place(ctx, f.location_id);
  const at = localNow(ctx);
  const pr = ["normal", "urgent", "critical"].includes(f.priority) ? f.priority : "normal";
  const number = String(await count(ctx, "stock_requests", (d) => !!d.number) + 1);
  const id = "RQ-" + hid(5);
  await write(ctx, [{ t: "stock_requests", k: ks([id]), row: { id, number, location_id: loc.id || "",
    need_date: f.need_date ? day(f.need_date, "Дата потребности") : "", priority: pr, comment: clean(f.comment, 500),
    lines: JSON.stringify([...want].map(([material_id, qty]) => ({ material_id, qty }))), issued: "{}", status: "new",
    created_by: ctx.user.login, created_name: who(ctx), created_at: at, sent_at: at, updated_at: at, decided_by: null,
    decided_name: null, decided_at: null, answer: null, doc_ids: null, accepted_by: null, accepted_name: null, accepted_at: null } }]);
  return { id, number, message: `Заявка № ${number} отправлена` };
}

async function opRequestStatus(ctx: Ctx, f: any) {
  const r = await one(ctx, "stock_requests", clean(f.id, 60));
  if (!r) throw new E("Заявка не найдена", 404);
  const at = localNow(ctx);
  const s = r.data.status;
  const manager = ctx.perms.has("stock_edit") || ctx.perms.has("stock_approve");
  let row: any;
  if (f.kind === "request_accept") {
    need(ctx, "stock_edit", "stock_approve");
    if (s === "accepted") return { id: r.data.id, message: "Заявка уже принята" };
    if (s !== "new") throw new E("Заявку уже нельзя принять");
    row = { ...r.data, status: "accepted", accepted_by: ctx.user.login, accepted_name: who(ctx), accepted_at: at, updated_at: at };
  } else if (f.kind === "request_reject") {
    need(ctx, "stock_edit", "stock_approve");
    if (!["new", "accepted", "partial"].includes(s)) throw new E("Отклонить можно только заявку, которая ещё не выдана");
    const answer = clean(f.answer, 300);
    if (!answer) throw new E("Напишите причину — медсестра увидит её в своих заявках");
    row = { ...r.data, status: "rejected", decided_by: ctx.user.login, decided_name: who(ctx), decided_at: at, answer, updated_at: at };
  } else {
    need(ctx, "stock_edit", "stock_ops", "stock_approve", "stock_request");
    if (r.data.created_by !== ctx.user.login && !manager) throw new E("Отменить можно только свою заявку");
    if (!(manager ? ["draft", "new", "accepted"] : ["draft", "new"]).includes(s))
      throw new E(s === "accepted" ? "Заявка уже принята — попросите менеджера склада" : "Эту заявку уже нельзя отменить");
    row = { ...r.data, status: "cancelled", updated_at: at };
  }
  await write(ctx, [{ t: "stock_requests", k: r.k, expect: r.ver, row }]);
  return { id: r.data.id, message: { request_accept: "Заявка принята", request_reject: "Заявка отклонена" }[f.kind as string] || "Заявка отменена" };
}

async function opTransfer(ctx: Ctx, f: any) {
  need(ctx, "stock_edit", "stock_ops");
  const src = await place(ctx, f.from_id), dst = await place(ctx, f.to_id);
  if ((src.id || "") === (dst.id || "")) throw new E("Выберите разные места: откуда и куда");
  const { want, mats } = await lines(ctx, f.lines);
  const bal = await balances(ctx, [...want.keys()]);
  for (const [mid, q] of want) {
    const have = r3(bal.get(mid)?.get(src.id || "") || 0);
    if (q > have + 1e-9) throw new E(`«${mats.get(mid)?.data.name}»: в месте «${src.name}» ${have}, переместить ${q} нельзя`);
  }
  const at = localNow(ctx);
  const d = f.date ? day(f.date) : at.slice(0, 10);
  const did = "T-" + hid(5);
  const why = `${src.name} → ${dst.name}`;
  let total = 0;
  const items: W[] = [];
  for (const [mid, q] of want) {
    const p = Number(mats.get(mid)!.data.price || 0);
    total += q * p;
    for (const [qty, loc] of [[-q, src.id], [q, dst.id]] as [number, string | null][]) {
      const uid = hid(12);
      items.push({ t: "stock_moves", k: ks([uid]), row: moveRow({ material_id: mid, qty, price: p, kind: "transfer", doc_id: did,
        reason: why, user_name: who(ctx), at: `${d} ${at.slice(11)}`, location_id: loc, uid }) });
    }
  }
  items.unshift({ t: "stock_docs", k: ks([did]), row: docRow({ id: did, kind: "transfer", number: await nextNumber(ctx, "transfer"),
    date: d, reason: why, comment: clean(f.comment, 500), total: r2(total), user_name: who(ctx), created_at: at,
    location_id: src.id, to_location_id: dst.id }) });
  // what was issued counts against the requests (in their order) — «выдана» when all is
  const left = new Map(want);
  const reqs = await rowsOf(ctx, "stock_requests", (Array.isArray(f.request_ids) ? f.request_ids : []).map((x: unknown) => clean(x, 60)).filter(Boolean));
  for (const r of reqs.values()) {
    if (!["new", "accepted", "partial"].includes(r.data.status)) continue;
    let issued: any = {}, docs: any[] = [], rl: any[] = [];
    try { issued = JSON.parse(r.data.issued || "{}") || {}; } catch { /* empty */ }
    try { docs = JSON.parse(r.data.doc_ids || "[]") || []; } catch { /* empty */ }
    try { rl = JSON.parse(r.data.lines || "[]") || []; } catch { /* empty */ }
    for (const ln of rl) {
      const give = Math.min(Math.max(0, Number(ln.qty) - Number(issued[ln.material_id] || 0)), left.get(ln.material_id) || 0);
      if (give > 0) { issued[ln.material_id] = r3(Number(issued[ln.material_id] || 0) + give); left.set(ln.material_id, r3(left.get(ln.material_id)! - give)); }
    }
    const full = rl.every((ln) => Number(issued[ln.material_id] || 0) + 1e-9 >= Number(ln.qty));
    const some = Object.values(issued).some((v) => Number(v) > 0);
    items.push({ t: "stock_requests", k: r.k, expect: r.ver, row: { ...r.data, issued: JSON.stringify(issued),
      doc_ids: JSON.stringify([...docs, did]), status: full ? "done" : some ? "partial" : r.data.status, updated_at: at } });
  }
  await write(ctx, items);
  return { doc_id: did, message: "Перемещено" };
}

const EQ_STATUS: Record<string, string> = { in_use: "В работе", repair: "В ремонте", storage: "На складе", written_off: "Списано" };
const EQ_CONDITION: Record<string, string> = { ok: "Исправно", service: "Требует обслуживания", faulty: "Неисправно" };

async function liveEq(ctx: Ctx, id: unknown) {
  const e = await one(ctx, "equipment", clean(id, 60));
  if (!e) throw new E("Оборудование не найдено", 404);
  if (e.data.status === "written_off") throw new E("Оборудование выбыло — изменить его нельзя");
  return e;
}

function evRow(ctx: Ctx, eid: string, kind: string, text: string, d?: string, cost = 0, data: any = null) {
  const uid = hid(12);
  return { t: "equipment_events", k: ks([uid]), row: { equipment_id: eid, kind, date: d || localNow(ctx).slice(0, 10), text, cost,
    user_name: who(ctx), created_at: localNow(ctx), data: data === null ? null : JSON.stringify(data), uid } };
}

async function eqPlace(ctx: Ctx, f: any, e: any): Promise<[string, string]> {
  if (clean(f.location_id, 60)) {
    const p = await one(ctx, "stock_locations", clean(f.location_id, 60));
    if (!p) throw new E("Такого места нет в «Местах хранения»");
    return [p.data.id, p.data.name || ""];
  }
  if ("location" in f) return ["", clean(f.location, 100)];
  return [e.location_id || "", e.location || ""];
}

async function opEquipmentSet(ctx: Ctx, f: any) {
  need(ctx, "equipment");
  const e = await liveEq(ctx, f.id);
  const d = e.data, sets: any = {}, evs: [string, string][] = [];
  if ("location_id" in f || "location" in f) {
    const [lid, loc] = await eqPlace(ctx, f, d);
    if (loc !== (d.location || "") || lid !== (d.location_id || "")) {
      Object.assign(sets, { location_id: lid, location: loc });
      evs.push(["move", `${d.location || "—"} → ${loc || "—"}`]);
    }
  }
  if ("condition" in f) {
    if (!EQ_CONDITION[f.condition]) throw new E("Выберите техническое состояние");
    if (f.condition !== (d.condition || "ok")) {
      sets.condition = f.condition;
      evs.push(["condition", `${EQ_CONDITION[d.condition || "ok"]} → ${EQ_CONDITION[f.condition]}`]);
    }
  }
  if ("status" in f) {
    if (!EQ_STATUS[f.status] || f.status === "written_off") throw new E("Выбытие оформляется в программе на компьютере");
    if (f.status !== d.status) {
      sets.status = f.status;
      if (f.status === "repair") {
        if (!("condition" in sets) && (d.condition || "ok") === "ok") sets.condition = "faulty";
        evs.push(["repair", "Отправлено на ремонт"]);
      } else evs.push(["status", `${EQ_STATUS[d.status] || d.status} → ${EQ_STATUS[f.status]}`]);
    }
  }
  const note = clean(f.text, 500);
  if (note && evs.length) evs[evs.length - 1][1] += `. ${note}`;
  if (!Object.keys(sets).length) return { id: d.id, message: "Без изменений" };
  await write(ctx, [{ t: "equipment", k: e.k, expect: e.ver, row: { ...d, ...sets } }, ...evs.map(([k, t]) => evRow(ctx, d.id, k, t))]);
  return { id: d.id, message: "Сохранено" };
}

async function opEquipmentInventory(ctx: Ctx, f: any) {
  need(ctx, "equipment");
  const e = await liveEq(ctx, f.id);
  const d = e.data;
  const found = ![false, 0, "0", "false", "no"].includes(f.found);
  const comment = clean(f.comment, 500);
  const data: any = { found }, diffs: string[] = [], sets: any = {};
  if (found) {
    const [lid, loc] = ("location_id" in f || "location" in f) ? await eqPlace(ctx, f, d) : [d.location_id || "", d.location || ""];
    if (loc !== (d.location || "")) { diffs.push(`место: ${d.location || "—"} → ${loc || "—"}`); Object.assign(sets, { location_id: lid, location: loc }); }
    const cond = f.condition || d.condition || "ok";
    if (!EQ_CONDITION[cond]) throw new E("Выберите техническое состояние");
    if (cond !== (d.condition || "ok")) { diffs.push(`состояние: ${EQ_CONDITION[d.condition || "ok"]} → ${EQ_CONDITION[cond]}`); sets.condition = cond; }
    Object.assign(data, { location: loc, condition: cond });
  } else diffs.push("не найдено на месте");
  data.diffs = diffs;
  const text = (found ? "Найдено" : "Не найдено") + (found && diffs.length ? "; расхождения: " + diffs.join("; ") : found ? "; расхождений нет" : "") +
    (comment ? `. ${comment}` : "");
  const items: W[] = [];
  if (Object.keys(sets).length) items.push({ t: "equipment", k: e.k, expect: e.ver, row: { ...d, ...sets } });
  items.push(evRow(ctx, d.id, "inventory", text, f.date ? day(f.date) : undefined, 0, data));
  await write(ctx, items);
  return { id: d.id, message: diffs.length ? "Инвентаризация: есть расхождения" : "Инвентаризация: всё на месте" };
}

async function opEquipmentEvent(ctx: Ctx, f: any) {
  need(ctx, "equipment");
  const e = await one(ctx, "equipment", clean(f.id, 60));
  if (!e) throw new E("Оборудование не найдено", 404);
  const kind = ["service", "repair", "note"].includes(f.event) ? f.event : "note";  // `kind` is the operation
  const text = clean(f.text, 1000);
  if (!text) throw new E("Опишите, что сделано");
  const d = f.date ? day(f.date) : localNow(ctx).slice(0, 10);
  const items: W[] = [evRow(ctx, e.data.id, kind, text, d, Math.max(0, num(f.cost, "Стоимость")))];
  const sets: any = {};
  if (f.next_service !== undefined && f.next_service !== null) sets.next_service = f.next_service ? day(f.next_service, "Следующее ТО") : "";
  if (f.back_in_use && e.data.status === "repair") {
    Object.assign(sets, { status: "in_use", condition: "ok" });
    items.push(evRow(ctx, e.data.id, "status", `${EQ_STATUS.repair} → ${EQ_STATUS.in_use}`, d));
  }
  if (Object.keys(sets).length) items.unshift({ t: "equipment", k: e.k, expect: e.ver, row: { ...e.data, ...sets } });
  await write(ctx, items);
  return { id: e.data.id, message: "Записано" };
}

// ------------------------------------------------------------------------------------------------ 3.33 «Инструменты» --
// An instrument or a set is a row of equipment (section «instrument» / «set»); these write the rows app/instruments.py writes.
const SET_STATES: Record<string, string> = { sterile: "Стерилен", in_use: "В работе", processing: "На обработке", defect: "Брак — повторно" };
// (phone_lan.SET_MSG says the same on the clinic's Wi-Fi)
const SET_MARK_MSG: Record<string, string> = { processing: "Набор отправлен на стерилизацию", in_use: "Набор в работе",
  defect: "Набор отмечен: брак" };
const oneLine = (v: unknown, n: number) => String(v ?? "").replace(/\s+/g, " ").trim().slice(0, n);

async function liveIns(ctx: Ctx, id: unknown, section: "instrument" | "set") {
  const e = await one(ctx, "equipment", clean(id, 60));
  const set = section === "set";
  if (!e || e.data.section !== section) throw new E(set ? "Набор не найден" : "Инструмент не найден", 404);
  if (e.data.status === "written_off") throw new E(set ? "Набор разобран" : "Инструмент списан — изменить его нельзя");
  return e;
}

// What each place has of an instrument: what came in minus what went out ('' — the main stock), as Instruments.balances
async function insBalance(ctx: Ctx, eid: string): Promise<Map<string, number>> {
  const out = new Map<string, number>();
  const add = (k: unknown, q: number) => { const p = String(k ?? ""); out.set(p, (out.get(p) || 0) + q); };
  for (const r of await sql`select data from dd.rows where tenant_id = ${ctx.tenant.id} and tbl = 'instrument_moves'
                            and data is not null and data->>'equipment_id' = ${eid}`) {
    const m = r.data;
    if (!m || Number(m.deleted || 0)) continue;
    const q = Math.trunc(Number(m.qty) || 0);
    if (["init", "receipt", "move"].includes(m.kind)) add(m.to_loc, q);
    if (["move", "writeoff"].includes(m.kind)) add(m.from_loc, -q);
  }
  return out;
}

function wholeQty(v: unknown): number {  // Instruments._int: a whole number, 1…100000
  const x = Math.trunc(Number(String(v ?? "").replace(",", ".").replace(/\s/g, "")));
  if (!Number.isFinite(x)) throw new E("Количество: укажите целое число");
  if (x < 1 || x > 100000) throw new E("Количество: от 1 до 100000");
  return x;
}

// «Сломан или затупился»: `qty` (1) written off from a place — without `from`, the place that has most (Instruments.writeoff)
async function opInstrumentWriteoff(ctx: Ctx, f: any) {
  need(ctx, "equipment");
  const e = await liveIns(ctx, f.id, "instrument");
  const d = e.data, qty = wholeQty(f.qty || 1), unit = d.unit || "шт";
  const bal = await insBalance(ctx, d.id);
  let from = clean(f.from, 60);
  if (from) {
    if (!(await one(ctx, "stock_locations", from))) throw new E("Такого места нет в «Местах хранения»");
  } else {
    let most = -Infinity;
    for (const [k, v] of bal) if (v > most) { most = v; from = k; }
  }
  const have = bal.get(from) || 0;
  if (qty > have) throw new E(`Там только ${have} ${unit}`);
  const reason = oneLine(f.reason, 300) || "Сломан или затупился";
  const at = localNow(ctx), mid = "IM-" + hid(6);
  const total = Math.max([...bal.values()].reduce((s, x) => s + x, 0) - qty, 0);
  const items: W[] = [
    { t: "instrument_moves", k: ks([mid]), row: { id: mid, equipment_id: d.id, kind: "writeoff", from_loc: from, to_loc: "", qty,
      reason, at: f.date ? day(f.date) : at.slice(0, 10), user_name: who(ctx), created_at: at, deleted: 0 } },
    evRow(ctx, d.id, "writeoff", `Списано ${qty} ${unit}: ${reason}`),
  ];
  if (Number(d.qty || 0) !== total) items.unshift({ t: "equipment", k: e.k, expect: e.ver, row: { ...d, qty: total } });
  await write(ctx, items);
  return { id: d.id, total, message: `Списано ${qty} ${unit}` };
}

// «Отправить на стерилизацию» (processing), «В работе», «Брак»: the state of a set by hand (Instruments.set_mark)
async function opSetMark(ctx: Ctx, f: any) {
  need(ctx, "equipment", "sterilization");
  const s = await liveIns(ctx, f.id, "set");
  const state = String(f.state ?? "");
  if (!["in_use", "processing", "defect"].includes(state)) throw new E("Неизвестное состояние набора");
  const note = oneLine(f.note, 200);
  await write(ctx, [{ t: "equipment", k: s.k, expect: s.ver, row: { ...s.data, set_state: state,
    sterile_until: state === "in_use" ? (s.data.sterile_until ?? null) : null } },
    evRow(ctx, s.data.id, "status", SET_STATES[state] + (note ? `: ${note}` : ""))]);
  return { id: s.data.id, state, message: SET_MARK_MSG[state] };
}

// «Не хватает инструмента»: a line of the set's history the stock manager sees (Instruments.set_note_missing)
async function opSetMissing(ctx: Ctx, f: any) {
  need(ctx, "equipment", "sterilization");
  const s = await liveIns(ctx, f.id, "set");
  const text = oneLine(f.note, 300);
  if (!text) throw new E("Напишите, какого инструмента не хватает");
  await write(ctx, [evRow(ctx, s.data.id, "note", `Не хватает инструмента: ${text}`)]);
  return { id: s.data.id, message: "Записано в историю набора — менеджер склада увидит" };
}

function photoBytes(f: any): Uint8Array {
  const raw = String(f.data ?? "").replace(/^data:image\/[a-z]+;base64,/, "").replace(/\s+/g, "");
  if (!raw) throw new E("Нет снимка — сфотографируйте ещё раз");
  if (raw.length > Math.ceil(PHOTO_MAX / 3) * 4 + 4) throw new E("Снимок больше 3 МБ — сфотографируйте ещё раз", 413);
  let bytes: Uint8Array;
  try { bytes = unb64(raw); } catch { throw new E("Снимок повреждён — сфотографируйте ещё раз"); }
  if (bytes.length > PHOTO_MAX) throw new E("Снимок больше 3 МБ — сфотографируйте ещё раз", 413);
  return bytes;
}

async function roomForPhoto(ctx: Ctx, size: number) {
  const [w] = await sql`select count(*)::int as n, coalesce(sum(size), 0)::bigint as b from dd.photos where tenant_id = ${ctx.tenant.id}`;
  if (w.n >= PHOTO_WAITING || Number(w.b) + size > PHOTO_BYTES)
    throw new E("В облаке много снимков, которые компьютер клиники ещё не забрал. Снимок подождёт в очереди телефона.", 507);
}

// the phone's own time of the picture (it may have waited in the queue without the network), never ahead of the clinic's
function takenAt(ctx: Ctx, f: any): string {
  const now = localNow(ctx), t = String(f.taken_at ?? "").replace("T", " ").slice(0, 19);
  return /^\d{4}-\d\d-\d\d \d\d:\d\d(:\d\d)?$/.test(t) && t <= now ? t : now;
}

// A photo of equipment from the camera of a phone (made smaller there, ~1200 px JPEG): into the private bucket, with who took it
// and when; a laptop takes it into the gallery of the card. The id of the operation is the photo's id, so a repeat is one photo.
async function opEquipmentPhoto(ctx: Ctx, f: any) {
  need(ctx, "equipment");
  const e = await liveEq(ctx, f.id);
  const bytes = photoBytes(f);
  const dim = jpegSize(bytes);
  if (!dim) throw new E("Можно отправить только фото в формате JPEG");
  await roomForPhoto(ctx, bytes.length);
  const id = clean(f.op, 80), path = `${ctx.tenant.id}/${id}.jpg`, at = takenAt(ctx, f);
  await putObject(path, bytes);
  try {
    await sql`insert into dd.photos(tenant_id, id, equipment_id, inv_number, path, size, width, height, taken_by, taken_name, taken_role,
                                    taken_at, device_id)
              values (${ctx.tenant.id}, ${id}, ${e.data.id}, ${clean(e.data.inv_number, 40)}, ${path}, ${bytes.length}, ${dim.w}, ${dim.h},
                      ${ctx.user.login}, ${who(ctx)}, ${clean(ctx.user.role_title, 80)}, ${at}, ${ctx.device.id})
              on conflict (tenant_id, id) do nothing`;
  } catch (er) {
    await Promise.resolve(dropObjects([path])).catch(() => {});
    throw er;
  }
  return { id: e.data.id, photo: id, message: "Фото отправлено — появится в карточке на компьютере клиники" };
}

// 3.19: a photo of a material, as one of equipment: the laptop puts it into the card's photos (material_docs «MDP-<op>»).
async function opMaterialPhoto(ctx: Ctx, f: any) {
  need(ctx, "stock_edit", "stock_ops");
  const m = await one(ctx, "materials", clean(f.id, 60));
  if (!m || Number(m.data.active ?? 1) !== 1) throw new E("Материал не найден или убран из справочника", 404);
  const bytes = photoBytes(f);
  const dim = jpegSize(bytes);
  if (!dim) throw new E("Можно отправить только фото в формате JPEG");
  await roomForPhoto(ctx, bytes.length);
  const id = clean(f.op, 80), path = `${ctx.tenant.id}/${id}.jpg`;
  await putObject(path, bytes);
  try {
    await sql`insert into dd.photos(tenant_id, id, equipment_id, material_id, inv_number, path, size, width, height, taken_by, taken_name,
                                    taken_role, taken_at, device_id)
              values (${ctx.tenant.id}, ${id}, '', ${m.data.id}, ${clean(m.data.number || m.data.code, 40)}, ${path}, ${bytes.length}, ${dim.w},
                      ${dim.h}, ${ctx.user.login}, ${who(ctx)}, ${clean(ctx.user.role_title, 80)}, ${takenAt(ctx, f)}, ${ctx.device.id})
              on conflict (tenant_id, id) do nothing`;
  } catch (er) {
    await Promise.resolve(dropObjects([path])).catch(() => {});
    throw er;
  }
  return { id: m.data.id, photo: id, message: "Фото отправлено — появится в карточке материала на компьютере клиники" };
}

async function opBarcode(ctx: Ctx, f: any) {
  need(ctx, "stock_edit");
  const m = await one(ctx, "materials", clean(f.id, 60));
  if (!m) throw new E("Материал не найден", 404);
  const bar = clean(f.barcode, 60);
  if (!bar) throw new E("Отсканируйте штрихкод");
  const dup = await sql`select data->>'name' as name from dd.rows where tenant_id = ${ctx.tenant.id} and tbl = 'materials'
                        and data->>'barcode' = ${bar} and k <> ${m.k} and coalesce((data->>'active')::int, 1) = 1 limit 1`;
  if (dup[0]) throw new E(`Штрихкод ${bar} уже указан у материала «${dup[0].name}»`);
  await write(ctx, [{ t: "materials", k: m.k, expect: m.ver, row: { ...m.data, barcode: bar } }]);
  return { id: m.data.id, message: "Штрихкод привязан" };
}

// 3.32: the next number of a material, as the laptops make it (stock._next_mat_number): the prefix of the last numbered one
// goes on (МТ-0147 → МТ-0148), the first is МТ-0001
async function nextMatNumber(ctx: Ctx) {
  const rows = await sql`select data->>'number' as n from dd.rows where tenant_id = ${ctx.tenant.id} and tbl = 'materials'
                         and data is not null and coalesce(data->>'number', '') <> '' order by coalesce(data->>'created_at', ''), seq`;
  const parsed = rows.map((r: any) => String(r.n).trim().match(/^(.*?)(\d+)$/)).filter(Boolean) as RegExpMatchArray[];
  if (!parsed.length) return "МТ-0001";
  const prefix = parsed[parsed.length - 1][1];
  const same = parsed.filter((m) => m[1] === prefix).map((m) => m[2]);
  const used = new Set(rows.map((r: any) => String(r.n).trim()));
  const width = Math.max(...same.map((x) => x.length));
  let nxt = Math.max(...same.map((x) => Number(x))) + 1;
  while (used.has(prefix + String(nxt).padStart(width, "0"))) nxt++;
  return prefix + String(nxt).padStart(width, "0");
}

// 3.32 «Новый материал по фото»: the card, as «Новая карточка» of the program makes it; its photo is the one the phone sent for
// recognition (it becomes a photo of the card, as one of «material_photo»: a laptop takes it into the gallery) or one sent now;
// `qty` — the package in hand is received at once (the main stock, with its lot and «годен до»)
async function opMaterialNew(ctx: Ctx, f: any) {
  need(ctx, "stock_edit");
  const name = clean(f.name, 200).replace(/\s+/g, " ");
  if (!name) throw new E("Укажите название материала");
  const bar = clean(f.barcode, 60).replace(/\s+/g, "");
  if (bar) {
    const [dup] = await sql`select data->>'name' as name from dd.rows where tenant_id = ${ctx.tenant.id} and tbl = 'materials'
                            and data->>'barcode' = ${bar} and coalesce((data->>'active')::int, 1) = 1 limit 1`;
    if (dup) throw new E(`Штрихкод ${bar} уже указан у материала «${dup.name}»`);
  }
  const q = f.qty === undefined || f.qty === null || f.qty === "" ? 0 : num(f.qty);
  if (q < 0) throw new E("Количество не может быть меньше нуля");
  const lot = clean(f.lot, 60), exp = q > 0 ? day(f.expires, "Годен до") : "";
  const id = "M-" + hid(5), at = localNow(ctx), number = await nextMatNumber(ctx);
  const items: W[] = [{ t: "materials", k: ks([id]), row: { id, code: "", name, unit: clean(f.unit, 20) || "шт",
    category: clean(f.category, 100), min_qty: 0, price: 0, barcode: bar, comment: "", active: 1, created_at: at, photo_id: null,
    number, manufacturer: clean(f.manufacturer, 120), description: clean(f.description, 200), form: clean(f.form, 120),
    shelf_life: clean(f.shelf_life, 80), storage: clean(f.storage, 200), opt_qty: 0, lead_days: 0, supplier_id: null } }];
  let doc = "";
  if (q > 0) {  // the receipt in the same write as the card (as opReceive makes it: the main stock, no price)
    const loc = await place(ctx, ""), uid = hid(12);
    doc = "R-" + hid(5);
    items.push({ t: "stock_docs", k: ks([doc]), row: docRow({ id: doc, kind: "receipt", number: "", date: at.slice(0, 10),
      comment: "Первая поставка нового материала", total: 0, user_name: who(ctx), created_at: at, location_id: loc.id }) });
    items.push({ t: "stock_moves", k: ks([uid]), row: moveRow({ material_id: id, qty: q, price: 0, kind: "receipt", doc_id: doc,
      user_name: who(ctx), at, location_id: loc.id, uid }) });
    if (lot || exp) {
      const lu = hid(12);
      items.push({ t: "stock_lots", k: ks([lu]), row: { material_id: id, move_id: { $ref: [uid] }, lot, expires: exp, qty: q,
        created_at: at, uid: lu } });
    }
  }
  const pid = clean(f.op, 80);
  let photo = "";
  const rid = clean(f.recog, 80);
  const [r] = rid ? await sql`select path, size from dd.recog where tenant_id = ${ctx.tenant.id} and id = ${rid}` : [];
  // a photo sent now is checked before the card is written: a refused one must not leave a card behind (a retry would add another)
  const bytes = !r && f.data ? photoBytes(f) : null, dim = bytes ? jpegSize(bytes) : null;
  if (bytes && !dim) throw new E("Можно отправить только фото в формате JPEG");
  if (bytes) await roomForPhoto(ctx, bytes.length);
  await write(ctx, items);
  if (r) {  // the picture already in the bucket becomes the card's photo (no second upload)
    await sql`insert into dd.photos(tenant_id, id, equipment_id, material_id, inv_number, path, size, taken_by, taken_name, taken_role,
                                    taken_at, device_id)
              values (${ctx.tenant.id}, ${pid}, '', ${id}, ${number}, ${r.path}, ${r.size}, ${ctx.user.login}, ${who(ctx)},
                      ${clean(ctx.user.role_title, 80)}, ${at}, ${ctx.device.id}) on conflict (tenant_id, id) do nothing`;
    await sql`delete from dd.recog where tenant_id = ${ctx.tenant.id} and id = ${rid}`;
    photo = pid;
  } else if (bytes && dim) {
    const path = `${ctx.tenant.id}/${pid}.jpg`;
    await putObject(path, bytes);
    await sql`insert into dd.photos(tenant_id, id, equipment_id, material_id, inv_number, path, size, width, height, taken_by, taken_name,
                                    taken_role, taken_at, device_id)
              values (${ctx.tenant.id}, ${pid}, '', ${id}, ${number}, ${path}, ${bytes.length}, ${dim.w}, ${dim.h}, ${ctx.user.login},
                      ${who(ctx)}, ${clean(ctx.user.role_title, 80)}, ${takenAt(ctx, f)}, ${ctx.device.id}) on conflict (tenant_id, id) do nothing`;
    photo = pid;
  }
  return { id, number, photo, doc_id: doc, message: `Материал ${number} добавлен` + (doc ? " и принят на склад" : "") };
}

// 3.26 «Я на месте» / «Ухожу»: a row of shift_marks at the clinic's time; the laptops apply it to their timesheet as the button
// «Я пришёл» of the program. The id comes from the phone's operation, so a repeat after a lost answer is one mark.
// 3.29 «Моя смена»: «Начать смену» / «Завершить смену» are the same marks; «Перерыв» / «Закончить перерыв» are «break» / «back»
// (the laptops sum the breaks of a day into the timesheet); «check» ticks an item of the shift's checklist (shift_checks).
const MARK_MSG: Record<string, string> = { in: "Смена начата в ", out: "Смена завершена в ", break: "Перерыв с ", back: "Перерыв закончен в " };
function markRule(kind: string, last: string | null) {  // what may follow the day's last mark (app/timesheet.py mark_rule)
  if (kind === "out" && !["in", "back", "break"].includes(last || "")) return "Сначала начните смену";
  if (kind === "break" && !["in", "back"].includes(last || "")) return last === "break" ? "Перерыв уже идёт" : "Сначала начните смену";
  if (kind === "back" && last !== "break") return "Перерыв не начат";
  return "";
}
async function opShift(ctx: Ctx, f: any) {
  need(ctx, ...PHONE_PERMS.filter((x) => x !== "accounting"));
  if (f.what === "check") return opShiftCheck(ctx, f);
  const kind = ["in", "out", "break", "back"].includes(f.what) ? String(f.what) : "";
  if (!kind) throw new E("Неизвестная отметка");
  const lid = clean(f.location_id, 60);
  if (lid) await place(ctx, lid);
  const id = "SM-" + clean(f.op, 80), login = String(ctx.user.login).toLowerCase();
  const had = await one(ctx, SHIFT_T, id);  // 3.29: the same op again (its answer was lost): the mark it made, not a refusal
  if (had && had.data && String(had.data.login || "").toLowerCase() === login)
    return { id, kind: had.data.kind, at: had.data.at, message: (MARK_MSG[had.data.kind] || "Отмечено в ") + String(had.data.at).slice(11, 16) };
  const at = localNow(ctx), day = at.slice(0, 10);
  if (kind !== "in") {
    const [last] = await sql`select data->>'kind' as kind from dd.rows where tenant_id = ${ctx.tenant.id} and tbl = ${SHIFT_T}
                             and data is not null and data->>'login' = ${login} and data->>'date' = ${day}
                             order by data->>'at' desc limit 1`;
    const why = markRule(kind, last ? last.kind : null);
    if (why) throw new E(why);
  }
  await write(ctx, [{ t: SHIFT_T, k: ks([id]), row: { id, login, kind, at, date: day, location_id: lid, source: "phone",
    applied_at: null, result: null, created_at: at, updated_at: at } }]);
  return { id, kind, at, message: MARK_MSG[kind] + at.slice(11, 16) };
}

// 3.29 a tick of «Задачи на смену»: an item of the person's checklist of today (the laptops put the list into shift_days)
async function opShiftCheck(ctx: Ctx, f: any) {
  const at = localNow(ctx), day = at.slice(0, 10), login = String(ctx.user.login).toLowerCase(), item = clean(f.item, 20);
  const d = await one(ctx, DAYS_T, login + "|" + day);
  let list: any[] = [];
  try { list = JSON.parse(String(d?.data?.checklist || "[]")); } catch { list = []; }
  const it = Array.isArray(list) ? list.find((x: any) => x && x.id === item) : null;
  if (!it) throw new E("Такого пункта нет в чек-листе смены");
  const id = login + "|" + day + "|" + item, done = f.done ? 1 : 0;  // (the last tick wins: one person's own row)
  await write(ctx, [{ t: CHECK_T, k: ks([id]), row: { id, login, date: day, item, title: clean(it.title, 120), done, at, updated_at: at } }]);
  return { id, item, done: !!done, at, message: done ? "Отмечено" : "Отметка снята" };
}

// 3.27 «Сделано»: only the one the task was given to; a task done already is answered as done (a repeat), a cancelled one is not
async function opTaskDone(ctx: Ctx, f: any) {
  const t = await one(ctx, TASK_T, clean(f.id, 100));
  if (!t) throw new E("Задача не найдена", 404);
  const login = String(ctx.user.login).toLowerCase();
  if (String(t.data.assignee || "").toLowerCase() !== login) throw new E("Отметить задачу сделанной может только тот, кому её поставили", 403);
  if (t.data.status === "cancelled") throw new E("Эту задачу отменили — отмечать её не нужно");
  if (t.data.status === "done") return { id: t.data.id, message: "Задача уже отмечена сделанной" };
  const at = localNow(ctx);
  await write(ctx, [{ t: TASK_T, k: t.k, expect: t.ver, row: { ...t.data, status: "done", done_at: at, done_by: login, updated_at: at } }]);
  return { id: t.data.id, done_at: at, message: "Отмечено: сделано" };
}

// 3.27 «Поставить задачу» from a phone: an active employee of the clinic, what (1–200), details (up to 1000), the due
function taskDue(v: unknown): string {
  const s = clean(v, 40).replace("T", " ");
  if (!s) return "";
  const m = s.match(/^(\S+)(?:\s+(\d{1,2}):(\d{2})(?::\d{2})?)?$/);
  if (!m) throw new E("Срок: укажите дату, например 31.12.2026, и при желании время");
  const d = day(m[1], "Срок");
  if (m[2] === undefined) return d;
  if (+m[2] > 23 || +m[3] > 59) throw new E("Срок: такого времени нет");
  return `${d} ${m[2].padStart(2, "0")}:${m[3]}`;
}
async function opTaskAdd(ctx: Ctx, f: any) {
  need(ctx, "tasks_assign");
  const title = clean(f.title, 2000).replace(/\s+/g, " ").slice(0, 200);
  if (!title) throw new E("Напишите, что сделать");
  const login = clean(f.assignee, 60).toLowerCase();
  const [to] = login ? await sql`select login, name from dd.staff where tenant_id = ${ctx.tenant.id} and login = ${login} and active` : [];
  if (!to) throw new E("Выберите сотрудника, которому ставите задачу");
  const id = "ST-" + clean(f.op, 80), at = localNow(ctx);
  await write(ctx, [{ t: TASK_T, k: ks([id]), row: { id, created_by: String(ctx.user.login).toLowerCase(), created_name: who(ctx),
    created_pos: ctx.user.role_title || "", assignee: to.login, assignee_name: to.name || to.login, title,
    details: clean(f.details, 1000), due: taskDue(f.due), status: "open", done_at: null, done_by: null, created_at: at, updated_at: at } }]);
  return { id, message: `Задача поставлена: ${to.name || to.login}` };
}

// 3.27: whom a task can be given (the form «Поставить задачу» of a phone)
async function people(ctx: Ctx) {
  need(ctx, "tasks_assign");
  return { people: (await sql`select login, name, role_title from dd.staff where tenant_id = ${ctx.tenant.id} and active order by name`)
    .map((r: any) => ({ login: r.login, name: r.name, role_title: r.role_title })) };
}

const OPS: Record<string, (ctx: Ctx, f: any) => Promise<any>> = {
  receive: opReceive, use: opUse, decide: opDecide, approval_cancel: opApprovalCancel, request: opRequest,
  request_accept: opRequestStatus, request_reject: opRequestStatus, request_cancel: opRequestStatus, transfer: opTransfer,
  equipment_set: opEquipmentSet, equipment_inventory: opEquipmentInventory, equipment_event: opEquipmentEvent, barcode: opBarcode,
  equipment_photo: opEquipmentPhoto, material_photo: opMaterialPhoto, shift: opShift,
  task_done: opTaskDone, task_add: opTaskAdd,  // 3.27: «Задачи»
  pass: opPass,  // 3.30: «Передать директору» (decide also takes the purchases and the shortages)
  material_new: opMaterialNew,  // 3.32: «Новый материал по фото»
  instrument_writeoff: opInstrumentWriteoff, set_mark: opSetMark, set_missing: opSetMissing,  // 3.33 «Инструменты»
  kb_progress: opKbProgress,  // 3.34 «База знаний»
};

// {op: the phone's own id of the operation (a repeat after a lost answer is done once), kind, id: the row it is about, …}
async function op(ctx: Ctx, f: any) {
  const id = clean(f.op, 80);
  if (!/^[A-Za-z0-9_-]{8,80}$/.test(id)) throw new E("Неверная операция");
  const fn = OPS[f.kind];
  if (!fn) throw new E("Неизвестная операция");
  // the id is claimed first (one insert wins), so two copies sent at once — a repeat while the first is still running — run once
  const claim = await sql`insert into dd.ops(tenant_id, id, login, kind) values (${ctx.tenant.id}, ${id}, ${ctx.user.login}, ${f.kind})
                          on conflict do nothing returning id`;
  if (!claim.length) {
    const [d] = await sql`select result, at < now() - interval '2 minutes' as old from dd.ops where tenant_id = ${ctx.tenant.id} and id = ${id}`;
    if (d?.result) return { ...d.result, repeated: true };   // the phone sent it again after a lost answer
    if (!d || !d.old) throw new E("Операция ещё выполняется — повторю позже", 503);  // (no row: the first copy failed, a retry runs it)
    throw new E("Операция не завершилась — проверьте данные и сделайте её заново", 409);
  }
  let res;
  try { res = await fn(ctx, f); } catch (e) {
    await sql`delete from dd.ops where tenant_id = ${ctx.tenant.id} and id = ${id} and result is null`.catch(() => {});
    throw e;
  }
  await sql`update dd.ops set result = ${sql.json(res ?? {})}::jsonb where tenant_id = ${ctx.tenant.id} and id = ${id}`;
  return res;
}

// ------------------------------------------------------------------------------------------------------------- router --
Deno.serve(async (req: Request) => {
  await loadOrigins();
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors(req) });
  const path = new URL(req.url).pathname.replace(/^.*?\/stock(?=\/|$)/, "").replace(/\/+$/, "");
  try {
    if (req.method === "GET" && (path === "" || path === "/v1/ping")) return json(req, { app: "dentaldesk-stock", api: API });
    if (req.method !== "POST") throw new E("Не найдено", 404);
    const len = Number(req.headers.get("content-length") || 0);
    if (len > 8_000_000) throw new E("Слишком большой запрос", 413);
    let f: any = {};
    try { f = await req.json(); } catch { throw new E("Неверный запрос"); }
    if (!f || typeof f !== "object" || Array.isArray(f)) throw new E("Неверный запрос");
    switch (path) {
      case "/v1/join": return json(req, await join(req, f));
      case "/v1/register": return json(req, await register(req, f));
      case "/v1/invite": return json(req, await invite(await laptop(req)));
      case "/v1/status": return json(req, await status(await laptop(req), f));
      case "/v1/push": return json(req, await push(await laptop(req), f));
      case "/v1/pull": return json(req, await lpull(await laptop(req), f));
      case "/v1/staff": return json(req, await staff(await laptop(req), f));
      case "/v1/pair": return json(req, await pair(await laptop(req), f));
      case "/v1/photos": return json(req, await photos(await laptop(req), f));
      case "/v1/photo": return json(req, await photo(await laptop(req), f));
      case "/v1/photo_done": return json(req, await photoDone(await laptop(req), f));
      case "/v1/recog": return json(req, await lrecog(await laptop(req), f));          // 3.32: the photo of a package
      case "/v1/recog_done": return json(req, await lrecogDone(await laptop(req), f));
      case "/v1/phones": return json(req, await phones(await laptop(req)));
      case "/v1/media_have": return json(req, await mediaHave(await laptop(req), f));      // 3.33: videos and instructions
      case "/v1/media_up": return json(req, await mediaUp(await laptop(req), f));
      case "/v1/media_forget": return json(req, await mediaForget(await laptop(req), f));
      case "/v1/media_usage": return json(req, await mediaUsage(await laptop(req)));  // 3.34: the clinic's room
      case "/v1/leave": {
        const c = await laptop(req);
        await sql`update dd.devices set revoked = true, token_hash = null where id = ${c.device.id}`;
        // a demo clinic its last laptop left (the program left the demo) is not kept
        if (c.tenant.demo) {
          const [o] = await sql`select count(*)::int as n from dd.devices where tenant_id = ${c.tenant.id} and kind = 'laptop' and not revoked`;
          if (!o.n) await dropTenant(c.tenant.id).catch((e) => console.error("demo leave", e));
        }
        return json(req, { ok: true });
      }
      case "/p/hello": return json(req, await hello(req, f));
      case "/p/staff": {
        const d = await phoneDevice(req);
        return json(req, { clinic: d.tenant.name, staff: await staffList(d.tenant_id), bound: d.login && d.pin_hash ? d.login : null });
      }
      case "/p/login": return json(req, await login(req, f));
      case "/p/pair_info": return json(req, await pairInfo(req, f));
      case "/p/pair": return json(req, await pairPhone(req, f));
      case "/p/pin": return json(req, await newPin(await phone(req), f));
      case "/p/me": return json(req, { user: me(await phone(req)) });
      case "/p/pull": return json(req, await ppull(await phone(req), f));
      case "/p/op": return json(req, await op(await phone(req), f));
      case "/p/people": return json(req, await people(await phone(req)));
      case "/p/recog_hello": return json(req, await recogHello(await phone(req)));   // 3.32 «Новый материал по фото»
      case "/p/recog": return json(req, await recogAdd(await phone(req), f));
      case "/p/recog_get": return json(req, await recogGet(await phone(req), f));
      case "/p/media": return json(req, await pmedia(await phone(req), f));                // 3.33 «Как обрабатывать»
      case "/p/kb_media": return json(req, await pkbMedia(await phone(req), f));          // 3.34 «Смотреть обучение»
      case "/p/media_begin": case "/p/media_chunk": case "/p/media_end": case "/p/media_job": case "/p/media_cancel":
      case "/p/media_pdf":
        await phone(req);
        throw new E("Видео загружают в Wi-Fi клиники", 400);
      case "/p/logout": {
        const s = req.headers.get("x-dd-session") || "";
        if (s) await sql`delete from dd.sessions where token_hash = ${await sha(s)}`;
        return json(req, { ok: true });
      }
      case "/p/leave": {
        const d = await phoneDevice(req);
        await sql`delete from dd.sessions where device_id = ${d.id}`;
        await sql`update dd.devices set revoked = true, token_hash = null where id = ${d.id}`;
        return json(req, { ok: true });
      }
    }
    throw new E("Не найдено", 404);
  } catch (e) {
    if (e instanceof E) return json(req, { error: e.message }, e.code);
    console.error("stock", path, e);
    return json(req, { error: "Ошибка сервера. Попробуйте ещё раз." }, 500);
  }
});
