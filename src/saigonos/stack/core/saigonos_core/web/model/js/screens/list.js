// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { ApiError } from "../../../shared/js/services/api.js";
import { saveSheet } from "../../../shared/js/sheets/files.js";
import { inner, paired } from "../../../shared/js/utils/names.js";
import { BASE } from "../../../shared/js/utils/site.js";
import { bulkBar } from "../components/bulk.js";
import { columnsDialog } from "../components/columnsdialog.js";
import { editableIn, editCell } from "../components/editcell.js";
import { filterBar } from "../components/filterbar.js";
import { columnsIn, mainCell, opensRow, plainCell, styleOf } from "../components/rowtable.js";
import { grouped, totalOf } from "../services/figures.js";
import { listRows, PAGE_SIZE } from "../services/rows.js";
import { keepSettings } from "../services/settings.js";
import { exportedRows, sheetRows } from "../services/sheets.js";
import { inOrder, limitsFor, titleOf } from "../utils/groups.js";
import { isNumeric, valueText } from "../utils/values.js";

const PAST_THE_END = 416;
const OPENED = 40;
const UNSORTED = new Set(["file", "multi_choice", "long_text"]);

export const sortOf = (screen) => screen.sort.map(({ field, down }) => `${down ? "-" : ""}${field}`);
const sums = (fields) => [{ take: "count" }, ...fields.map((field) => ({ take: "sum", field: field.name }))];
const worth = (field, value) => (value === null ? null : valueText(field, value));

async function pageOf(context, sort, page) {
  const { model, entity, words, filters, signal } = context;
  try {
    return { page, ...(await listRows(model, entity, { words, filters, sort, page }, signal)) };
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== PAST_THE_END || page === 1) {
      throw error;
    }
    return pageOf(context, sort, 1);
  }
}

// Mỗi nhóm có số dòng, tổng và tự tải các dòng của mình
async function groupsOf(context, sort, totals) {
  const { model, entity, screen, words, filters, signal } = context;
  const { groups, names } = await grouped(model, entity, { words, filters, by: [screen.by], take: sums(totals) }, signal);
  const title = (key) => titleOf(entity, screen.by, key, names[0]);
  const byKey = new Map(groups.map((group) => [group.keys[0], group.values]));
  let left = OPENED;
  return Promise.all(
    inOrder(entity, screen.by, [...byKey.keys()], title).map(async (key) => {
      const [count, ...values] = byKey.get(key);
      const limits = [...filters, ...limitsFor(entity, screen.by, key)];
      const load = async (page) => (await listRows(model, entity, { words, filters: limits, sort, page }, signal)).rows;
      const opened = left > 0;
      left -= Math.min(count, PAGE_SIZE);
      return { title: title(key), count, values, load, opened, rows: opened ? await load(1) : [] };
    }),
  );
}

function sortHeader(field, sort, open) {
  if (UNSORTED.has(field.type) || field.many) {
    return h("th", { scope: "col" }, paired(field.title));
  }
  const place = sort.findIndex((item) => item.replace(/^-/, "") === field.name);
  const down = place >= 0 && sort[place].startsWith("-");
  const press = ({ shiftKey }) => {
    const fresh = place >= 0 && !down ? `-${field.name}` : field.name;
    open({ sort: shiftKey ? [...sort.filter((_, index) => index !== place), fresh].slice(-3) : [fresh] });
  };
  const order = sort.length > 1 && place >= 0 ? h("sup", {}, String(place + 1)) : null;
  return h(
    "th",
    { scope: "col", class: isNumeric(field) ? "number" : null, "aria-sort": place === 0 ? (down ? "descending" : "ascending") : null },
    h("button", { type: "button", class: "sort", title: "Giữ Shift để sắp xếp thêm theo cột này", onclick: press }, paired(field.title), place >= 0 ? icon(down ? "down" : "up") : null, order),
  );
}

function listTable(context, { columns, sort, sections, totals, whole }) {
  const { model, entity, asked, open, go, signal } = context;
  const chosen = new Map();
  const problem = h("div");
  const bar = h("div");
  const area = h("div", { class: "table-wrap" });
  let editing = false;
  const loaded = () => sections.flatMap((section) => section.rows);
  const reload = (message, kind) => go(location.pathname.slice(BASE.length) + location.search, message, kind);

  async function exportRows() {
    const { columns: titles, rows } = sheetRows(model, entity, [...chosen.values()]);
    await saveSheet(entity.title, titles, rows).catch((error) => problem.replaceChildren(notice("error", error.message)));
  }

  function drawBar() {
    bar.replaceChildren(...[bulkBar({ model, entity, rows: [...chosen.values()], clear: () => pick(loaded(), false), exportRows, reload })].filter(Boolean));
  }

  function pick(rows, checked) {
    rows.forEach((row) => (checked ? chosen.set(row.id, row) : chosen.delete(row.id)));
    area.querySelectorAll("input[data-row]").forEach((box) => (box.checked = chosen.has(Number(box.dataset.row))));
    const all = area.querySelector("input[data-all]");
    all.checked = chosen.size > 0 && chosen.size === loaded().length;
    all.indeterminate = chosen.size > 0 && chosen.size < loaded().length;
    drawBar();
  }

  const box = (row) => h("td", { class: "pick" }, h("input", { type: "checkbox", "data-row": String(row.id), checked: chosen.has(row.id), "aria-label": `Chọn ${entity.mention(row)}`, onchange: ({ target }) => pick([row], target.checked) }));

  function lineOf(row) {
    const editable = columns.map((field) => editing && field && editableIn(entity, field, row));
    const cellOf = (field, index) => {
      if (editable[index]) {
        return editCell({ model, entity, field, row, saved });
      }
      return index === 0 ? mainCell(entity, row) : plainCell(model, field, row);
    };
    const cells = columns.map(cellOf);
    function saved() {
      cells.forEach((cell, index) => {
        if (!editable[index]) {
          cells[index] = cellOf(columns[index], index);
          cell.replaceWith(cells[index]);
        }
      });
    }
    return h("tr", { class: editing ? null : "row-link", onclick: editing ? null : opensRow(entity, row, go) }, box(row), cells);
  }

  function groupHead(section) {
    const figures = totals.map((field, index) => (section.values[index] === null ? null : `${field.title}: ${worth(field, section.values[index])}`)).filter(Boolean);
    const toggle = async () => {
      section.opened = !section.opened;
      if (section.opened && section.rows.length === 0) {
        section.rows = await section.load(1);
      }
      draw();
    };
    return h(
      "tr",
      { class: "group-head" },
      h("th", { colspan: String(columns.length + 1), scope: "rowgroup" }, h("button", { type: "button", class: "group-open", "aria-expanded": String(section.opened), onclick: toggle }, icon(section.opened ? "down" : "right"), h("strong", {}, section.title), h("span", { class: "muted" }, [`${section.count} dòng`, ...figures].join(", ")))),
    );
  }

  function moreLine(section) {
    const left = section.count - section.rows.length;
    const more = async () => {
      section.rows = [...section.rows, ...(await section.load(section.rows.length / PAGE_SIZE + 1))];
      draw();
    };
    return section.opened && left > 0 ? h("tr", { class: "group-more" }, h("td", { colspan: String(columns.length + 1) }, h("button", { type: "button", class: "text-button", onclick: more }, `Xem thêm trong ${left} dòng còn lại`))) : null;
  }

  function footer() {
    if (totals.length === 0 || whole.count === 0) {
      return null;
    }
    const valueFor = (field) => (totals.includes(field) ? worth(field, whole.values[totals.indexOf(field)]) : null);
    return h("tfoot", {}, h("tr", {}, h("td", { class: "pick" }), columns.map((field, index) => (index === 0 ? h("th", { scope: "row" }, `Tổng ${whole.count} dòng`) : h("td", { class: styleOf(field) }, valueFor(field))))));
  }

  function draw() {
    const all = h("th", { scope: "col", class: "pick" }, h("input", { type: "checkbox", "data-all": true, "aria-label": "Chọn mọi dòng đang hiện", onchange: ({ target }) => pick(loaded(), target.checked) }));
    const head = h("tr", {}, all, columns.map((field, index) => (field ? sortHeader(field, sort, open) : h("th", { scope: "col" }, index === 0 ? entity.title : ""))));
    const bodies = sections.map((section) => h("tbody", {}, section.title ? groupHead(section) : null, section.opened ? section.rows.map(lineOf) : null, section.title ? moreLine(section) : null));
    area.replaceChildren(h("table", { class: editing ? "editing" : null }, h("thead", {}, head), bodies, footer()));
    pick([], true);
  }

  draw();
  signal.addEventListener("abort", () => chosen.clear());
  const canEdit = context.screen.edit && loaded().some((row) => columns.some((field) => field && editableIn(entity, field, row)));
  const editor = canEdit
    ? button("Sửa trong bảng", (event) => {
        editing = !editing;
        event.target.textContent = editing ? "Xong" : "Sửa trong bảng";
        draw();
      }, { kind: "secondary" })
    : null;
  return { nodes: [problem, bar, area], editor, asked };
}

export async function listScreen(context) {
  const { model, entity, screen, asked, kept, words, filters, open, signal } = context;
  const columns = columnsIn(entity, kept.columns?.length > 0 ? kept.columns : screen.columns);
  const sort = asked.sort.length > 0 ? asked.sort : kept.sort?.length > 0 ? kept.sort : sortOf(screen);
  const totals = columns.filter((field) => field && screen.totals.includes(field.name));
  const name = inner(entity.title);
  const [bar, whole, found, sections] = await Promise.all([
    filterBar(context),
    totals.length > 0 ? totalOf(entity, { words, filters, take: sums(totals) }, signal) : null,
    screen.by ? null : pageOf(context, sort, asked.page),
    screen.by ? groupsOf(context, sort, totals) : null,
  ]);
  const total = found ? found.total : sections.reduce((sum, section) => sum + section.count, 0);
  const problem = h("div");
  const exporting = button("Xuất Excel", exportAll, { kind: "secondary", disabled: total === 0 });

  async function exportAll() {
    exporting.disabled = true;
    try {
      const { columns: titles, rows } = await exportedRows(model, entity, { words, filters, sort }, signal);
      await saveSheet(entity.title, titles, rows);
    } catch (error) {
      problem.replaceChildren(notice("error", error.message));
    } finally {
      exporting.disabled = false;
    }
  }

  async function choose() {
    const chosen = await columnsDialog(entity, { columns: columns.slice(1), sort });
    if (chosen) {
      await keepSettings(entity, screen, chosen);
      open({ sort: [] });
    }
  }

  bar.tools.append(button("Cột", choose, { kind: "secondary" }));
  const head = { title: `${total} ${name}`, tools: [bar.tools], chips: bar.chips };
  if (total === 0) {
    const empty = bar.narrowed || screen.where.length > 0 ? `Không có ${name} nào ở đây.` : `Chưa có ${name} nào.`;
    return { tools: [exporting], content: [panel(head.title, [head.chips, h("p", { class: "empty" }, empty)], { tools: head.tools, flush: true })] };
  }
  const table = listTable(context, { columns, sort, sections: sections ?? [{ title: null, opened: true, rows: found.rows, count: total }], totals, whole: whole && { count: whole[0], values: whole.slice(1) } });
  const last = found ? Math.max(1, Math.ceil(total / PAGE_SIZE)) : 1;
  const pager =
    last > 1
      ? h(
          "div",
          { class: "pager" },
          h("span", { class: "muted" }, `Trang ${found.page} trong ${last}`),
          button("Trang trước", () => open({ page: found.page - 1 }), { kind: "secondary", disabled: found.page <= 1 }),
          button("Trang sau", () => open({ page: found.page + 1 }), { kind: "secondary", disabled: found.page >= last }),
        )
      : null;
  return { tools: [exporting, table.editor], content: [problem, panel(head.title, [head.chips, table.nodes, pager], { tools: head.tools, flush: true })] };
}
