"use strict";
/* 3.23 «Касса администратора».
   - The actions of «Касса» are large tiles: a line icon, a bold title and one grey line (the shape of a mock-up the client sent; the
     colors, fonts and radii are the program's own). Each tile keeps the right and the action of the button it replaced.
   - «Оплата лечения»: the administrator takes money for a treatment even before the doctor entered the services (a clinic's voice
     request). Such a payment is tied to the patient's card — the day of the treatment, the doctor, a short comment — and «ждёт
     сверки»: when the doctor makes the invoice, the payment is linked to it (finance.js offers it in the invoice; «Ждут сверки» in
     «Касса» lists all of them). The same window takes a payment by an invoice and an advance.
   - The way of paying is chosen with tiles with icons (here, in the invoice — lounge.js — and in «Аванс» / «Вернуть деньги»). */

const CD_IC = {
  pay: '<svg viewBox="0 0 24 24"><ellipse cx="12" cy="6.5" rx="6.5" ry="2.5"/><path d="M5.5 6.5v4c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5v-4"/><path d="M5.5 10.5v4c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5v-4"/><path d="M5.5 14.5v3c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5v-3"/></svg>',
  adv: '<svg viewBox="0 0 24 24"><path d="M17 7.5V6a2 2 0 0 0-2-2H6.5A2.5 2.5 0 0 0 4 6.5"/><rect x="4" y="7.5" width="16" height="12.5" rx="2.5"/><path d="M20 11.5h-4a2 2 0 0 0 0 4h4"/><path d="M16.2 13.5h.01"/></svg>',
  back: '<svg viewBox="0 0 24 24"><path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H10"/></svg>',
  exp: '<svg viewBox="0 0 24 24"><path d="M6 3.5h12v17l-3-1.8-3 1.8-3-1.8-3 1.8z"/><path d="M9 8h6M9 11.5h6M9 15h3.5"/></svg>',
  give: '<svg viewBox="0 0 24 24"><path d="M4 8h15M15 4l4 4-4 4"/><path d="M20 16H5M9 12l-4 4 4 4"/></svg>',
  in: '<svg viewBox="0 0 24 24"><path d="M12 3.5v10M8 9.5l4 4 4-4"/><path d="M4 14.5v3a2.5 2.5 0 0 0 2.5 2.5h11a2.5 2.5 0 0 0 2.5-2.5v-3"/></svg>',
  out: '<svg viewBox="0 0 24 24"><path d="M12 13.5v-10M8 7.5l4-4 4 4"/><path d="M4 14.5v3a2.5 2.5 0 0 0 2.5 2.5h11a2.5 2.5 0 0 0 2.5-2.5v-3"/></svg>',
  close: '<svg viewBox="0 0 24 24"><rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5M12 14.5v2"/></svg>',
  open: '<svg viewBox="0 0 24 24"><rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 7.6-1.8M12 14.5v2"/></svg>',
  warn: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V13M12 16.3v.01"/></svg>',
  clock: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
};
/* the ways of paying: the same icons wherever the method is chosen */
const CD_METHOD_IC = {
  "Наличные": '<svg viewBox="0 0 24 24"><rect x="3" y="6.5" width="18" height="11" rx="2"/><circle cx="12" cy="12" r="2.6"/><path d="M6.5 9.5v.01M17.5 14.5v.01"/></svg>',
  "Карта": '<svg viewBox="0 0 24 24"><rect x="3" y="5.5" width="18" height="13" rx="2.5"/><path d="M3 10h18M7 14.5h3"/></svg>',
  "СБП": '<svg viewBox="0 0 24 24"><rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><path d="M14 14h2.5v2.5H14zM17.5 17.5H20V20h-2.5zM14 19.5V20M19.5 14H20"/></svg>',
  "Перевод": '<svg viewBox="0 0 24 24"><path d="M4 9.5 12 5l8 4.5"/><path d="M5.5 10.5v6.5M10 10.5v6.5M14 10.5v6.5M18.5 10.5v6.5M4 19.5h16"/></svg>',
  "Безнал (организация)": '<svg viewBox="0 0 24 24"><path d="M5 20.5V5.5a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v15M15 9.5h2a2 2 0 0 1 2 2v9M3.5 20.5h17"/><path d="M8.5 7.5h3M8.5 11h3M8.5 14.5h3"/></svg>',
  "Сертификат": '<svg viewBox="0 0 24 24"><rect x="4" y="9" width="16" height="11" rx="2"/><path d="M3.5 9h17M12 9v11"/><path d="M12 9C10.5 5.5 7 5 7 7.2S12 9 12 9zm0 0c1.5-3.5 5-4 5-1.8S12 9 12 9z"/></svg>',
  "Бонусы": '<svg viewBox="0 0 24 24"><path d="m12 4 2.4 4.9 5.4.8-3.9 3.8.9 5.4-4.8-2.6-4.8 2.6.9-5.4-3.9-3.8 5.4-.8z"/></svg>',
  "Из аванса": CD_IC.adv,
  _: '<svg viewBox="0 0 24 24"><rect x="3" y="6" width="18" height="13" rx="2.5"/><path d="M3 10.5h18M7 15h3"/></svg>',
};
const CD_MONEY = ["Наличные", "Карта", "СБП", "Перевод"];

/** A <select> of ways of paying becomes a row of tiles with icons; the select stays (hidden) and keeps the value, so the code that
 *  reads or listens to it works as before. Returns the row. */
function cdMethodTiles(sel) {
  if (!sel || sel.dataset.tiles) return null;
  sel.dataset.tiles = "1";
  sel.classList.add("pay-sel-hidden");
  const row = document.createElement("div");
  row.className = "cd-mt"; row.setAttribute("role", "radiogroup"); row.setAttribute("aria-label", "Способ оплаты");
  const paint = () => $$("button", row).forEach(b => { const on = b.dataset.m === sel.value; b.classList.toggle("on", on); b.setAttribute("aria-checked", on ? "true" : "false"); });
  row.redraw = () => {
    row.innerHTML = [...sel.options].filter(o => !o.hidden && !o.disabled).map(o => `<button type="button" role="radio" data-m="${esc(o.value)}">${CD_METHOD_IC[o.value] || CD_METHOD_IC._}<span>${esc(o.textContent)}</span></button>`).join("");
    paint();
  };
  row.onclick = e => { const b = e.target.closest("button[data-m]"); if (!b) return; sel.value = b.dataset.m; sel.dispatchEvent(new Event("change", {bubbles: true})); paint(); };
  sel.addEventListener("change", paint);
  sel.after(row);
  row.redraw();
  return row;
}

/* ------------------------------------------------------------------ «Касса»: the tiles */
/* 3.23.1: the common action tile (tiles.js), colored by what the money does — none of them filled */
const CD_TONE = {pay: "in", adv: "in", in: "in", back: "out", exp: "out", out: "out", give: "move", close: "doc", open: "doc"};
const cdTile = (k, ic, title, sub) => actTile({icon: ic, title, sub, tone: CD_TONE[k], data: {cd: k}});

/** The tiles of «Касса». `r` is the answer of api.cash_shift() (the shift and the reasons of «Внести» / «Изъять»); without it the
 *  tiles that need the shift are fetched here when the rights allow. */
async function cashTiles(host, r) {
  if (!host) return;
  if (r === undefined && canAny("cash_report", "payments")) r = await api.cash_shift().catch(() => null);
  const sh = r && r.shift, pay = can("payments");
  const today = (($("#cashDay") && $("#cashDay").value) || iso(new Date())) === iso(new Date());
  const t = [];
  if (pay) t.push(cdTile("pay", CD_IC.pay, "Оплата лечения", "Принять оплату от пациента"),
                  cdTile("adv", CD_IC.adv, "Внесение аванса", "Принять предоплату"),
                  cdTile("back", CD_IC.back, "Возврат средств", "Вернуть аванс пациенту"));
  if (canAny("expenses_day", "accounting") && today && $("#dxHost")) t.push(cdTile("exp", CD_IC.exp, "Дневные расходы", "Записать расход за день"));
  if (can("cash_transfer") && (sh || !r)) t.push(cdTile("give", CD_IC.give, "Передача денег", "Директору, инкассатору — по акту"));
  if (pay && sh) t.push(cdTile("in", CD_IC.in, "Внести в кассу", "Размен, пополнение кассы"),
                        cdTile("out", CD_IC.out, "Изъять из кассы", "Расход из кассы, размен"),
                        cdTile("close", CD_IC.close, "Закрытие смены", "Пересчёт и остаток кассы"));
  if (pay && r && !sh) t.push(cdTile("open", CD_IC.open, "Открытие смены", "Наличные на начало дня"));
  host.innerHTML = t.length ? actTiles(t, "Действия кассы") : "";
  const act = {
    pay: () => cdPay({}),
    adv: () => cdPay({purpose: "adv"}),
    back: () => cdRefund(),
    exp: () => { const x = $("#dxSum"); if (!x) return; x.scrollIntoView({block: "center", behavior: "smooth"}); setTimeout(() => x.focus({preventScroll: true}), 250); },
    give: () => typeof ctForm === "function" && ctForm(),  // 3.22: «Передача денежных средств» (cash-transfer.js)
    in: () => cashMove("in", r, sh),
    out: () => cashMove("out", r, sh),
    close: () => closeShift(sh),
    open: async () => {
      const v = await askInput("Открыть смену", [{label: "Наличных в кассе сейчас, ₽", type: "number", value: String(r.last_left || 0)}], {ok: "Открыть"});
      if (!v) return;
      try { await api.cash_shift_open({open_cash: v[0]}); toast("Смена открыта"); loadCash(); } catch (e) { toast(errText(e), true); }
    },
  };
  $$("[data-cd]", host).forEach(b => b.onclick = () => act[b.dataset.cd] && act[b.dataset.cd]());
}

/* ------------------------------------------------------------------ «Ждут сверки» */
async function cdPending(host) {
  if (!host || !canAny("payments", "cash_report", "billing", "accounting")) return;
  let rows;
  try { rows = await api.treatment_pending(); } catch (e) { host.innerHTML = ""; return; }
  if (!rows.length) { host.innerHTML = ""; return; }
  const sum = rows.reduce((a, x) => a + (+x.amount || 0), 0);
  host.innerHTML = `<div class="pbody cd-wait"><div class="pb-head"><b>${CD_IC.clock}Ждут сверки</b>
      <span class="muted">оплаты лечения, по которым врач ещё не внёс услуги: ${rows.length} на ${money(sum)}</span></div>
    <div class="tbl-scroll"><table class="tbl compact"><thead><tr><th>Лечение</th><th>Пациент</th><th>Врач</th><th>Способ</th><th class="num">Сумма</th><th>Счёт</th><th></th></tr></thead><tbody>${
      rows.map(x => `<tr data-pid="${esc(x.patient_id)}"><td class="nowrap">${fmtDate(x.treated_on || x.created_at)}${x.days > 2 ? ` <span class="pill st-cancel" title="Давно ждёт сверки">${x.days} дн.</span>` : ""}</td>
        <td class="lnk">${esc(x.patient_name || "—")}${x.comment ? `<small class="muted" style="display:block">${esc(x.comment)}</small>` : ""}</td>
        <td>${esc(x.doctor_name || "—")}</td><td>${esc(x.method)}</td><td class="num nowrap"><b>${money(x.amount)}</b></td>
        <td>${x.invoices.length ? `<button class="linkbtn" data-tpinv="${esc(x.match || x.invoices[0].id)}">${x.match ? "есть счёт — привязать" : `счетов: ${x.invoices.length} — выбрать`}</button>` : '<span class="muted">услуги не внесены</span>'}</td>
        <td class="row-acts">${can("payments") ? `<button class="linkbtn" data-tpadv="${esc(x.id)}" title="Деньги были не за лечение — сделать их авансом пациента">в аванс</button>` : ""}</td></tr>`).join("")}</tbody></table></div></div>`;
  $$("tr[data-pid]", host).forEach(tr => tr.onclick = e => { if (!e.target.closest("button")) openPatient(tr.dataset.pid, "cash", "payments"); });
  $$("[data-tpinv]", host).forEach(b => b.onclick = () => openInvoice({patient_id: b.closest("tr").dataset.pid, id: b.dataset.tpinv, after: () => loadCash()}));
  $$("[data-tpadv]", host).forEach(b => b.onclick = async () => {
    const x = rows.find(y => y.id === b.dataset.tpadv);
    if (!await ask("Сделать оплату авансом?", {ok: "В аванс", text: `${money(x.amount)} от ${fmtDate(x.treated_on || x.created_at)} — ${x.patient_name || ""}. Деньги останутся у пациента авансом: ими можно оплатить счёт или вернуть их.`})) return;
    try { await api.treatment_to_advance(x.id); toast("Оплата стала авансом пациента"); loadCash(); } catch (e) { toast(errText(e), true); }
  });
}

/* ------------------------------------------------------------------ «Возврат средств»: the patient first */
function cdPatientAsk(title, then) {
  const box = modal(`<div class="m-h"><h3>${esc(title)}</h3><button class="x" data-close>×</button></div>
    <div class="m-b"><label class="fl">Пациент<div class="pat-pick"><input class="input" id="cdQ1" placeholder="ФИО или телефон" autocomplete="off" autofocus><div class="pp-list" id="cdR1"></div></div></label>
      <div class="auth-err" id="cdE1"></div></div>
    <div class="m-f"><span class="muted"></span><button class="btn ghost" data-close>Отмена</button></div>`);
  patPick(box, "#cdQ1", "#cdR1", p => { if (p) then(p, box); });
}
function cdRefund() {
  cdPatientAsk("Возврат средств", async (p, box) => {
    try {
      const m = await api.money_patient(p.id);
      if (!(m.deposit > 0.009)) { $("#cdE1", box).textContent = "У пациента нет аванса или переплаты — возвращать нечего."; return; }
      openRefund(p, {max: m.deposit, after: () => loadCash()});
    } catch (e) { $("#cdE1", box).textContent = errText(e); }
  });
}

/* ------------------------------------------------------------------ the window «Оплата лечения» */
async function cdPay(o = {}) {
  const st = {pid: "", ctx: null, purpose: o.purpose === "adv" ? "adv" : "", method: "Наличные"};
  const box = modal(`<div class="m-h"><h3>${o.purpose === "adv" ? "Внесение аванса" : "Оплата лечения"}</h3><button class="x" data-close>×</button></div>
    <div class="m-b cd-pay">
      <div class="cd-col">
        <label class="fl">Пациент<div class="pat-pick"><input class="input" id="cdQ" placeholder="ФИО или телефон" autocomplete="off" autofocus><div class="pp-list" id="cdR"></div></div></label>
        <div class="cd-visit" id="cdVisit" hidden></div>
        <div class="fl" id="cdPurpL" hidden><span>Назначение платежа</span><div class="cd-purp" id="cdPurp" role="radiogroup" aria-label="Назначение платежа"></div></div>
        <div class="grid2" id="cdTreat" hidden><label class="fl">Врач<select class="input" id="cdDoc"></select></label>
          <label class="fl">Дата лечения<input class="input" id="cdDay" type="date" max="${iso(new Date())}" value="${iso(new Date())}"></label></div>
        <label class="fl">Сумма оплаты, ₽<input class="input cd-amount" id="cdA" type="number" min="1" step="0.01" inputmode="decimal" placeholder="0"></label>
        <div class="fl"><span>Способ оплаты</span><select class="input" id="cdM">${CD_MONEY.map(m => `<option>${m}</option>`).join("")}</select></div>
        <label class="fl">Комментарий<textarea class="input" id="cdC" rows="2" maxlength="200" placeholder="Например: лечение 36 зуба, услуги врач внесёт позже"></textarea><small class="cd-cnt" id="cdCn">0 / 200</small></label>
        ${typeof finFiscalBox === "function" ? finFiscalBox() : ""}
        <div class="auth-err" id="cdErr"></div>
      </div>
      <div class="cd-col cd-side" id="cdSide"><div class="cd-empty">${CD_IC.pay}<span>Выберите пациента — здесь появятся его счета, аванс и история оплат</span></div></div>
    </div>
    <div class="m-f cd-foot"><div class="cd-total"><span>${CD_IC.adv}</span><div><small>Принято от пациента</small><b id="cdSum">0 ₽</b></div></div><span class="muted"></span>
      <button class="btn ghost" data-close>Отмена</button><button class="btn" id="cdOk">Принять оплату</button></div>`, {wide: true});
  box.classList.add("cd-modal");
  const sel = $("#cdM", box), mt = cdMethodTiles(sel), amt = $("#cdA", box), err = t => { $("#cdErr", box).textContent = t || ""; };
  const sum = () => { $("#cdSum", box).textContent = money(+amt.value || 0); };
  amt.oninput = sum;
  $("#cdC", box).oninput = e => { $("#cdCn", box).textContent = `${e.target.value.length} / 200`; };
  const methods = () => {  // «Из аванса» only for an invoice, and only when the patient has an advance
    const inv = st.purpose.startsWith("inv:"), dep = st.ctx && st.ctx.deposit > 0.009;
    const want = [...CD_MONEY, ...(inv && dep ? ["Из аванса"] : [])];
    const cur = want.includes(sel.value) ? sel.value : "Наличные";
    sel.innerHTML = want.map(m => `<option ${m === cur ? "selected" : ""}>${m}</option>`).join("");
    mt.redraw();
  };
  const purpose = k => {
    st.purpose = k;
    $$("#cdPurp .cd-pc", box).forEach(c => { const on = c.dataset.k === k; c.classList.toggle("on", on); c.querySelector("input").checked = on; });
    $("#cdTreat", box).hidden = k !== "treat";
    const inv = k.startsWith("inv:") && st.ctx.invoices.find(i => "inv:" + i.id === k);
    if (inv) amt.value = Math.round(inv.due * 100) / 100;
    else if (!amt.value || st.autoAmt) amt.value = "";
    st.autoAmt = !!inv;
    $("#cdOk", box).textContent = k === "adv" ? "Принять аванс" : k === "treat" ? "Принять оплату" : "Оплатить счёт";
    methods(); sum();
  };
  const draw = () => {
    const c = st.ctx, today = iso(new Date());
    // the visit of the last days: the doctor and the day of the treatment come from it
    const vs = c.visits, v0 = vs.find(v => (v.start || "").slice(0, 10) === today);  // an earlier visit is chosen by hand
    $("#cdVisit", box).hidden = !vs.length;
    $("#cdVisit", box).innerHTML = vs.length ? `<label class="cd-vsel">${CD_IC.clock}<select class="input sm" id="cdV" aria-label="Приём">${vs.map(v => `<option value="${esc(v.id)}" ${v === v0 ? "selected" : ""}>Приём: ${fmtDate(v.start)}, ${hm(v.start)} · ${esc(v.doctor_name || "врач не указан")}${v.status ? " · " + esc(v.status) : ""}</option>`).join("")}<option value="" ${v0 ? "" : "selected"}>Без записи на приём</option></select></label>` : "";
    $("#cdDoc", box).innerHTML = `<option value="">— не указан —</option>` + c.doctors.map(d => `<option value="${esc(d.id)}">${esc(d.name)}</option>`).join("");
    const setVisit = id => { const v = vs.find(x => x.id === id);
      $("#cdDoc", box).value = v ? v.doctor_id || "" : ""; $("#cdDay", box).value = v ? (v.start || today).slice(0, 10) : today; };
    if (v0) setVisit(v0.id);
    const vsel = $("#cdV", box); if (vsel) vsel.onchange = () => setVisit(vsel.value);
    // what the money is for
    const cards = [];
    if (o.purpose !== "adv") {
      cards.push(`<label class="cd-pc" data-k="treat"><input type="radio" name="cdP"><span><b>Оплата лечения</b><small>Врач ещё не внёс услуги — оплата ждёт сверки</small></span></label>`);
      c.invoices.slice(0, 4).forEach(i => cards.push(`<label class="cd-pc" data-k="inv:${esc(i.id)}"><input type="radio" name="cdP"><span><b>Оплата по счёту от ${fmtDate(i.created_at)}</b><small>${esc(i.doctor_name || "врач не указан")} · осталось ${money(i.due)}</small></span></label>`));
    }
    cards.push(`<label class="cd-pc" data-k="adv"><input type="radio" name="cdP"><span><b>Аванс за будущее лечение</b><small>Предоплата: потом счёт оплачивается из аванса</small></span></label>`);
    $("#cdPurp", box).innerHTML = cards.join("");
    $("#cdPurpL", box).hidden = false;
    $$("#cdPurp .cd-pc", box).forEach(cd => cd.onclick = e => { e.preventDefault(); purpose(cd.dataset.k); });
    // the right side: the charges, the balance, the history
    const wait = c.pending.reduce((a, x) => a + x.amount, 0);
    const hl = x => x.kind === "refund" ? "Возврат" : x.kind === "treatment" ? (x.invoice_id ? "Лечение" : "Лечение, ждёт сверки") : x.invoice_id ? "Оплата счёта" : "Аванс";
    $("#cdSide", box).innerHTML = `<section class="cd-box"><h4>Начисления по лечению</h4>${c.invoices.length
        ? c.invoices.map(i => `<button type="button" class="cd-inv" data-k="inv:${esc(i.id)}"><span>Счёт от ${fmtDate(i.created_at)}<small>${esc(i.doctor_name || "врач не указан")}</small></span><b>${money(i.due)}</b></button>`).join("")
        : `<div class="cd-note">${CD_IC.warn}<div><b>Стоимость врачом ещё не внесена</b><span>Оплата будет ждать сверки: когда врач внесёт услуги, её привяжут к счёту.</span></div></div>`}</section>
      <section class="cd-box"><h4>Баланс пациента</h4><dl class="cd-bal"><dt>${CD_IC.adv}Аванс на счёте</dt><dd class="${c.deposit > 0 ? "ok-t" : ""}">${money(c.deposit)}</dd>
        <dt>${CD_IC.warn}Задолженность</dt><dd class="${c.debt > 0 ? "bad-t" : ""}">${money(c.debt)}</dd>
        ${wait ? `<dt>${CD_IC.clock}Ждёт сверки</dt><dd>${money(wait)}</dd>` : ""}</dl></section>
      <section class="cd-box"><h4>История оплат пациента</h4>${c.history.length ? `<ul class="cd-hist">${c.history.map(x => `<li><span>${fmtDate(x.created_at)} — ${hl(x)}<small>${esc(x.method || "")}</small></span><b class="${x.amount < 0 ? "bad-t" : ""}">${money(x.amount)}</b></li>`).join("")}</ul>` : '<div class="muted">Оплат ещё не было</div>'}</section>`;
    $$("#cdSide .cd-inv", box).forEach(b => b.onclick = () => purpose(b.dataset.k));
    const todays = c.invoices.find(i => (i.created_at || "").slice(0, 10) === today);
    purpose(o.purpose === "adv" ? "adv" : todays ? "inv:" + todays.id : "treat");
  };
  const load = async p => {
    st.pid = p ? p.id : ""; st.ctx = null;
    if (!p) { $("#cdPurpL", box).hidden = $("#cdTreat", box).hidden = $("#cdVisit", box).hidden = true; return; }
    try { st.ctx = await api.pay_context(p.id); draw(); err(""); } catch (e) { err(errText(e)); }
  };
  patPick(box, "#cdQ", "#cdR", load);
  if (o.patient) { $("#cdQ", box).value = o.patient.name; load(o.patient); }
  const rid = reqId(), ok = $("#cdOk", box);
  ok.onclick = () => busy(ok, async () => {
    err("");
    if (!st.pid || !st.ctx) return err("Выберите пациента из списка");
    const amount = Math.round((+amt.value || 0) * 100) / 100;
    if (!(amount > 0)) { amt.focus(); return err("Укажите сумму оплаты"); }
    const rc = $("#fxRcpt", box), receipt = rc ? rc.checked : false, comment = $("#cdC", box).value.trim(), method = sel.value;
    try {
      let r, text;
      if (st.purpose === "treat") {
        r = await api.treatment_pay({patient_id: st.pid, amount, method, doctor_id: $("#cdDoc", box).value, visit_id: ($("#cdV", box) || {}).value || "",
          treated_on: $("#cdDay", box).value, comment, receipt, request_id: rid});
        text = "Оплата принята — ждёт сверки с услугами врача";
      } else if (st.purpose === "adv") {
        r = await api.add_payment({patient_id: st.pid, amount, method, comment: ("аванс " + comment).trim(), receipt, request_id: rid});
        if (!r.ok) return err(r.message);
        text = "Аванс принят";
      } else {
        const iid = st.purpose.slice(4);
        if (method === "Из аванса") r = await api.deposit_use(iid, amount, receipt);
        else { r = await api.add_payment({invoice_id: iid, amount, method, comment, receipt, request_id: rid}); if (!r.ok) return err(r.message); }
        text = "Оплата по счёту принята";
      }
      closeModal(); receiptToast(r.receipt, text);
      if (S.view === "cash") loadCash(); else afterChange();
    } catch (e) { err(errText(e)); }
  });
}
