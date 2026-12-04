"use strict";
/* 3.27 «Задачи» (the design «В»): the bell at the top shows how many tasks this employee has open; it opens one window —
   «Мне» on the left (cards with «Сделано»), and for those with the right «Задачи сотрудникам: ставить» a quick form
   «Поставить задачу» and the table «Поставленные мной» (status pills, «Отменить») on the right. The tasks travel to the phones
   too (app/staff_tasks.py). */
const TK_CHECK = '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
const TK_MON = ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"];
const tkDueCls = s => ({late: "late", today: "today", tomorrow: "soon", later: "soon"}[s] || "none");
const tkNb = s => esc(s).replace(/ (?=\d)|(?<=\d) /g, "&nbsp;");  // «до&nbsp;12:00», «8&nbsp;декабря»: a number keeps its word
const tkShort = n => { const w = String(n || "").trim().split(/\s+/); return w.length > 1 ? `${w[0]} ${w.slice(1, 3).map(x => x[0] + ".").join(" ")}` : String(n || ""); };  // «Фамилия И.&nbsp;О.»
const tkFrom = t => [tkShort(t.created_name), String(t.created_pos || "").toLowerCase()].filter(Boolean).join(", ");

function tasksStatus(st) {
  const b = $("#tbTasks"), n = st.tasks_mine || 0;
  if (!b) return;
  b.hidden = !(ME && ME.login);
  b.classList.toggle("on", n > 0);
  b.title = n ? `Мои задачи: ${n} ${n % 10 === 1 && n % 100 !== 11 ? "открыта" : "открыто"}` : "Мои задачи";
  const i = $("#tasksBadge");
  i.hidden = !n; i.textContent = n > 99 ? "99+" : n || "";
}

function tkCard(t) {
  return `<div class="tk-card"><b>${esc(t.title)}</b><div class="tk-meta">${esc(tkFrom(t))}</div>
    ${t.details ? `<p class="tk-det">${esc(t.details)}</p>` : ""}
    <div class="tk-r"><span class="tk-due ${tkDueCls(t.state)}">${tkNb(t.due_label)}</span><span class="tk-grow"></span>
      <button class="tk-done" data-done="${esc(t.id)}">${TK_CHECK}Сделано</button></div></div>`;
}

function tkPill(t) {
  if (t.status === "done") {
    const d = String(t.done_at || "");
    return `<span class="tk-st done">сделано${d.length >= 10 ? "&nbsp;" + Number(d.slice(8, 10)) + "&nbsp;" + TK_MON[Number(d.slice(5, 7)) - 1] : ""}</span>`;
  }
  if (t.status === "cancelled") return '<span class="tk-st cancelled">отменена</span>';
  return t.state === "late" ? '<span class="tk-st late">просрочено</span>' : '<span class="tk-st open">в&nbsp;работе</span>';
}

async function openTasks() {
  let d;
  try { d = await api.tasks(); } catch (e) { toast(errText(e), true); return; }
  const mine = d.mine || [], set = d.set || [];
  const ppl = (d.people || []).filter(p => p.login !== d.login);
  const left = `<div class="tk-mine"><h4>Мне · ${mine.length}</h4>${mine.map(tkCard).join("")
    || '<div class="tk-empty"><b>Задач нет</b><span>Когда вам поставят задачу, она появится здесь и в вашем телефоне.</span></div>'}</div>`;
  const right = d.can_assign ? `<div class="tk-side"><h4>Поставить задачу</h4>
    <form class="tk-quick" id="tkForm" autocomplete="off">
      <input class="input" id="tkTitle" maxlength="200" placeholder="Что сделать" aria-label="Что сделать">
      <select class="input" id="tkWho" aria-label="Кому"><option value="">Кому…</option>${ppl.map(p =>
        `<option value="${esc(p.login)}">${esc(p.name)}${p.role_title ? " — " + esc(p.role_title) : ""}</option>`).join("")}</select>
      <button class="btn" id="tkAdd" type="submit">Поставить</button>
      <div class="tk-when"><span>Срок</span><input class="input" id="tkDate" type="date" aria-label="Срок: дата"><input class="input" id="tkTime" type="time" aria-label="Срок: время">
        <input class="input tk-dt" id="tkDetails" maxlength="1000" placeholder="Подробности — необязательно" aria-label="Подробности"></div>
    </form>
    <p class="tk-note">Не пишите данные пациентов — задача уходит в телефон сотрудника.</p>
    <h4>Поставленные мной · ${set.length}</h4>
    ${set.length ? `<table class="tk-tbl"><tbody>${set.map(t => `<tr><td><b>${esc(t.title)}</b><small>${esc(tkShort(t.assignee_name || t.assignee))}</small></td>
      <td class="tk-when2"><small>${tkNb(t.due_label)}</small></td><td>${tkPill(t)}</td>
      <td>${t.status === "open" ? `<button class="tk-x" data-cancel="${esc(t.id)}">Отменить</button>` : ""}</td></tr>`).join("")}</tbody></table>`
      : '<p class="muted tk-none">Вы ещё не ставили задач.</p>'}</div>` : "";
  const box = modal(`<div class="m-h"><h3>Задачи</h3><button class="x" data-close>×</button></div>
    <div class="tk-cols${d.can_assign ? "" : " one"}">${left}${right}</div>`, {wide: true});
  box.classList.add("tk-win");
  box.classList.toggle("solo", !d.can_assign);
  const again = async () => { await openTasks(); refreshStatus(); };
  box.querySelectorAll("[data-done]").forEach(b => b.onclick = () => busy(b, async () => {
    await api.task_done(b.dataset.done); toast("Отмечено: сделано"); await again();
  }));
  box.querySelectorAll("[data-cancel]").forEach(b => b.onclick = async () => {
    const t = set.find(x => x.id === b.dataset.cancel);
    if (!(await ask("Отменить задачу?", {icon: "warn", ok: "Отменить задачу", cancel: "Не отменять", text: t ? `«${t.title}» — ${t.assignee_name}` : ""}))) return;
    await busy(b, async () => { await api.task_cancel(b.dataset.cancel); toast("Задача отменена"); await again(); });
  });
  const f = $("#tkForm", box);
  if (f) f.onsubmit = e => {
    e.preventDefault();
    const title = $("#tkTitle", box).value.trim(), who = $("#tkWho", box).value, date = $("#tkDate", box).value, tm = $("#tkTime", box).value;
    if (!title) { toast("Напишите, что сделать", true); $("#tkTitle", box).focus(); return; }
    if (!who) { toast("Выберите, кому поставить задачу", true); $("#tkWho", box).focus(); return; }
    if (tm && !date) { toast("Укажите дату срока — время без даты не сохранится", true); $("#tkDate", box).focus(); return; }
    busy($("#tkAdd", box), async () => {
      const t = await api.task_add({title, assignee: who, due: date ? date + (tm ? " " + tm : "") : "", details: $("#tkDetails", box).value.trim(), request_id: reqId()});
      toast(`Задача поставлена: ${t.assignee_name}`);
      box._dirty = false;
      await again();
    });
  };
}

document.addEventListener("DOMContentLoaded", () => { const b = $("#tbTasks"); if (b) b.onclick = openTasks; });
if (document.readyState !== "loading") { const b = $("#tbTasks"); if (b) b.onclick = openTasks; }
