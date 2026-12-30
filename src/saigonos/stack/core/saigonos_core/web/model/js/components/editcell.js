// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { explained } from "../../../shared/js/utils/errors.js";
import { patchRow, rowOf } from "../services/rows.js";
import { same } from "../utils/figures.js";
import { isComputed } from "../utils/model.js";
import { control } from "./fields.js";
import { chosenIn } from "./rowform.js";

const NOT_IN_TABLE = new Set(["long_text", "file", "multi_choice"]);

export const editableIn = (entity, field, row) =>
  entity.fields.includes(field) && !isComputed(field) && !NOT_IN_TABLE.has(field.type) && field.show_when.length === 0 && entity.edits(field) && entity.can("update", row);

// Ô nhập ngay trong bảng, tự lưu khi rời ô. Các ô của cùng một dòng được lưu lần lượt
export function editCell({ model, entity, field, row, saved }) {
  const item = control(entity, { ...field, hint: undefined }, row[field.name] ?? null, { linked: chosenIn(entity, field, row), prefix: `dong-${row.id}` });
  const cell = h("td", { class: "cell-edit" }, item.node);

  async function save() {
    const { ok, value } = item.read();
    if (!ok || same(field, value, row[field.name])) {
      return;
    }
    cell.classList.add("saving");
    try {
      await patchRow(entity, row, { [field.name]: value });
      Object.assign(row, await rowOf(model, entity, row.id));
      saved(row);
    } catch (error) {
      item.fail(explained(error, model, entity).text);
    } finally {
      cell.classList.remove("saving");
    }
  }

  item.node.addEventListener("change", () => {
    row.queue = (row.queue ?? Promise.resolve()).then(save);
  });
  return cell;
}
