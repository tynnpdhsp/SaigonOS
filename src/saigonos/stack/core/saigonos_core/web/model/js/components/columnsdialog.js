// SPDX-License-Identifier: Apache-2.0
import { ask } from "../../../shared/js/components/dialog.js";
import { h, icon } from "../../../shared/js/components/dom.js";
import { selectInput } from "../../../shared/js/components/labeled.js";
import { live } from "../../../shared/js/components/morph.js";
import { limitable } from "./limitdialog.js";

const SORTS = 3;
const NONE = { value: "", title: "Không" };
const UNSORTED = new Set(["file", "multi_choice", "long_text"]);
const DIRECTIONS = [
  { value: "", title: "Tăng dần" },
  { value: "-", title: "Giảm dần" },
];

// Mỗi người tự chọn cột và cách sắp xếp, không ảnh hưởng tới người khác
export async function columnsDialog(entity, { columns, sort }) {
  const fields = limitable(entity).filter((field) => field.name !== entity.label);
  const chosen = columns.map((field) => field.name);
  const rows = [...chosen, ...fields.map((field) => field.name).filter((name) => !chosen.includes(name))].map((name) => ({ field: entity.shown(name), shown: chosen.includes(name) }));
  const orders = Array.from({ length: SORTS }, (_, place) => sort[place] ?? "");
  const sortable = fields.concat(entity.field(entity.label) ?? []).filter((field) => !UNSORTED.has(field.type) && !field.many);

  function move(from, to) {
    rows.splice(to, 0, ...rows.splice(from, 1));
    view.refresh();
  }

  const mover = (index, to, name, title) => h("button", { type: "button", class: "icon-button small", "aria-label": `${title} ${rows[index].field.title}`, disabled: to < 0 || to >= rows.length, onclick: () => move(index, to) }, icon(name));

  const view = live(() =>
    h(
      "div",
      { class: "columns-form" },
      h("p", { class: "field-label" }, "Các cột"),
      h(
        "ol",
        { class: "column-list" },
        rows.map((row, index) =>
          h(
            "li",
            { "data-key": `cot-${row.field.name}` },
            h("label", { class: "choice" }, h("input", { type: "checkbox", id: `cot-${row.field.name}`, checked: row.shown, onchange: (event) => (row.shown = event.target.checked) }), h("span", {}, row.field.title)),
            mover(index, index - 1, "up", "Chuyển lên"),
            mover(index, index + 1, "down", "Chuyển xuống"),
          ),
        ),
      ),
      h("p", { class: "field-label" }, "Sắp xếp theo"),
      orders.map((order, place) =>
        h(
          "div",
          { class: "sort-row", "data-key": `xep-${place}` },
          selectInput(`xep-${place}`, order.replace(/^-/, ""), [NONE, ...sortable.map(({ name, title }) => ({ value: name, title }))], (name) => (orders[place] = name && `${order.startsWith("-") ? "-" : ""}${name}`), { "aria-label": `Trường sắp xếp ${place + 1}` }),
          selectInput(`chieu-${place}`, order.startsWith("-") ? "-" : "", DIRECTIONS, (sign) => (orders[place] = `${sign}${orders[place].replace(/^-/, "")}`), { "aria-label": `Chiều sắp xếp ${place + 1}` }),
        ),
      ),
    ),
  );
  let reset = false;
  const found = await ask({
    title: "Cột và thứ tự",
    body: [
      view.node,
      h("button", {
        type: "submit",
        class: "text-button",
        onclick: () => (reset = true),
      }, "Đặt lại như ban đầu"),
    ],
    action: "Áp dụng",
    async work(done) {
      const names = rows.filter((row) => row.shown).map((row) => row.field.name);
      done(reset ? { columns: [], sort: [] } : { columns: names, sort: [...new Set(orders.filter((order) => order.replace(/^-/, "")))] });
      return null;
    },
  });
  return found?.value ?? null;
}
