"use strict";
/* 2.14: expenses of the day in «Касса» (an administrator sees only today's own entries, «Бухгалтерия» sees all)
   and the day report by e-mail and Telegram (2.14.1): preview, «Отправить сейчас», settings of the bot and the mailbox. */
const DX = {data: null};
const DX_BIG = 50000;  // 3.24.5: from this sum an expense of the day is asked about once
/** 3.24: whether the owner's reports really go (daily.delivery): a line, with «Настроить отчёт» when they do not.
 *  A director read «Отправка отчёта не настроена» while reports came to him — from a computer outside the clinic. */
function deliveryLine(dv, cls = "") {
  if (!dv || !dv.text) return "";
  const kind = dv.warn ? "warn-line bad" : dv.state === "demo" ? "warn-line" : "ok-line";
  return `<div class="${kind} dr-dv ${cls}">${esc(dv.text)}${dv.warn || dv.state === "demo" ? setLink("dayRepPanel", "Настроить отчёт") : ""}</div>`;
}

async function dayExpensesPanel(host) {
  if (!host || !canAny("expenses_day", "accounting")) return;
  let r;
  try { r = await api.day_expenses(); } catch (e) { host.innerHTML = `<div class="warn-line bad">${esc(errText(e))}</div>`; return; }
  DX.data = r;
  const st = r.report;
  const stTxt = st ? (st.status === "sent" ? `<span class="pill st-ok" title="${esc(st.where || "")}">отчёт отправлен ${esc((st.sent_at || "").slice(11, 16))}</span>`
    : `<span class="pill st-cancel" title="${esc(st.error || "")}">отчёт не ушёл — повторю сам</span>`) : "";
  host.innerHTML = `<div class="pbody dx"><div class="pb-head"><b>Расходы за сегодня</b>
      <span class="muted">${r.all ? "все сотрудники" : "ваши записи — завтра список начнётся заново"}</span><span class="grow"></span>${stTxt}
      <button class="btn ghost small" id="dxRep">Отчёт за день</button></div>
    <form class="dx-add" id="dxForm">
      <input class="input" id="dxSum" inputmode="decimal" placeholder="Сумма, ₽" autocomplete="off">
      <select class="input" id="dxCat">${r.categories.map(c => `<option>${esc(c)}</option>`).join("")}</select>
      <input class="input" id="dxCom" placeholder="На что (вода, такси…)" title="На что: вода, курьер, такси…" maxlength="300">
      <select class="input" id="dxMet">${r.methods.map(m => `<option>${esc(m)}</option>`).join("")}</select>
      <label class="dx-doc"><input type="checkbox" id="dxDoc" checked>есть чек или документ</label>
      <button class="btn" type="submit">Записать</button></form>
    ${r.rows.length ? `<table class="tbl compact dx-t"><thead><tr><th>Время</th><th>Статья</th><th>На что</th><th>Как оплачено</th><th>Документ</th>${r.all ? "<th>Кто внёс</th>" : ""}<th class="num">Сумма</th><th></th></tr></thead><tbody>${
      r.rows.map(x => `<tr><td>${esc(x.created_at.slice(11, 16))}</td><td>${esc(x.category)}</td><td>${esc(x.comment || "")}</td><td class="muted">${esc(x.method)}</td>
        <td>${x.doc ? '<span class="muted">есть</span>' : '<span class="pill dx-nodoc">без документа</span>'}</td>${r.all ? `<td class="muted">${esc(x.user_name || "")}</td>` : ""}
        <td class="num"><b>${money(x.amount)}</b></td><td class="row-acts"><button class="linkbtn" data-dxdel="${esc(x.id)}" title="Удалить">×</button></td></tr>`).join("")}</tbody>
      <tfoot><tr><td colspan="${r.all ? 6 : 5}">Итого${r.nodoc ? ` · без документов ${money(r.nodoc)}` : ""}</td><td class="num">${money(r.total)}</td><td></td></tr></tfoot></table>`
      : `<div class="muted dx-empty">Сегодня расходов пока нет. Наличные «из кассы» сразу уменьшают кассу в открытой смене.</div>`}</div>`;
  $("#dxForm", host).onsubmit = async e => {
    e.preventDefault();
    // 3.24.5: a big sum and cash «из кассы» without an open shift are asked about (the server refuses more than r.max)
    const sum = parseFloat(String($("#dxSum", host).value).replace(/[\s ]/g, "").replace(",", "."));
    const cash = $("#dxMet", host).value === r.methods[0];
    if (sum > 0 && sum <= (r.max || Infinity)) {
      if (sum >= DX_BIG && !(await ask(`Записать расход ${money(sum)}?`, {ok: "Записать", text: "Сумма большая для расхода за день — проверьте, нет ли лишних нулей."}))) return;
      if (cash && !r.shift_open && !(await ask("Кассовая смена не открыта", {ok: "Записать без смены",
        text: "Расход запишется, но наличные в кассе он не уменьшит. Чтобы касса сошлась, откройте смену в «Касса» и запишите расход после этого."}))) return;
    }
    try {
      await api.day_expense_save({amount: $("#dxSum", host).value, category: $("#dxCat", host).value, comment: $("#dxCom", host).value,
        method: $("#dxMet", host).value, doc: $("#dxDoc", host).checked});
      toast("Расход записан");
      if (S.view === "cash") loadCash(); else dayExpensesPanel(host);
    } catch (err) { toast(errText(err), true); }
  };
  $$("[data-dxdel]", host).forEach(b => b.onclick = async () => {
    const x = r.rows.find(y => y.id === b.dataset.dxdel);
    if (!(await ask("Удалить расход?", {danger: true, ok: "Удалить", text: `${x.category}: ${money(x.amount)}${x.comment ? " — " + x.comment : ""}`}))) return;
    try { await api.day_expense_delete(x.id); toast("Удалено"); if (S.view === "cash") loadCash(); else dayExpensesPanel(host); } catch (err) { toast(errText(err), true); }
  });
  $("#dxRep", host).onclick = () => openDayReport();
}

async function openDayReport(day) {
  let r;
  try { r = await api.day_report(day || null); } catch (e) { return toast(errText(e), true); }
  const st = r.state, dv = r.delivery || {};
  const canSend = !dv.channels || (dv.channels.length > 0 && !dv.demo);  // 3.24: no «Отправить» where nothing can go
  const box = modal(`<div class="m-h"><h3>Отчёт за ${esc(fmtDate(r.day))}</h3><button class="x" data-close>×</button></div>
    <div class="m-b"><pre class="dx-text">${esc(r.text)}</pre>
      ${st ? `<div class="${st.status === "sent" ? "ok-line" : "warn-line"}">${st.status === "sent" ? `Отправлен ${esc(fmtDT(st.sent_at))} — ${esc(st.where || "")}${st.sender ? ` (с компьютера «${esc(st.sender)}»)` : ""}` : `Не отправлен: ${esc(st.error || "")}`}</div>` : ""}
      ${!st || st.status !== "sent" || dv.warn ? deliveryLine(dv) : ""}</div>
    <div class="m-f"><span class="muted">Отчёт уходит владельцу в Telegram или на почту, с файлом Excel</span><button class="btn ghost" data-close>Закрыть</button>
      <button class="btn ghost" id="drPrint">Печать</button>${canSend ? `<button class="btn" id="drSend">${st && st.status === "sent" ? "Отправить ещё раз" : "Отправить владельцу"}</button>` : ""}</div>`, {wide: true});
  $("#drPrint", box).onclick = () => { $("#printArea").innerHTML = `<pre style="font:13px/1.5 inherit;white-space:pre-wrap">${esc(r.text)}</pre>`; window.print(); };
  if (canSend) $("#drSend", box).onclick = async () => {
    const b = $("#drSend", box); b.disabled = true; b.textContent = "Отправляю…";
    try { const s = await api.day_report_send(r.day, true); toast(`Отчёт отправлен: ${s.where}`); closeModal(); if (S.view === "cash") loadCash(); }
    catch (e) { toast(errText(e), true); b.disabled = false; b.textContent = "Отправить владельцу"; }
  };
}

/* ------------------------------------------------ settings: the day report in Telegram and by e-mail */
async function loadDaySettings() {
  const box = $("#dayRepBody"); if (!box) return;
  let s;
  try { s = await api.day_report_settings(); } catch (e) { box.innerHTML = `<div class="warn-line bad">${esc(errText(e))}</div>`; return; }
  const PRESET = {"smtp.yandex.ru": "Яндекс", "smtp.mail.ru": "Mail.ru", "smtp.gmail.com": "Gmail"};
  let chats = (s.tg_chats || []).map(c => ({...c, on: true})), bot = s.tg_bot || "";
  const drawChats = () => {  // 3.21.3: who gets the reports, since when and how they joined
    $("#tgChats", box).innerHTML = chats.length ? chats.map((c, i) => `<label class="dr-chat"><input type="checkbox" data-ci="${i}" ${c.on ? "checked" : ""}>${esc(c.name || c.id)}${
      c.at ? `<span class="muted">${c.how === "link" ? " — по ссылке" : ""}, с ${esc(fmtDate(c.at.slice(0, 10)))}</span>` : ""}</label>`).join("")
      : `<span class="muted">Пока никого нет — нажмите «Добавить получателя».</span>`;
    $$("[data-ci]", box).forEach(x => x.onchange = () => { chats[+x.dataset.ci].on = x.checked; });
  };
  const who = s.sends_here ? "этот компьютер" : `основной компьютер клиники${s.sender ? ` («${esc(s.sender)}»)` : ""}`;
  const dv = s.delivery || {};  // 3.24: does the report go now, from which computer, when the last one went
  box.innerHTML = `${dv.text ? `<div class="${dv.warn ? "warn-line bad" : dv.state === "demo" ? "warn-line" : "ok-line"} dr-dv">${esc(dv.text)}</div>` : ""}<div class="dr-ch">
      <label class="switch-row"><input type="checkbox" id="tgOn" ${s.tg_on ? "checked" : ""}><span class="sw"></span><b>Telegram</b> — отправлять отчёт владельцу в Telegram</label>
      <ol class="dr-steps">
        <li>В Telegram откройте <b>@BotFather</b>, отправьте <code>/newbot</code>, придумайте имя бота (например «Отчёты клиники») — BotFather пришлёт токен.</li>
        <li>Вставьте токен сюда и нажмите «Проверить бота».
          <div class="row dr-row"><input class="input" id="tgToken" type="password" autocomplete="new-password" placeholder="${s.has_tg_token ? "сохранён — оставьте пустым" : "1234567890:AA…"}">
            <button class="btn ghost small" id="tgCheck">Проверить бота</button><span class="muted" id="tgBot">${bot ? `бот <b>@${esc(bot)}</b>` : ""}</span></div>
          ${s.token_here === false ? `<div class="warn-line">Токен бота сохранён на компьютере не из сети клиники — вставьте его здесь заново.</div>` : ""}</li>
        <li>Получатели отчёта — владелец, директор, администратор (до 10 человек):
          <div class="dr-chats" id="tgChats"></div>
          <div class="row dr-row"><button class="btn small" id="tgInvite">Добавить получателя</button>
            <button class="btn ghost small" id="tgFind">Найти, кто написал боту</button></div>
          <div class="dr-invite" id="tgInv" hidden></div></li>
      </ol></div>
    <div class="dr-ch">
      <label class="switch-row"><input type="checkbox" id="drOn" ${s.enabled ? "checked" : ""}><span class="sw"></span><b>Почта</b> — отправлять отчёт на электронную почту</label>
      <div class="form">
        <label class="wide">Куда отправлять (можно несколько через запятую)<input class="input" id="drTo" value="${esc(s.to)}" placeholder="owner@yandex.ru"></label>
        <label>Почта-отправитель<select class="input" id="drProv">${Object.entries(PRESET).map(([h, t]) => `<option value="${h}" ${s.host === h ? "selected" : ""}>${t}</option>`).join("")}<option value="" ${PRESET[s.host] ? "" : "selected"}>Другая</option></select></label>
        <label>Сервер SMTP<input class="input" id="drHost" value="${esc(s.host)}"></label>
        <label>Порт<input class="input" id="drPort" value="${esc(s.port)}" inputmode="numeric"></label>
        <label>Ящик-отправитель (логин)<input class="input" id="drLogin" value="${esc(s.login)}" placeholder="clinic.reports@yandex.ru" autocomplete="off"></label>
        <label>Пароль приложения<input class="input" id="drPass" type="password" placeholder="${s.has_pass ? "сохранён — оставьте пустым" : ""}" autocomplete="new-password"></label>
      </div>
      <p class="hint">Пароль приложения: Яндекс — id.yandex.ru → «Безопасность» → «Пароли приложений» → «Почта»; Mail.ru — «Безопасность» → «Пароли для внешних приложений». Обычный пароль ящика почта не принимает.</p></div>
    <div class="form"><label>Время отправки<input class="input" id="drTime" type="time" value="${esc(s.time)}"></label></div>
    <label class="switch-row"><input type="checkbox" id="drClose" ${s.on_close ? "checked" : ""}><span class="sw"></span>Отправлять сразу при закрытии кассовой смены</label>
    <label class="switch-row"><input type="checkbox" id="drWeek" ${s.week_on !== false ? "checked" : ""}><span class="sw"></span>Отчёт за неделю — по понедельникам: деньги, расходы, приёмы, табель${typeof openPeriodReport === "function" && can("accounting") ? ` <button class="linkbtn" type="button" id="drWeekSee">посмотреть</button>` : ""}</label>
    <label class="switch-row"><input type="checkbox" id="drMonth" ${s.month_on !== false ? "checked" : ""}><span class="sw"></span>Отчёт за месяц — 1-го числа: прибыль и убытки, движение денег, зарплата и мотивация, табель${typeof openPeriodReport === "function" && can("accounting") ? ` <button class="linkbtn" type="button" id="drMonthSee">посмотреть</button>` : ""}</label>
    <p class="hint">Отчёт: поступления по способам оплаты, все расходы дня (с документами и без), кассовая смена и файл Excel. Без интернета отчёт подождёт и уйдёт, когда связь появится. Настройки общие для всех компьютеров клиники; отчёты сам отправляет ${who}. Токен бота и пароль почты хранятся в зашифрованном виде.</p>
    <div class="row"><button class="btn" id="drSave">Сохранить</button><button class="btn ghost" id="drTest">Сохранить и отправить отчёт за сегодня</button><span class="msg" id="drMsg"></span></div>`;
  drawChats();
  const lk = $("#tgLink", box);  // the program's window must not leave for t.me: open it in the browser
  if (lk) lk.onclick = e => { e.preventDefault(); const pw = window.pywebview && window.pywebview.api; if (pw && pw.open_url) pw.open_url(lk.href); else window.open(lk.href, "_blank"); };
  const msgD = (t, ok) => { $("#drMsg").textContent = t; $("#drMsg").className = "msg " + (ok ? "ok" : "bad"); };
  $("#drProv").onchange = e => { if (e.target.value) { $("#drHost").value = e.target.value; $("#drPort").value = 465; } };
  const tok = () => $("#tgToken").value.trim();
  $("#tgCheck").onclick = async () => {
    try { const b = await api.day_report_tg_check(tok()); bot = b.username; $("#tgBot").innerHTML = `бот <b>@${esc(bot)}</b> — работает`;
      toast(`Бот @${bot} на связи. Теперь владелец открывает t.me/${bot} и нажимает «Старт».`); }
    catch (e) { $("#tgBot").innerHTML = `<span class="bad-t">${esc(errText(e))}</span>`; }
  };
  // 3.21.3: the person opens the link (or the QR) on their phone and presses «Старт» — the program finds them by the code
  let invTimer = null;
  const stopInv = () => { if (invTimer) clearInterval(invTimer); invTimer = null; };
  $("#tgInvite").onclick = async () => {
    const b = $("#tgInvite"); b.disabled = true;
    let r;
    try { r = await api.day_report_tg_invite(tok()); } catch (e) { b.disabled = false; return toast(errText(e), true); }
    b.disabled = false; bot = r.bot; $("#tgToken").value = ""; $("#tgBot").innerHTML = `бот <b>@${esc(bot)}</b> — работает`;
    const inv = $("#tgInv", box); inv.hidden = false;
    inv.innerHTML = `${r.qr ? `<img class="dr-qr" src="${r.qr}" alt="QR-код ссылки">` : ""}<div class="dr-inv-b"><b>Ссылка для нового получателя</b>
      <div class="row dr-row"><input class="input" id="tgInvLink" readonly value="${esc(r.link)}"><button class="btn ghost small" id="tgInvCopy">Копировать</button></div>
      <p class="hint">Получатель наводит камеру телефона на QR-код или открывает ссылку (её можно переслать в мессенджере) и нажимает «Старт» в боте. Он появится в списке сам, бот ответит ему «Готово». Ссылка действует сутки.</p>
      <div class="muted" id="tgInvSt">Жду, когда получатель нажмёт «Старт»…</div></div>`;
    $("#tgInvCopy", inv).onclick = async () => toast((await dpClip(r.link)) ? "Ссылка скопирована — отправьте её получателю" : "Не удалось скопировать", false);
    stopInv();
    let n = 0;
    invTimer = setInterval(async () => {
      if (!document.body.contains(inv) || ++n > 200) {  // about 10 minutes; later the program adds the person by itself
        stopInv();
        const st = $("#tgInvSt", inv); if (st) st.textContent = "Окно больше не ждёт, но ссылка действует сутки — получатель добавится сам.";
        return;
      }
      try {
        const w = await api.day_report_tg_wait(r.code);
        const add = (w.added || []).filter(a => !chats.some(c => c.id === a.id));
        if (add.length) {
          chats.push(...add.map(a => ({...a, on: true}))); drawChats(); $("#tgOn").checked = true;
          toast(`Добавлен получатель: ${add.map(a => a.name).join(", ")}`);
        }
        if (!w.waiting) { stopInv(); $("#tgInvSt", inv).textContent = add.length ? `Готово: ${add.map(a => a.name).join(", ")} получает отчёты.` : "Ссылка использована."; }
      } catch (e) { /* no connection for a moment: asked again in 3 seconds */ }
    }, 3000);
  };
  $("#tgFind").onclick = async () => {
    try {
      const found = await api.day_report_tg_chats(tok());
      for (const f of found) if (!chats.some(c => c.id === f.id)) chats.push({...f, on: true});
      drawChats();
      toast(found.length ? `Нашлось: ${found.length}. Отметьте, кому отправлять, и нажмите «Сохранить».` : "Боту ещё никто не писал — откройте бота в Telegram и нажмите «Старт», затем повторите.", !found.length);
    } catch (e) { toast(errText(e), true); }
  };
  const save = async () => {
    const r = await api.day_report_settings_save({enabled: $("#drOn").checked, to: $("#drTo").value, host: $("#drHost").value, port: $("#drPort").value,
      login: $("#drLogin").value, password: $("#drPass").value, time: $("#drTime").value, on_close: $("#drClose").checked, security: "ssl",
      week_on: $("#drWeek").checked, month_on: $("#drMonth").checked,
      tg_on: $("#tgOn").checked, tg_token: tok(), tg_bot: bot, tg_chats: chats.filter(c => c.on).map(c => ({id: c.id, name: c.name})),
      tg_known: chats.map(c => c.id)});  // 3.21.3: only the unticked go — a person who joined by the link meanwhile stays
    $("#drPass").value = ""; $("#tgToken").value = "";
    return r;
  };
  [["#drWeekSee", "week"], ["#drMonthSee", "month"]].forEach(([id, k]) => { const b = $(id, box); if (b) b.onclick = e => { e.preventDefault(); e.stopPropagation(); openPeriodReport(k); }; });
  $("#drSave").onclick = async () => { try { await save(); msgD("Сохранено", true); } catch (e) { msgD(errText(e), false); } };
  $("#drTest").onclick = async () => {
    msgD("Отправляю…", true);
    try { await save(); const r = await api.day_report_send(null, true); msgD(`Отчёт отправлен: ${r.where}`, true); }
    catch (e) { msgD(errText(e), false); }
  };
}
