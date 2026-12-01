"use strict";
/* 3.22: «Передача денежных средств» (cash_transfer.py). «Касса» → «Передать деньги»: the administrator hands cash from the drawer
   to a named person, the act prints in two copies at once, the money is «в процессе передачи» until the recipient confirms the
   receipt under their own account. The recipient gets a notice; the director sees every transfer, the report per recipient and
   the journal of financial control. A finished transfer cannot be changed: the window shows no button for it, the server refuses. */

const CT_PILL = {pending: "st-come", rejected: "st-cancel", confirmed: "st-ok", returned: "st-done"};
const ctMoney2 = n => (Math.round((+n || 0) * 100) / 100).toLocaleString("ru-RU", {minimumFractionDigits: 2, maximumFractionDigits: 2}) + " ₽";
const ctCap = s => s ? s[0].toUpperCase() + s.slice(1) : s;
function ctWords(n) {  // «Сто пятьдесят тысяч рублей 00 копеек»
  const r = Math.floor(Math.round((+n || 0) * 100) / 100), k = Math.round((+n || 0) * 100) % 100;
  const rub = typeof numWords === "function" ? numWords(r) : `${r} ${plural(r, "рубль", "рубля", "рублей")}`;
  return `${ctCap(rub)} ${String(k).padStart(2, "0")} ${plural(k, "копейка", "копейки", "копеек")}`;
}
const ctShort = name => {  // «Иванова Анна Петровна» → «Иванова А. П.»
  const p = String(name || "").trim().split(/\s+/);
  return p.length < 2 ? (name || "") : `${p[0]} ${p.slice(1, 3).map(x => x[0] + ".").join(" ")}`;
};
const ctPill = t => `<span class="pill ${CT_PILL[t.status] || ""}">${esc(t.status_title)}</span>`;
const ctCanAny = () => canAny("cash_transfer", "cash_receive", "cash_control");

/* ------------------------------------------------------------------ «Касса»: the list under the cash shift */
async function ctPanel(host) {
  if (!host || !ctCanAny()) return;
  const day = ($("#cashDay") && $("#cashDay").value) || iso(new Date());
  let r;
  try { r = await api.cash_transfers({from: day, to: day}); } catch (e) { host.innerHTML = ""; return; }
  const rows = r.items, it = r.in_transit || {};
  host.innerHTML = `<div class="pbody ct-panel"><div class="pb-head"><b>Передачи денег</b>
      ${it.n ? `<span class="ct-transit" title="Деньги вне кассы, получатель ещё не подтвердил">В процессе передачи: <b>${money(it.sum)}</b> (${it.n})${it.rejected ? ` · не подтверждено получателем: ${it.rejected}` : ""}</span>` : ""}
      <span class="grow"></span>
      <button class="btn ghost small" id="ctRep">Отчёт по получателям</button><button class="btn ghost small" id="ctJr">Журнал передач</button></div>
    ${rows.length ? `<table class="tbl ct-tbl"><thead><tr><th>№ акта</th><th>Когда</th><th class="num">Сумма</th><th>Передал → получил</th><th>Куда</th><th>Состояние</th></tr></thead><tbody>${
      rows.map(t => `<tr data-ct="${esc(t.id)}" class="${t.open ? "ct-open" : ""}"><td class="nowrap">${esc(t.number)}${t.nfiles ? ' <span class="muted" title="Приложен документ">📎</span>' : ""}</td>
        <td class="nowrap">${t.created_at.slice(0, 10) === day ? hm(t.created_at) : fmtDT(t.created_at)}</td><td class="num nowrap"><b>${money(t.amount)}</b></td>
        <td>${esc(t.created_by || "—")} → <b>${esc(t.to_name || "—")}</b><small class="muted" style="display:block">${esc(t.kind_title)}</small></td>
        <td>${esc(t.dest_title)}</td><td>${ctPill(t)}${t.conflict ? ' <span class="pill st-cancel" title="Возврат и подтверждение на разных компьютерах">расхождение</span>' : ""}
        ${t.can && t.can.confirm ? ' <span class="ct-you">ждёт вашего подтверждения</span>' : ""}</td></tr>`).join("")}</tbody></table>`
      : `<div class="empty"><b>За этот день передач денег нет</b><span class="muted">${can("cash_transfer") ? "Деньги директору, инкассатору или другому сотруднику — кнопкой «Передать деньги» у кассовой смены." : "Здесь появятся передачи, которые вам оформят."}</span></div>`}</div>`;
  $$("tr[data-ct]", host).forEach(tr => tr.onclick = () => ctOpen(tr.dataset.ct));
  $("#ctRep", host).onclick = () => ctReport();
  $("#ctJr", host).onclick = () => ctJournal();
}

/* ------------------------------------------------------------------ the form «Передать деньги» */
async function ctForm() {
  let f;
  try { f = await api.cash_transfer_form(); } catch (e) { return toast(errText(e), true); }
  if (!f.users) return toast("Передача денег работает с учётными записями сотрудников: получатель подтверждает получение под своим входом. Директор заводит сотрудников в разделе «Сотрудники».", true);
  if (!f.shift) return toast("Сначала откройте кассовую смену: деньги передаются из кассы смены", true);
  const ppl = k => f.people.filter(p => p.kinds.includes(k));
  const kinds = f.kinds.map(k => ({...k, n: k.key === "collector" ? 1 : ppl(k.key).length}));
  const first = (kinds.find(k => k.n && k.key !== "collector") || kinds.find(k => k.key === "collector")).key;
  const box = modal(`<div class="m-h"><h3>Передача денежных средств</h3><button class="x" data-close>×</button></div>
    <div class="m-b ct-form">
      <div class="ct-avail"><span>Доступно наличных в кассе</span><b>${money(f.available)}</b>${f.today.n ? `<small>Сегодня уже передано: ${f.today.n} на ${money(f.today.sum)}</small>` : ""}</div>
      <label class="fl">Сумма передачи, ₽<input class="input ct-amount" id="ctA" type="number" min="1" step="0.01" max="${f.available}" inputmode="decimal" autofocus></label>
      <div class="fl"><span>Кому переданы деньги</span><div class="ct-kinds" role="radiogroup">${kinds.map(k => `<label class="ct-kind ${k.n ? "" : "off"}" title="${k.n ? "" : "Нет сотрудников с правом «Касса: получение переданных денег» — директор даёт его в «Сотрудники → Должности»"}">
          <input type="radio" name="ctK" value="${k.key}" ${k.key === first ? "checked" : ""} ${k.n ? "" : "disabled"}><span>${esc(k.title)}</span></label>`).join("")}</div></div>
      <label class="fl" id="ctWhoL">Получатель<select class="input" id="ctWho"></select></label>
      <div class="grid2" id="ctExt" hidden><label class="fl">Инкассатор: фамилия и инициалы<input class="input" id="ctN" placeholder="например, Петров П. П."></label>
        <label class="fl">Сумка, пломба или квитанция №<input class="input" id="ctNo" placeholder="необязательно"></label></div>
      <label class="fl">Куда передаются деньги<select class="input" id="ctD">${f.dests.map(d => `<option value="${d.key}">${esc(d.title)}</option>`).join("")}</select></label>
      <label class="fl">Комментарий (основание передачи)<input class="input" id="ctC" maxlength="300" placeholder="например, выручка за день в сейф директора"></label>
      <p class="hint">Передача — не расход клиники: деньги меняют место хранения. Программа напечатает акт в двух экземплярах. Пока получатель не подтвердит получение под своей учётной записью, деньги числятся «в процессе передачи» — не в кассе и не у получателя.</p>
      <div class="auth-err" id="ctErr"></div></div>
    <div class="m-f"><span class="muted"></span><button class="btn ghost" data-close>Отмена</button><button class="btn" id="ctOk">Оформить передачу и распечатать акт</button></div>`);
  const kind = () => ($("input[name=ctK]:checked", box) || {}).value;
  const draw = () => {
    const k = kind(), ext = k === "collector";
    $("#ctExt", box).hidden = !ext; $("#ctWhoL", box).hidden = ext;
    $("#ctWho", box).innerHTML = ppl(k).map(p => `<option value="${esc(p.login)}">${esc(p.name)}${p.position ? " — " + esc(p.position) : ""}</option>`).join("");
    const d = (f.kinds.find(x => x.key === k) || {}).dest; if (d) $("#ctD", box).value = d;
  };
  $$("input[name=ctK]", box).forEach(r => r.onchange = draw); draw();
  const rid = reqId(), ok = $("#ctOk", box);
  ok.onclick = () => busy(ok, async () => {
    const k = kind(), a = +$("#ctA", box).value;
    if (a > f.available + 0.009) { $("#ctErr", box).textContent = `В кассе по расчёту ${money(f.available)} — больше передать нельзя`; return; }
    try {
      const t = await api.cash_transfer_make({amount: $("#ctA", box).value, to_kind: k, to_login: k === "collector" ? "" : $("#ctWho", box).value,
        to_name: k === "collector" ? $("#ctN", box).value : "", to_note: k === "collector" ? $("#ctNo", box).value : "",
        dest: $("#ctD", box).value, comment: $("#ctC", box).value, request_id: rid});
      closeModal(); toast(`Передача № ${t.number} оформлена: ${money(t.amount)} — ждёт подтверждения получателя`);
      if (typeof loadCash === "function" && S.view === "cash") loadCash();
      ctPrintAct(t);
    } catch (e) { $("#ctErr", box).textContent = errText(e); }
  });
}

/* ------------------------------------------------------------------ the act, two copies */
function ctActHtml(t, copy) {
  const c = t.clinic || {};
  const to = [t.to_pos, t.to_name].filter(Boolean).join(", ") + (t.to_note ? ` (${t.to_note})` : "");
  return `<div class="ct-act">
    <div class="ct-act-brand"><b>${esc(c.brand || "")}</b>${c.name && c.name !== c.brand ? `<span>${esc(c.name)}${c.inn ? `, ИНН ${esc(c.inn)}` : ""}</span>` : c.inn ? `<span>ИНН ${esc(c.inn)}</span>` : ""}</div>
    <div class="ct-act-title">Акт приёма-передачи денежных средств</div>
    <div class="ct-act-no">№ ${esc(t.number)} от ${esc(t.created_at.slice(8, 10) + "." + t.created_at.slice(5, 7) + "." + t.created_at.slice(0, 4))}</div>
    <table class="ct-act-tbl">
      <tr><td>Передал</td><td>${esc([t.created_pos, t.created_by].filter(Boolean).join(", "))}</td></tr>
      <tr><td>Получил</td><td>${esc(to)}</td></tr>
      <tr><td>Назначение</td><td>${esc(t.dest_title)}${t.comment ? `. Основание: ${esc(t.comment)}` : ""}</td></tr>
      <tr><td>Время</td><td>${esc(fmtDT(t.created_at))}</td></tr></table>
    <div class="ct-act-sum"><span>Передано наличных денежных средств</span><b>${ctMoney2(t.amount)}</b></div>
    <div class="ct-act-words">${esc(ctWords(t.amount))}</div>
    <p class="ct-act-ok">Денежные средства пересчитаны и получены в полном объёме.</p>
    <div class="ct-act-sign"><div><span>Передал</span><i></i><small>/ ${esc(ctShort(t.created_by))}</small></div><div><span>Получил</span><i></i><small>/ ${esc(ctShort(t.to_name))}</small></div></div>
    <div class="ct-act-foot">Внутренний документ финансового контроля · экземпляр ${copy} — ${copy === 1 ? "передающей стороне" : "получателю"}. Кассовые документы клиники оформляются отдельно.</div>
  </div>`;
}
async function ctPrintAct(t, again) {
  try { t = await api.cash_transfer_printed(t.id, 2); } catch (e) { toast(errText(e), true); }
  $("#printArea").innerHTML = `<div class="ct-acts">${ctActHtml(t, 1)}<div class="ct-cut">линия отреза</div>${ctActHtml(t, 2)}</div>`;
  window.print();
  if (again) ctOpen(t.id);
}

/* ------------------------------------------------------------------ one transfer: the steps, the files, what this employee may do */
async function ctOpen(id) {
  let t;
  try { t = await api.cash_transfer_info(id); } catch (e) { return toast(errText(e), true); }
  ctSeenAdd(t.id);  // opened: its notice is not shown again
  const n = $(".ct-note"); if (n && n.dataset.ct === t.id) n.remove();
  const c = t.can || {}, st = t.status;
  const step = (cls, who, what, at) => `<li class="${cls}"><i></i><div><b>${esc(who)}</b><span>${what}</span>${at ? `<small>${esc(fmtDT(at))}</small>` : ""}</div></li>`;
  const from = [t.created_pos, t.created_by].filter(Boolean).join(" "), to = [t.to_pos, t.to_name].filter(Boolean).join(" ");
  const steps = [step("done", from, `Оформлена передача ${esc(money(t.amount))}`, t.created_at)];
  if (st === "pending") steps.push(step("now", "Денежные средства в процессе передачи", t.external ? "ожидается подтверждение директора с квитанцией инкассатора" : "ожидается подтверждение получателя", ""));
  if (t.rejected_at) steps.push(step(st === "rejected" ? "bad now" : "bad", [t.to_pos, t.rejected_by].filter(Boolean).join(" "), `Не подтвердил получение: «${esc(t.reject_reason)}»`, t.rejected_at));
  if (st === "rejected") steps.push(step("now", "Деньги не в кассе и не у получателя", "пока передача не решена: получатель подтверждает получение, или деньги возвращают в кассу", ""));
  if (t.returned_at && !t.confirmed_at) steps.push(step("back", t.returned_by || "", `Деньги возвращены в кассу: ${esc(t.return_reason || "")}`, t.returned_at));
  if (t.confirmed_at) steps.push(step("done", t.external ? (t.confirmed_by || "") : to, t.external ? "Подтвердил сдачу денег инкассатору" : "Пересчитал и подтвердил получение", t.confirmed_at));
  if (st === "confirmed") steps.push(step("end", "Передача завершена", t.confirm_note ? esc(t.confirm_note) : "изменить её нельзя", ""));
  if (st === "pending" && !t.external) steps.push(step("wait", to, "подтвердит получение под своей учётной записью", ""));
  const box = modal(`<div class="m-h"><h3>Передача № ${esc(t.number)}</h3>${ctPill(t)}<button class="x" data-close>×</button></div>
    <div class="m-b">
      <div class="ct-head"><b>${money(t.amount)}</b><span>${esc(t.kind_title)}: ${esc(t.to_name || "—")}${t.to_note ? ` (${esc(t.to_note)})` : ""} · ${esc(t.dest_title)}</span>${t.comment ? `<small>Основание: ${esc(t.comment)}</small>` : ""}</div>
      ${t.conflict ? `<div class="warn-line bad">${esc(t.conflict)}. Деньги в кассу не вернулись — проверьте кассу и поговорите с сотрудниками.</div>` : ""}
      <ol class="ct-steps">${steps.join("")}</ol>
      <div class="ct-files"><div class="pb-head"><b>Документы</b><span class="grow"></span>${c.attach ? `<button class="btn ghost small" id="ctAtt">Приложить подписанный акт или квитанцию</button>` : ""}</div>
        ${t.files.length ? t.files.map(x => `<button class="linkbtn ct-file" data-file="${esc(x.file_id)}">📎 ${esc(x.title)}</button><small class="muted"> ${esc(fmtDT(x.at))}, ${esc(x.by)}</small>`).join("<br>")
          : `<span class="muted">${t.external ? "Передачу инкассатору директор подтверждает, приложив квитанцию инкассатора или подписанный акт." : "Подписанный акт можно сфотографировать или отсканировать и приложить сюда."}</span>`}</div>
      <details class="ct-log"><summary>Журнал этой передачи (${t.log.length})</summary><table class="tbl compact">${t.log.map(l => `<tr><td class="nowrap">${esc(fmtDT(l.at))}</td><td>${esc(l.action)}</td><td>${esc(l.by || "")}</td><td class="muted">${esc(l.detail || "")}</td></tr>`).join("")}</table></details>
    </div>
    <div class="m-f">${c.print ? `<button class="btn ghost small" id="ctPr" title="Акт приёма-передачи в двух экземплярах">Печать акта</button>` : ""}
      ${c.return ? `<button class="btn ghost small danger" id="ctBack" title="${st === "pending" ? "Деньги не передавались и остались в кассе" : "Получатель вернул деньги в кассу"}">${st === "pending" ? "Отменить передачу" : "Вернуть в кассу"}</button>` : ""}
      <span class="muted"></span>
      ${c.reject ? `<button class="btn ghost" id="ctNo" title="Деньги не получены или сумма не та">${t.external ? "Инкассатор не принял" : "Не получил(а)"}</button>` : ""}
      ${c.confirm ? `<button class="btn" id="ctYes">${t.external ? "Подтвердить сдачу инкассатору" : "Пересчитал(а), получил(а) полностью"}</button>` : ""}
      ${!c.confirm && !c.reject ? `<button class="btn ghost" data-close>Закрыть</button>` : ""}</div>`, {wide: true});
  const on = (sel, fn) => { const b = $(sel, box); if (b) b.onclick = fn; };
  const after = async (p, msg) => { try { const r = await p; toast(msg); closeModal(); ctOpen(r.id); ctRefresh(); } catch (e) { toast(errText(e), true); } };
  on("#ctPr", () => { closeModal(); ctPrintAct(t, true); });
  on("#ctYes", async () => {
    if (!await ask(`Подтвердить получение ${money(t.amount)}?`, {icon: "question", ok: "Подтверждаю",
      text: t.external ? "Квитанция инкассатора приложена. Передача будет завершена — изменить её будет нельзя."
        : "Подтверждайте, только пересчитав деньги: передача будет завершена, изменить её будет нельзя."})) return;
    after(api.cash_transfer_confirm(t.id, ""), "Получение подтверждено — передача завершена");
  });
  on("#ctNo", async () => {
    const v = await askInput("Получение не подтверждено", [{label: "Что не так", placeholder: "например, пересчитал — 145 000 ₽; или деньги не получал"}],
      {ok: "Сообщить", text: "Директор увидит это сразу. Деньги остаются «в процессе передачи», пока их не вернут в кассу или вы не подтвердите получение."});
    if (v) after(api.cash_transfer_reject(t.id, v[0]), "Директор увидит, что получение не подтверждено");
  });
  on("#ctBack", async () => {
    const v = await askInput(st === "pending" ? "Отменить передачу?" : "Вернуть деньги в кассу?", [{label: "Почему", placeholder: st === "pending" ? "например, ошибка в сумме, деньги не передавались" : "например, получатель вернул деньги"}],
      {ok: st === "pending" ? "Отменить передачу" : "Вернуть в кассу", danger: true,
       text: `${money(t.amount)} снова будут в кассе по расчёту смены. Акт № ${t.number} станет недействительным, получатель уже не сможет подтвердить получение.`});
    if (v) after(api.cash_transfer_return(t.id, v[0]), "Деньги снова в кассе по расчёту");
  });
  on("#ctAtt", () => {
    const inp = document.createElement("input"); inp.type = "file"; inp.accept = "application/pdf,image/*";
    inp.onchange = async () => {
      const x = inp.files && inp.files[0]; if (!x) return;
      let data;
      try { data = x.type.startsWith("image/") && typeof shrinkImage === "function" ? await shrinkImage(x, 1800) : null; } catch (e) { data = null; }
      if (!data) data = await new Promise((ok, bad) => { const rd = new FileReader(); rd.onload = () => ok(rd.result); rd.onerror = bad; rd.readAsDataURL(x); });
      const title = t.external ? "Квитанция инкассатора" : "Подписанный акт";
      try { await api.cash_transfer_file_add(t.id, x.name, data, `${title} № ${t.number}`); toast("Документ приложен"); closeModal(); ctOpen(t.id); ctRefresh(); }
      catch (e) { toast(errText(e), true); }
    };
    inp.click();
  });
  $$("[data-file]", box).forEach(b => b.onclick = async () => {
    try { const f = await api.cash_transfer_file_open(t.id, b.dataset.file); if (typeof eqOpenFile === "function") eqOpenFile(f); else saveDataUrl(f.title || "документ", f.url); }
    catch (e) { toast(errText(e), true); }
  });
}
function ctRefresh() {
  if (S.view === "cash" && typeof loadCash === "function") loadCash();
  if (typeof refreshStatus === "function") refreshStatus();
}

/* ------------------------------------------------------------------ the report per recipient for any period */
function ctMonthStart() { const d = new Date(); return iso(new Date(d.getFullYear(), d.getMonth(), 1)); }
async function ctReport(from, to) {
  from = from || ctMonthStart(); to = to || iso(new Date());
  let r;
  try { r = await api.cash_transfer_report(from, to); } catch (e) { return toast(errText(e), true); }
  const T = r.totals;
  const box = modal(`<div class="m-h"><h3>Передачи денег по получателям</h3><button class="x" data-close>×</button></div>
    <div class="m-b"><div class="ct-period"><label class="fl">С<input class="input" type="date" id="crF" value="${from}"></label><label class="fl">По<input class="input" type="date" id="crT" value="${to}"></label>
      <button class="btn ghost small" id="crGo">Показать</button><span class="grow"></span>${r.all ? "" : `<span class="muted">Только ваши передачи</span>`}</div>
    ${r.rows.length ? `<div class="tbl-scroll"><table class="tbl compact ct-rep" id="crTbl"><thead><tr><th>Получатель</th><th class="num">Операций</th><th class="num">Передано</th><th class="num">Получено (подтверждено)</th><th class="num">В процессе</th><th class="num">Не подтверждено</th><th class="num">Возвращено в кассу</th></tr></thead><tbody>${
      r.rows.map((x, i) => `<tr class="ct-rrow" data-i="${i}"><td><b>${esc(x.name)}</b><small class="muted" style="display:block">${esc(x.position || "")}</small></td><td class="num">${x.n}</td><td class="num">${money(x.total)}</td>
        <td class="num">${money(x.confirmed)}</td><td class="num ${x.pending ? "warn-t" : ""}">${money(x.pending)}</td><td class="num ${x.rejected ? "bad-t" : ""}">${money(x.rejected)}</td><td class="num">${money(x.returned)}</td></tr>
        <tr class="ct-items" data-for="${i}" hidden><td colspan="7"><table class="tbl compact">${x.items.map(it => `<tr data-ct="${esc(it.id)}"><td class="nowrap">${esc(fmtDT(it.created_at))}</td><td>№ ${esc(it.number)}</td><td>${esc(it.created_by || "")}</td><td>${esc(it.dest_title)}</td><td class="num">${money(it.amount)}</td><td>${ctPill(it)}</td></tr>`).join("")}</table></td></tr>`).join("")}
      <tr class="ct-total"><td>Итого</td><td class="num">${T.n}</td><td class="num">${money(T.total)}</td><td class="num">${money(T.confirmed)}</td><td class="num">${money(T.pending)}</td><td class="num">${money(T.rejected)}</td><td class="num">${money(T.returned)}</td></tr></tbody></table></div>
      <p class="hint">Щёлкните строку, чтобы увидеть передачи этого получателя. Передачи — не расход клиники: деньги сменили место хранения.</p>`
      : `<div class="empty"><b>За этот период передач нет</b></div>`}</div>
    <div class="m-f">${r.rows.length && can("export") ? `<button class="btn ghost small" id="crX">Excel</button>` : ""}${r.rows.length ? `<button class="btn ghost small" id="crP">Печать</button>` : ""}<span class="muted"></span><button class="btn ghost" data-close>Закрыть</button></div>`, {wide: true});
  $("#crGo", box).onclick = () => { closeModal(); ctReport($("#crF", box).value, $("#crT", box).value); };
  $$(".ct-rrow", box).forEach(tr => tr.onclick = () => { const x = $(`[data-for="${tr.dataset.i}"]`, box); x.hidden = !x.hidden; });
  $$(".ct-items tr[data-ct]", box).forEach(tr => tr.onclick = () => { closeModal(); ctOpen(tr.dataset.ct); });
  const x = $("#crX", box);
  if (x) x.onclick = async () => {
    const rows = [];
    r.rows.forEach(p => p.items.forEach(it => rows.push([p.name, p.position || "", fmtDT(it.created_at), it.number, it.created_by || "", it.dest_title, it.amount, it.status_title])));
    try { const f = await api.export_xlsx(`Передачи денег ${fmtDT(from).slice(0, 10)}–${fmtDT(to).slice(0, 10)}`, ["Получатель", "Должность", "Когда", "№ акта", "Передал", "Куда", "Сумма", "Состояние"], rows); saveDataUrl(f.name, f.url); }
    catch (e) { toast(errText(e), true); }
  };
  const p = $("#crP", box);
  if (p) p.onclick = async () => {
    $("#printArea").innerHTML = `${typeof clinicHead === "function" ? await clinicHead() : ""}<h2>Передачи денег по получателям</h2><div>Период: ${esc(fmtDate(from))} — ${esc(fmtDate(to))}</div>
      <table><tr><th>Получатель</th><th>Операций</th><th>Передано</th><th>Получено</th><th>В процессе</th><th>Не подтверждено</th><th>Возвращено</th></tr>${r.rows.map(x => `<tr><td>${esc(x.name)}</td><td>${x.n}</td><td>${money(x.total)}</td><td>${money(x.confirmed)}</td><td>${money(x.pending)}</td><td>${money(x.rejected)}</td><td>${money(x.returned)}</td></tr>`).join("")}
      <tr><td><b>Итого</b></td><td>${T.n}</td><td><b>${money(T.total)}</b></td><td>${money(T.confirmed)}</td><td>${money(T.pending)}</td><td>${money(T.rejected)}</td><td>${money(T.returned)}</td></tr></table>`;
    window.print();
  };
}

/* ------------------------------------------------------------------ the journal of financial control */
async function ctJournal(from, to) {
  from = from || ctMonthStart(); to = to || iso(new Date());
  let rows;
  try { rows = await api.cash_transfer_journal(from, to); } catch (e) { return toast(errText(e), true); }
  const box = modal(`<div class="m-h"><h3>Журнал финансового контроля: передачи денег</h3><button class="x" data-close>×</button></div>
    <div class="m-b"><div class="ct-period"><label class="fl">С<input class="input" type="date" id="cjF" value="${from}"></label><label class="fl">По<input class="input" type="date" id="cjT" value="${to}"></label>
      <button class="btn ghost small" id="cjGo">Показать</button></div>
    ${rows.length ? `<div class="tbl-scroll"><table class="tbl compact"><thead><tr><th>Когда</th><th>№ акта</th><th>Шаг</th><th>Кто</th><th class="num">Сумма</th><th>Подробности</th></tr></thead><tbody>${
      rows.map(l => `<tr data-ct="${esc(l.transfer_id)}"><td class="nowrap">${esc(fmtDT(l.at))}</td><td class="nowrap">${esc(l.number)}</td><td>${esc(l.action)}</td><td>${esc(l.by || "")}</td><td class="num">${money(l.amount)}</td><td class="muted">${esc(l.detail || "")}</td></tr>`).join("")}</tbody></table></div>
      <p class="hint">Записи журнала не изменяются и не удаляются.</p>` : `<div class="empty"><b>За этот период записей нет</b></div>`}</div>
    <div class="m-f"><span class="muted"></span><button class="btn ghost" data-close>Закрыть</button></div>`, {wide: true});
  $("#cjGo", box).onclick = () => { closeModal(); ctJournal($("#cjF", box).value, $("#cjT", box).value); };
  $$("tr[data-ct]", box).forEach(tr => tr.onclick = () => { closeModal(); ctOpen(tr.dataset.ct); });
}

/* ------------------------------------------------------------------ the notice and the badge of «Касса» (from the status) */
const CT_SEEN = "dd.ct.seen";
function ctSeen() { try { return JSON.parse(localStorage.getItem(CT_SEEN) || "[]"); } catch (e) { return []; } }
function ctSeenAdd(id) {
  const k = id + ":" + ((ME && ME.login) || "");
  try { const s = ctSeen(); if (!s.includes(k)) localStorage.setItem(CT_SEEN, JSON.stringify([...s, k].slice(-200))); } catch (e) { /* private mode */ }
}
function ctStatus(st) {
  const b = $("#cashBadge");
  const n = (st.ct_wait || 0) + (st.ct_back || 0) + (st.ct_open ? Math.max(0, st.ct_open - (st.ct_wait || 0)) : 0);
  if (b) { b.hidden = !n; b.textContent = n || "";
    b.title = [st.ct_wait ? `Ждут вашего подтверждения: ${st.ct_wait}` : "", st.ct_back ? `Получатель не подтвердил вашу передачу: ${st.ct_back}` : "",
               st.ct_open ? `Не подтверждено получателями: ${st.ct_open} на ${money(st.ct_open_sum || 0)}` : ""].filter(Boolean).join(" · "); }
  const mine = (st.ct_mine || []).filter(x => !ctSeen().includes(x.id + ":" + ((ME && ME.login) || "")));
  if (!mine.length || $(".ct-note")) return;
  const t = mine[0];
  const el = document.createElement("div");
  el.className = "ct-note"; el.setAttribute("role", "alert"); el.dataset.ct = t.id;
  el.innerHTML = `<div class="ct-note-h"><b>Передача наличных</b><small>${esc(hm(t.created_at))}</small></div>
    <p>Оформлена передача вам денежных средств</p><div class="ct-note-sum">${money(t.amount)}</div>
    <p class="muted">Передаёт: ${esc([t.created_pos, t.created_by].filter(Boolean).join(", "))} · операция № ${esc(t.number)}${t.dest_title ? ` · ${esc(t.dest_title.toLowerCase())}` : ""}</p>
    <div class="ct-note-f"><button class="btn ghost small" data-later>Позже</button><button class="btn small" data-go>Пересчитать и подтвердить</button></div>`;
  const seen = () => { ctSeenAdd(t.id); el.remove(); };
  $("[data-later]", el).onclick = seen;
  $("[data-go]", el).onclick = () => { seen(); ctOpen(t.id); };
  document.body.appendChild(el);
}
