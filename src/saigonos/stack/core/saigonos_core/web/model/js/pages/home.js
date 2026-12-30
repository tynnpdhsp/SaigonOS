// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { link } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { fromLocal } from "../../../shared/js/utils/format.js";
import { inner } from "../../../shared/js/utils/names.js";
import { numberText } from "../../../shared/js/utils/numbers.js";
import { chartOf, figureTable } from "../components/charts.js";
import { columnsIn, rowTable } from "../components/rowtable.js";
import { chartData } from "../services/chartdata.js";
import { totalOf } from "../services/figures.js";
import { listRows } from "../services/rows.js";
import { sortOf } from "../screens/list.js";
import { measureText } from "../screens/report.js";
import { filteredPath, pathFor } from "../utils/asked.js";
import { filtersOf, limitsOf } from "../utils/filters.js";
import { beforeText, rangeOf } from "../utils/periods.js";
import { compact } from "../utils/scales.js";

const COLUMNS = 4;
const LARGE = 10_000_000;
const NONE = "Chưa có số liệu";

const screenOf = (entity, block) => entity.screens.find((view) => view.name === block.view) ?? null;
const placeOf = (entity, block, limits) => {
  const screen = screenOf(entity, block);
  return screen ? pathFor(entity, { screen }) : filteredPath(entity, limits);
};

function during(entity, { date = "created_at", period }, back) {
  const start = (day) => (entity.kindAt(date) === "datetime" ? fromLocal(`${day}T00:00`) : day);
  const [first, next] = rangeOf(period, undefined, back);
  return [
    [date, "gte", start(first)],
    [date, "lt", start(next)],
  ];
}

function change(now, before, period, textOf) {
  if (before === null || now === null || before === now) {
    return before === now && now !== null ? `Bằng ${beforeText(period)}` : null;
  }
  const more = now > before;
  const rate = before === 0 ? null : Math.round((Math.abs(now - before) / Math.abs(before)) * 100);
  return [icon(more ? "up" : "down"), `${more ? "Tăng" : "Giảm"} ${rate === null ? textOf(Math.abs(now - before)) : `${numberText(rate)}%`} so với ${beforeText(period)}`];
}

// Số từ mười triệu trở lên viết gọn, số đủ hiện khi rê chuột
function shortText(entity, block, value) {
  const unit = block.field && entity.shown(block.field).unit;
  return value !== null && Math.abs(value) >= LARGE ? [compact(value), unit].filter(Boolean).join(" ") : measureText(entity, block, value);
}

async function numberBlock({ entity, signal }, block) {
  const limits = [...limitsOf(entity, block.where), ...(block.period ? [[block.date ?? "created_at", "during", block.period]] : [])];
  const take = [{ take: block.take, field: block.field }];
  const [[now], [before]] = await Promise.all([
    totalOf(entity, { filters: filtersOf(entity, limits), take }, signal),
    block.period ? totalOf(entity, { filters: [...filtersOf(entity, limitsOf(entity, block.where)), ...during(entity, block, 1)], take }, signal) : [null],
  ]);
  const value = block.take === "sum" ? (now ?? 0) : now;
  const note = block.period ? change(value, block.take === "sum" ? (before ?? 0) : before, block.period, (more) => shortText(entity, block, more)) : null;
  return link(placeOf(entity, block, limits), [h("span", { class: "tile-label" }, block.title), h("span", { class: "tile-value", title: measureText(entity, block, value) }, shortText(entity, block, value) ?? NONE), note ? h("span", { class: "tile-note tile-change" }, note) : null], "tile tile-link");
}

async function chartBlock({ model, entity, signal, go }, block) {
  const data = await chartData(model, entity, block, signal);
  if (data.categories.length === 0) {
    return panel(block.title, h("p", { class: "empty" }, `${NONE}.`), { flush: true });
  }
  const text = (value) => measureText(entity, block, value);
  const corner = entity.shown(block.by.field).title;
  const area = h("div", { class: "chart-area" });
  let tabled = false;
  const toggle = h("button", { type: "button", class: "text-button", onclick: flip }, "Xem dạng bảng");
  function draw() {
    area.replaceChildren(tabled ? figureTable(data, corner, text) : chartOf(block.chart, data, { text, go }));
    area.classList.toggle("tabled", tabled);
  }
  function flip() {
    tabled = !tabled;
    toggle.textContent = tabled ? "Xem biểu đồ" : "Xem dạng bảng";
    draw();
  }
  draw();
  return panel(block.title, area, { tools: toggle, flush: true });
}

async function listBlock({ model, entity, signal, go }, block) {
  const screen = screenOf(entity, block);
  const limits = limitsOf(entity, [...(screen?.where ?? []), ...block.where]);
  const { rows, total } = await listRows(model, entity, { filters: filtersOf(entity, limits), sort: screen ? sortOf(screen) : [], size: block.rows }, signal);
  const columns = columnsIn(entity, screen?.columns ?? []).slice(0, COLUMNS);
  const name = inner(entity.title);
  const more = total > rows.length ? link(block.where.length > 0 ? filteredPath(entity, limits) : placeOf(entity, block, limits), `Xem tất cả ${total} ${name}`) : null;
  return panel(block.title, rowTable({ model, entity, rows, columns, empty: `Không có ${name} nào.`, go }), { tools: more, flush: true });
}

function textBlock(block) {
  const lines = h("div", { class: "home-text" }, block.text.split(/\n+/).map((line) => h("p", {}, line)));
  return block.title ? panel(block.title, lines) : h("section", { class: "panel home-note" }, lines);
}

const DRAWN = { number: numberBlock, chart: chartBlock, list: listBlock };

export const blocksFor = (model) =>
  model.home.filter((block) => {
    const known = block.roles.length === 0 || block.roles.some((role) => model.person.roles.has(role));
    return known && (!block.table || model.entity(block.table).can("read"));
  });

export async function homePage({ model, signal, go }) {
  const blocks = blocksFor(model);
  const drawn = await Promise.all(
    blocks.map(async (block) => {
      if (block.kind === "text") {
        return textBlock(block);
      }
      const entity = model.entity(block.table);
      return DRAWN[block.kind]({ model, entity, signal, go }, block).catch((error) => {
        if (error.name === "AbortError") {
          throw error;
        }
        return panel(block.title, notice("error", error.message));
      });
    }),
  );
  // Các số liệu đứng liền nhau nằm chung một hàng, biểu đồ và danh sách xếp hai cột
  const rows = [];
  blocks.forEach((block, index) => {
    const kind = block.kind === "number" ? "tiles" : block.kind === "text" ? "home-wide" : "home-pair";
    if (rows.at(-1)?.kind !== kind || kind === "home-wide") {
      rows.push({ kind, items: [] });
    }
    rows.at(-1).items.push(drawn[index]);
  });
  return { title: model.title, content: rows.map(({ kind, items }) => h("div", { class: kind }, items)) };
}
