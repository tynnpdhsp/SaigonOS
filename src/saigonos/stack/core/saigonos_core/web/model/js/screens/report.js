// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { labeled, selectInput } from "../../../shared/js/components/labeled.js";
import { button, link } from "../../../shared/js/components/link.js";
import { panel } from "../../../shared/js/components/panel.js";
import { saveSheet } from "../../../shared/js/sheets/files.js";
import { fromLocal } from "../../../shared/js/utils/format.js";
import { inner, paired } from "../../../shared/js/utils/names.js";
import { filterBar } from "../components/filterbar.js";
import { control } from "../components/fields.js";
import { grouped, totalOf } from "../services/figures.js";
import { filteredPath } from "../utils/asked.js";
import { crossed, isAdded, keysAlong } from "../utils/cross.js";
import { limitsOf } from "../utils/filters.js";
import { limitsFor } from "../utils/groups.js";
import { dayAt, dayNumber, today } from "../utils/moments.js";
import { PERIODS } from "../utils/periods.js";
import { valueText } from "../utils/values.js";

const PERIOD = "khoang";
const EVER = { value: "", title: "Mọi thời gian" };
const CUSTOM = { value: "tu-chon", title: "Tự chọn" };
const TAKES = { count: "Số dòng", sum: "Tổng", avg: "Trung bình", min: "Nhỏ nhất", max: "Lớn nhất" };

export const measureTitle = (entity, { take, field }) => (take === "count" ? TAKES.count : `${TAKES[take]} ${inner(entity.shown(field).title)}`);

export function measureText(entity, { take, field }, value) {
  if (value === null) {
    return null;
  }
  if (take === "count") {
    return valueText({ type: "integer" }, value);
  }
  const source = entity.shown(field);
  const digits = 10 ** (source.decimals ?? (source.type === "integer" ? 1 : 2));
  return valueText(source, take === "avg" ? Math.round(value * digits) / digits : value);
}

export async function reportScreen(context) {
  const { model, entity, screen, asked, words, filters, open, signal } = context;
  const dated = screen.date ?? "created_at";
  const moment = entity.kindAt(dated) === "datetime";
  const during = asked.limits.find(([name, op]) => name === dated && op === "during");
  const start = (day) => (moment ? fromLocal(`${day}T00:00`) : day);
  const range = [...(asked.from ? [[dated, "gte", start(asked.from)]] : []), ...(asked.to ? [[dated, "lt", start(dayAt(dayNumber(asked.to) + 1))]] : [])];
  const limits = [...filters, ...range];
  const part = { take: screen.take, field: screen.field };
  const ask = (by) => grouped(model, entity, { words, filters: limits, by, take: [part] }, signal);
  const sides = [screen.by, screen.split].filter(Boolean);
  const alone = isAdded(screen.take);
  const byKey = ({ groups }) => new Map(groups.map(({ keys, values }) => [keys[0], values[0]]));
  const [bar, { groups, names }, rowSums, columnSums, whole] = await Promise.all([
    filterBar(context),
    ask(sides),
    alone || !screen.split ? null : ask([screen.by]).then(byKey),
    alone || !screen.split ? null : ask([screen.split]).then(byKey),
    alone ? null : totalOf(entity, { words, filters: limits, take: [part] }, signal),
  ]);
  const known = groups.filter(({ values }) => values[0] !== null);
  const rows = keysAlong(entity, screen.by, known.map(({ keys }) => keys[0]), names[0]);
  const columns = screen.split ? keysAlong(entity, screen.split, known.map(({ keys }) => keys[1]), names[1]) : null;
  const table = crossed({ groups, rows, columns, take: screen.take, sums: { rows: rowSums, columns: columnSums, whole: whole?.[0] ?? null } });
  const text = (value) => measureText(entity, part, value);

  // Bấm vào một số thì mở đúng các dòng tạo ra số đó
  const fixed = [...limitsOf(entity, screen.where), ...asked.limits, ...range];
  const cell = (value, row, column) => {
    if (value === null) {
      return h("td", { class: "number figure" }, "");
    }
    const own = [...(row === undefined ? [] : limitsFor(entity, screen.by, row)), ...(column === undefined ? [] : limitsFor(entity, screen.split, column))];
    return h("td", { class: "number figure" }, link(filteredPath(entity, [...fixed, ...own]), text(value)));
  };

  function choosePeriod(value) {
    const others = asked.limits.filter((limit) => limit !== during);
    if (value === CUSTOM.value) {
      const month = today().slice(0, 8);
      open({ limits: others, from: `${month}01`, to: null });
    } else {
      open({ limits: value ? [...others, [dated, "during", value]] : others, from: null, to: null });
    }
  }

  const custom = asked.from !== null || asked.to !== null;
  const box = (name, title, value) => {
    const input = control(entity, { name, title, type: "date", show_when: [] }, value, { prefix: "bao-cao" });
    input.node.addEventListener("change", () => {
      const found = input.read();
      if (found.ok) {
        open({ [name]: found.value });
      }
    });
    return input.node;
  };
  const chooser = h(
    "div",
    { class: "fields report-range" },
    labeled(PERIOD, `Thời gian theo ${inner(entity.shown(dated).title)}`, selectInput(PERIOD, custom ? CUSTOM.value : (during?.[2] ?? ""), [EVER, ...PERIODS, CUSTOM], choosePeriod)),
    custom ? [box("from", "Từ ngày", asked.from), box("to", "Đến ngày", asked.to)] : null,
  );
  const measure = measureTitle(entity, screen);
  const corner = entity.shown(screen.by.field).title;

  function exportAll() {
    const type = { kind: "number", width: 16 };
    const titles = columns ? [...columns.map(({ title }) => title), "Tổng"] : [measure];
    const sheet = [{ title: corner, kind: "text", width: 28 }, ...titles.map((title) => ({ title, ...type }))];
    const lines = rows.map((row, index) => [row.title, ...table.body[index], ...(columns ? [table.across[index]] : [])]);
    return saveSheet(screen.title, sheet, [...lines, ["Tổng", ...(columns ? table.down : []), table.whole]]);
  }

  const headers = columns ? [...columns.map(({ title }) => h("th", { scope: "col", class: "figure" }, title)), h("th", { scope: "col", class: "figure" }, "Tổng")] : [h("th", { scope: "col", class: "figure" }, measure)];
  const line = (row, index) => h("tr", {}, h("th", { scope: "row" }, paired(row.title)), columns ? columns.map((column, place) => cell(table.body[index][place], row.key, column.key)) : cell(table.body[index][0], row.key), columns ? cell(table.across[index], row.key) : null);
  const end = h("tfoot", {}, h("tr", {}, h("th", { scope: "row" }, "Tổng"), columns ? columns.map((column, place) => cell(table.down[place], undefined, column.key)) : null, cell(table.whole)));
  const body =
    rows.length > 0
      ? h("div", { class: "table-wrap" }, h("table", { class: "report" }, h("thead", {}, h("tr", {}, h("th", { scope: "col" }, paired(corner)), headers)), h("tbody", {}, rows.map(line)), end))
      : h("p", { class: "empty" }, "Không có dữ liệu trong khoảng này.");
  const heading = [measure, "theo", inner(corner), ...(columns ? ["và", inner(entity.shown(screen.split.field).title)] : [])].join(" ");
  return {
    tools: [button("Xuất Excel", exportAll, { kind: "secondary", disabled: rows.length === 0 })],
    content: [panel(heading, [bar.chips, chooser, body], { tools: bar.tools, flush: true })],
  };
}
