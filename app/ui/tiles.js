"use strict";
/* 3.23.1 One look for the action tiles of «Склад → Главная», «Касса» and «Оборудование → Обзор» (styles-tiles.css).
   The screens had drifted apart: tinted tiles in «Склад», flat ones with a red icon in «Касса». The clinic chose one calm card
   (white, graphite in the dark) where only the square under the icon is colored, by what the action does with money or things:
     "in"   — comes in: a delivery, a payment, an advance, cash put in, new equipment (green);
     "out"  — goes out: used in treatment, a refund, the day's expenses, cash taken out, a repair (red);
     "move" — moves or is checked: to a room, handed over by an act, labels, a count (blue);
     "doc"  — a request, the shift, the service plan (amber).
   No tile is filled: none of them is louder than the others.
   3.24: the cards of «Настройки → Обзор» are the same tiles in a row («status»: the icon on the left, the title and the state under
   it); there the square says the state — "in" works, "out" needs attention, "move" something to do, "off" (grey) not used. */

const ACT_TONES = ["in", "out", "move", "doc", "off"];

/** One action tile: a line icon in a colored square, a title and (in the large tiles) one grey line.
 *  `data` — the attributes the screen finds its tiles by (e.g. {cd: "pay"} → data-cd="pay"). */
function actTile({icon, title, sub = "", tone = "doc", data = {}, disabled = false, hint = ""}) {
  const attrs = Object.entries(data).map(([k, v]) => ` data-${k}="${esc(v)}"`).join("");
  const t = ACT_TONES.includes(tone) ? tone : "doc";
  return `<button type="button" class="act-tile tone-${t}"${attrs}${disabled ? ` disabled title="${esc(hint || "Нет прав — обратитесь к директору")}"` : ""}>`
    + `<i aria-hidden="true">${icon}</i><b>${title}</b>${sub ? `<small>${sub}</small>` : ""}</button>`;
}

/** The row of tiles: four in a row (two on a narrow window); `compact` — small tiles with the icon on the left, for a card;
 *  "status" — the cards of a state (3.24, «Настройки → Обзор»): the icon on the left, the title and one line of the state. */
function actTiles(tiles, label, compact) {
  const cls = compact === "status" ? " status" : compact ? " compact" : "";
  return `<div class="act-tiles${cls}" role="group" aria-label="${esc(label)}">${tiles.join("")}</div>`;
}
