// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { button, link } from "../../../shared/js/components/link.js";
import { panel } from "../../../shared/js/components/panel.js";
import { notice } from "../../../shared/js/components/notice.js";
import { ApiError } from "../../../shared/js/services/api.js";
import { saveSheet } from "../../../shared/js/sheets/files.js";
import { inner } from "../../../shared/js/utils/names.js";
import { columnsOf, rowTable } from "../components/rowtable.js";
import { listRows, PAGE_SIZE, rowOf } from "../services/rows.js";
import { exportedRows } from "../services/sheets.js";

const CHOICE_FILTERS = 3;
const FILTERED = new Set(["choice", "multi_choice", "boolean"]);
const SEARCHED = new Set(["text", "code"]);
const PAST_THE_END = 416;

function askedIn(entity, query) {
  return {
    search: query.get("tim") ?? "",
    sort: query.get("xep"),
    page: Math.max(1, Number.parseInt(query.get("trang") ?? "1", 10) || 1),
    filters: query.getAll("loc").map((item) => [item.slice(0, item.indexOf(".")), item.slice(item.indexOf(".") + 1)]).filter(([name]) => entity.field(name)),
  };
}

function pathFor(entity, { search, sort, page, filters }) {
  const query = new URLSearchParams();
  if (search) {
    query.set("tim", search);
  }
  filters.forEach(([name, value]) => query.append("loc", `${name}.${value}`));
  if (sort) {
    query.set("xep", sort);
  }
  if (page > 1) {
    query.set("trang", String(page));
  }
  return `${entity.path()}${query.size > 0 ? `?${query}` : ""}`;
}

export const filteredPath = (entity, field, id) => pathFor(entity, { search: "", sort: null, page: 1, filters: [[field.name, id]] });

function sortHeader(field, sort, open) {
  const down = sort === `-${field.name}`;
  const up = sort === field.name;
  return h(
    "th",
    { scope: "col", "aria-sort": up ? "ascending" : down ? "descending" : null },
    h("button", { type: "button", class: "sort", onclick: () => open(up ? `-${field.name}` : field.name) }, field.title, up || down ? icon(up ? "up" : "down") : null),
  );
}

function choiceFilter(field, filters, open) {
  const choices = field.type === "boolean" ? [{ value: "true", title: "Có" }, { value: "false", title: "Không" }] : field.choices;
  const current = filters.find(([name]) => name === field.name)?.[1] ?? "";
  const input = h(
    "select",
    { class: "input", "aria-label": field.title, onchange: () => open(input.value) },
    h("option", { value: "" }, `${field.title}: tất cả`),
    choices.map((choice) => h("option", { value: choice.value, selected: choice.value === current }, `${field.title}: ${choice.title}`)),
  );
  return input;
}

async function referenceFilter(model, entity, [name, id], signal) {
  const field = entity.field(name);
  const target = model.entity(field.entity);
  const row = target.can("read") ? await rowOf(model, target, id, signal) : { id };
  return h("p", { class: "filter" }, h("span", {}, `${field.title}: ${target.nameOf(row)}`), link(entity.path(), "Xem tất cả"));
}

export async function rowsPage({ model, entity, query, signal, go }) {
  const asked = askedIn(entity, query);
  const open = (changes) => go(pathFor(entity, { ...asked, page: 1, ...changes }));
  const words = asked.search.split(/\s+/).filter(Boolean);
  let found;
  try {
    found = await listRows(model, entity, { ...asked, words }, signal);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== PAST_THE_END) {
      throw error;
    }
    found = await listRows(model, entity, { ...asked, words, page: 1 }, signal);
    asked.page = 1;
  }
  const { rows, total } = found;
  const last = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const name = inner(entity.title);
  const choices = [entity.flow?.field, ...entity.fields].filter((field) => field && FILTERED.has(field.type)).slice(0, CHOICE_FILTERS);
  const references = asked.filters.filter(([field]) => entity.field(field).entity);

  const input = h("input", { type: "search", name: "tim", value: asked.search, placeholder: "Tìm kiếm", "aria-label": `Tìm ${name}` });
  const form = h(
    "form",
    { class: "toolbar", role: "search" },
    choices.map((field) =>
      choiceFilter(field, asked.filters, (value) => {
        const others = asked.filters.filter(([other]) => other !== field.name);
        open({ filters: value ? [...others, [field.name, value]] : others });
      }),
    ),
    entity.fields.some((field) => SEARCHED.has(field.type)) ? input : null,
  );
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    open({ search: input.value.trim() });
  });
  const columns = columnsOf(entity);
  const headers = columns.map((field) => (field ? sortHeader(field, asked.sort, (sort) => open({ sort })) : [entity.title]));
  const narrowed = words.length > 0 || asked.filters.length > 0;
  const empty = narrowed ? `Không tìm thấy ${name} nào.` : `Chưa có ${name} nào.`;
  const pager =
    last > 1
      ? h(
          "div",
          { class: "pager" },
          h("span", { class: "muted" }, `Trang ${asked.page} trong ${last}, ${total} ${name}`),
          button("Trang trước", () => open({ page: asked.page - 1 }), { kind: "secondary", disabled: asked.page <= 1 }),
          button("Trang sau", () => open({ page: asked.page + 1 }), { kind: "secondary", disabled: asked.page >= last }),
        )
      : null;
  const problem = h("div");
  const exporting = button("Xuất Excel", exportAll, { kind: "secondary", disabled: total === 0 });

  async function exportAll() {
    exporting.disabled = true;
    try {
      const { columns: titles, rows: lines } = await exportedRows(model, entity, { ...asked, words }, signal);
      await saveSheet(entity.title, titles, lines);
    } catch (error) {
      problem.replaceChildren(notice("error", error.message));
    } finally {
      exporting.disabled = false;
    }
  }

  const adding = entity.can("create")
    ? [entity.parts.length === 0 ? button("Nhập từ Excel", () => go(entity.path("nhap")), { kind: "secondary" }) : null, button(`Thêm ${name}`, () => go(entity.path("them")), { symbol: "plus" })]
    : [];
  return {
    title: entity.title,
    tools: [exporting, ...adding],
    content: [
      problem,
      ...(await Promise.all(references.map((item) => referenceFilter(model, entity, item, signal)))),
      panel(`Danh sách ${name}`, [rowTable({ model, entity, rows, columns, headers, empty, go }), pager], { tools: form, flush: true }),
    ],
  };
}
