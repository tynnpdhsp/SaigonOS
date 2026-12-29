// SPDX-License-Identifier: Apache-2.0
import { confirm } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { button, link } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { facts, panel } from "../../../shared/js/components/panel.js";
import { moment } from "../../../shared/js/utils/format.js";
import { columnsOf, rowTable } from "../components/rowtable.js";
import { deleteRow, listRows, rowOf } from "../services/rows.js";
import { explained } from "../utils/errors.js";
import { inner } from "../utils/model.js";
import { shown } from "../utils/values.js";
import { filteredPath } from "./rows.js";

const NOTHING = "Chưa có";
const RELATED = 5;

function details(model, entity, row) {
  const short = entity.fields.filter((field) => field.type !== "long_text");
  const long = entity.fields.filter((field) => field.type === "long_text" && row[field.name]);
  return [
    facts(short.map((field) => [field.title, shown(model, field, row, true) ?? h("span", { class: "muted" }, NOTHING)])),
    long.map((field) => h("div", { class: "passage" }, h("h3", {}, field.title), h("p", {}, row[field.name]))),
    h("p", { class: "origin" }, `${row.owner_name ? `${row.owner_name} tạo` : "Tạo"} lúc ${moment(row.created_at)}, sửa lần cuối lúc ${moment(row.updated_at)}.`),
  ];
}

async function related({ model, id, signal, go }, { entity, field, title }) {
  const { rows, total } = await listRows(model, entity, { filters: [[field.name, id]], size: RELATED }, signal);
  const name = inner(entity.title);
  const tools = h(
    "div",
    { class: "related-tools" },
    total > RELATED ? link(filteredPath(entity, field, id), `Xem tất cả ${total} ${name}`) : null,
    entity.can("create") ? button(`Thêm ${name}`, () => go(`${entity.path("them")}?${field.name}=${id}`), { kind: "secondary", symbol: "plus" }) : null,
  );
  const table = rowTable({ model, entity, rows, columns: columnsOf(entity, field.name), empty: `Chưa có ${name} nào.`, go });
  return panel(title, table, { tools, flush: true });
}

export async function rowPage(context) {
  const { model, entity, id, signal, go } = context;
  const row = await rowOf(model, entity, id, signal);
  const links = await Promise.all(model.links(entity).map((item) => related(context, item)));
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
    content: [problem, panel("Thông tin", details(model, entity, row)), ...links],
  };
}
