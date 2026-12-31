// SPDX-License-Identifier: Apache-2.0
import { confirm } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { said } from "../../../shared/js/utils/errors.js";
import { inner } from "../../../shared/js/utils/names.js";
import { act, deleteRow } from "../services/rows.js";
import { allHold } from "../utils/conditions.js";
import { mayDo } from "../utils/flow.js";
import { bulkActionDialog } from "./action.js";
import { readerOf } from "./flow.js";

const SHOWN = 5;

// Các hành động của quy trình mà người xem bấm được ở ít nhất một dòng đã chọn. Trang Chờ tôi xử lý
// đã hỏi máy chủ nên biết cả những dòng được ủy quyền
function actionsFor(entity, rows, turns) {
  const { person } = entity;
  const fits = (action, row) => (turns ? turns.get(row.id)?.some(({ name }) => name === action.name) : mayDo(entity, action, row, person, person.id) && allHold(action.when, readerOf(entity, row)));
  return (entity.flow?.actions ?? [])
    .filter((action) => action.by.length > 0)
    .map((action) => ({ action, rows: rows.filter((row) => fits(action, row)) }))
    .filter((item) => item.rows.length > 0);
}

async function each(rows, model, entity, work) {
  const failed = [];
  for (const row of rows) {
    try {
      await work(row);
    } catch (error) {
      failed.push(`${entity.nameOf(row)}: ${inner(said(error, model, entity))}`);
    }
  }
  return failed;
}

function told(done, total, failed) {
  const more = failed.length > SHOWN ? [`Và ${failed.length - SHOWN} dòng khác.`] : [];
  const first = `${done} ${total - failed.length} dòng.`;
  return failed.length === 0 ? [first, "success"] : [[`${first} ${failed.length} dòng chưa được:`, ...failed.slice(0, SHOWN), ...more], "warning"];
}

export function bulkBar({ model, entity, rows, clear, exportRows = null, reload, turns = null }) {
  if (rows.length === 0) {
    return null;
  }
  const removable = rows.filter((row) => entity.can("delete", row));

  async function press({ action, rows: fitting }) {
    const found = await bulkActionDialog(entity, fitting, action, (answer) => each(fitting, model, entity, (row) => act(entity, row, action.name, { ...answer, person: turns?.get(row.id).find(({ name }) => name === action.name).person ?? null })));
    if (found) {
      reload(...told(`Đã chọn ${action.title} cho`, fitting.length, found.value));
    }
  }

  async function remove() {
    if (await confirm({ title: `Xóa ${removable.length} dòng?`, text: "Dữ liệu được giữ 30 ngày để khôi phục khi cần, sau đó bị xóa hẳn.", action: "Xóa", cancel: "Không xóa" })) {
      reload(...told("Đã xóa", removable.length, await each(removable, model, entity, (row) => deleteRow(entity, row))));
    }
  }

  const count = (item) => (item.rows.length < rows.length ? ` (${item.rows.length})` : "");
  return h(
    "div",
    { class: "bulk", role: "status" },
    h("strong", {}, `Đã chọn ${rows.length} dòng`),
    actionsFor(entity, rows, turns).map((item) => button(`${item.action.title}${count(item)}`, () => press(item), { kind: item.action.style === "danger" ? "danger-line" : item.action.style })),
    exportRows ? button("Xuất Excel", exportRows, { kind: "secondary" }) : null,
    exportRows && removable.length > 0 ? button(`Xóa${count({ rows: removable })}`, remove, { kind: "danger-line" }) : null,
    h("button", { type: "button", class: "text-button", onclick: clear }, "Bỏ chọn"),
  );
}
