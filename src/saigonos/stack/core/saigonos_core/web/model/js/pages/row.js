// SPDX-License-Identifier: Apache-2.0
import { confirm } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { button, link } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { facts, panel } from "../../../shared/js/components/panel.js";
import { moment } from "../../../shared/js/utils/format.js";
import { explained } from "../../../shared/js/utils/errors.js";
import { inner } from "../../../shared/js/utils/names.js";
import { commentsPanel } from "../components/comments.js";
import { flowPanel, stepsPanel } from "../components/flow.js";
import { historyPanel } from "../components/history.js";
import { columnsOf, lineTable, rowTable } from "../components/rowtable.js";
import { deleteRow, linesOf, listRows, rowOf, stepsOf, turnsOf } from "../services/rows.js";
import { shownPart } from "../utils/figures.js";
import { filteredPath } from "../utils/asked.js";
import { layoutOf } from "../utils/layout.js";
import { alias } from "../utils/model.js";
import { shown } from "../utils/values.js";

const NOTHING = "Chưa có";
const RELATED = 5;

function details(model, fields, row) {
  const short = fields.filter((field) => field.type !== "long_text");
  const long = fields.filter((field) => field.type === "long_text" && row[field.name]);
  return [
    short.length > 0 ? facts(short.map((field) => [field.title, shown(model, field, row, true) ?? h("span", { class: "muted" }, NOTHING)])) : null,
    long.map((field) => h("div", { class: "passage" }, h("h3", {}, field.title), h("p", {}, row[field.name]))),
  ];
}

const origin = (row) =>
  h("p", { class: "origin" }, `${row.owner_name ? `${row.owner_name} tạo` : "Tạo"} lúc ${moment(row.created_at)}, sửa lần cuối lúc ${moment(row.updated_at)}.`);

async function related({ model, id, signal, go }, { entity, field, title }) {
  const { rows, total } = await listRows(model, entity, { filters: [[field.name, "eq", id]], size: RELATED }, signal);
  const name = inner(entity.title);
  const listed = !entity.whole;
  const tools = h(
    "div",
    { class: "related-tools" },
    listed && total > RELATED ? link(filteredPath(entity, [[field.name, "eq", id]]), `Xem tất cả ${total} ${name}`) : null,
    listed && entity.can("create") ? button(`Thêm ${name}`, () => go(`${entity.path("them")}?${field.name}=${id}`), { kind: "secondary", symbol: "plus" }) : null,
  );
  const table = rowTable({ model, entity, rows, columns: columnsOf(entity, field.name), empty: `Chưa có ${name} nào.`, go });
  return panel(title, table, { tools, flush: true });
}

function linesPanel(model, { part, totals }, rows, row) {
  const table = lineTable({ model, entity: part, rows, empty: `Chưa có ${inner(part.title)} nào.` });
  const sums = totals.map((field) => h("div", { class: "field" }, h("span", { class: "field-label" }, field.title), h("span", { class: "result" }, shown(model, field, row) ?? NOTHING)));
  return panel(part.title, [table, sums.length > 0 ? h("div", { class: "line-end" }, h("div", { class: "line-totals" }, sums)) : null], { flush: true });
}

export async function rowPage(context) {
  const { model, entity, id, signal, go } = context;
  const row = await rowOf(model, entity, id, signal);
  const { groups, parts } = layoutOf(entity);
  const [lines, links, turns, steps] = await Promise.all([
    Promise.all(parts.map(({ part }) => linesOf(model, part, id, signal))),
    Promise.all(model.links(entity).map((item) => related(context, item))),
    entity.flow ? turnsOf(entity, id, signal) : null,
    entity.flow ? stepsOf(entity, id, signal) : null,
  ]);
  const { hidden } = shownPart(entity, row, (name) => row[alias(entity.field(name))]);
  const seen = groups.map((group) => ({ ...group, fields: group.fields.filter((field) => !hidden.has(field.name)) })).filter(({ fields }) => fields.length > 0);
  const name = entity.mention(row);
  const problem = h("div");

  async function remove() {
    const agreed = await confirm({ title: `Xóa ${name}?`, text: "Dữ liệu đã xóa không khôi phục được.", action: "Xóa", cancel: "Không xóa" });
    if (!agreed) {
      return;
    }
    try {
      await deleteRow(entity, row);
      go(entity.path(), `Đã xóa ${name}.`);
    } catch (error) {
      problem.replaceChildren(notice("error", explained(error, model, entity).text));
    }
  }

  return {
    title: entity.nameOf(row),
    back: [entity.path(), entity.title],
    tools: [
      entity.can("update", row) ? button("Sửa", () => go(entity.path(id, "sua")), { kind: "secondary" }) : null,
      entity.can("delete", row) ? button("Xóa", remove, { kind: "danger-line" }) : null,
    ],
    content: [
      problem,
      ...(entity.flow ? [flowPanel(context, row, turns, steps)] : []),
      ...seen.map(({ title, fields }, index) => panel(title, [details(model, fields, row), index === seen.length - 1 ? origin(row) : null])),
      ...parts.map((item, index) => linesPanel(model, item, lines[index], row)),
      ...links,
      ...(entity.comments ? [commentsPanel(entity, id, signal)] : []),
      ...(entity.flow ? [stepsPanel(row, steps)] : []),
      historyPanel(model, entity, id, signal),
    ],
  };
}
