// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { filePicker } from "../../../../shared/js/components/filepicker.js";
import { labeled, selectInput, textInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { live } from "../../../../shared/js/components/morph.js";
import { notice } from "../../../../shared/js/components/notice.js";
import { panel } from "../../../../shared/js/components/panel.js";
import { readSheets } from "../../../../shared/js/sheets/files.js";
import { cellShown, fits } from "../../../../shared/js/sheets/rows.js";
import { columnsIn } from "../../model/guess.js";
import { FIELD_LIMIT, tableFromSheet, YEAR } from "../../model/manifest.js";
import { typeTitle } from "../../model/types.js";
import { keepSheet } from "../../services/sheets.js";

const MOST = 5000;
const GENERIC = /^(sheet|trang[ _]tính)\s*\d*$/i;
const OFFERED = ["text", "long_text", "integer", "number", "boolean", "date", "datetime", "time", "choice"].map((type) => ({ value: type, title: typeTitle(type) }));
const count = (number) => number.toLocaleString("vi-VN");
const LONGEST = 60;
const LIMITS = { text: 200, long_text: 5000 };

function misfits(column) {
  if (column.counted !== column.type) {
    column.counted = column.type;
    column.misfit = column.cells.filter((cell) => !fits({ ...column, max_length: column.max_length ?? LIMITS[column.type] }, cell)).length;
  }
  return column.misfit;
}

export function fromSheet({ editor, done, cancel }) {
  let sheets = [];
  let chosen = null;
  let problem = null;
  let busy = false;

  function choose(index, file) {
    const sheet = sheets[index];
    const columns = columnsIn(sheet.titles, sheet.rows.map(({ cells }) => cells), FIELD_LIMIT);
    const title = sheet.name && !GENERIC.test(sheet.name) ? sheet.name : file.name.replace(/\.[^.]+$/, "");
    chosen = { index, file, sheet, columns, title };
    problem = sheet.rows.length > MOST ? `Trang tính có ${count(sheet.rows.length)} dòng. Mỗi bảng nhận tối đa ${count(MOST)} dòng, hãy chia file thành nhiều phần.` : null;
  }

  async function read([file]) {
    problem = null;
    try {
      sheets = await readSheets(file);
      choose(0, file);
    } catch (error) {
      chosen = null;
      problem = error.message;
    }
    view.refresh();
  }

  async function make() {
    busy = true;
    view.refresh();
    try {
      const { sheet, columns, title, file } = chosen;
      const id = await keepSheet(editor.id, sheet.rows);
      const used = columns.filter((column) => column.used && column.title.trim()).map((column) => (column.type === "text" ? column : { ...column, naming: false }));
      editor.change((manifest) => tableFromSheet(manifest, editor.published, { title: title.trim(), file: file.name, sheet: id, count: sheet.rows.length, columns: used }));
      done();
    } catch (error) {
      problem = error.message;
      busy = false;
      view.refresh();
    }
  }

  function columnRow(column) {
    const id = `cot-${column.at}`;
    const misfit = column.used && column.type !== "choice" ? misfits(column) : 0;
    const set = (values) => {
      Object.assign(column, values);
      view.refresh();
    };
    return h(
      "tr",
      { "data-key": id },
      h("td", {}, h("input", { id: `${id}-dung`, type: "checkbox", checked: column.used, "aria-label": `Lấy cột ${column.title}`, onchange: (event) => set({ used: event.target.checked }) })),
      h("td", {}, textInput(`${id}-ten`, column.title, (typed) => (column.title = typed), { maxlength: "100", "aria-label": `Tên trường của cột ${column.at + 1}`, disabled: !column.used })),
      h("td", {}, selectInput(`${id}-kieu`, column.type, OFFERED, (type) => set({ type, format: undefined, unique: undefined, max_length: undefined }), { "aria-label": `Kiểu của ${column.title}`, disabled: !column.used })),
      h("td", { class: "wrap" }, h("div", { class: "muted" }, cellShown(column.first, YEAR.test(column.title)).slice(0, LONGEST)), misfit > 0 ? h("div", { class: "misfit" }, `${count(misfit)} dòng có giá trị không hợp với kiểu này`) : null),
    );
  }

  function details() {
    const { sheet, index, columns, title } = chosen;
    const used = columns.filter((column) => column.used).length;
    return [
      h(
        "div",
        { class: "fields sheet-name" },
        labeled("ten-bang-excel", "Tên bảng", textInput("ten-bang-excel", title, (typed) => (chosen.title = typed), { maxlength: "100" }), { needed: true }),
        sheets.length > 1
          ? labeled("trang-tinh", "Trang tính", selectInput("trang-tinh", String(index), sheets.map((item, at) => ({ value: String(at), title: item.name })), (value) => {
              choose(Number(value), chosen.file);
              view.refresh();
            }))
          : null,
      ),
      h("p", { class: "muted sheet-note" }, `Đọc được ${count(sheet.rows.length)} dòng. Kiểu của từng cột được đoán theo dữ liệu và đổi lại được ở đây.`),
      h(
        "div",
        { class: "table-wrap" },
        h(
          "table",
          { class: "sheet-columns" },
          h("thead", {}, h("tr", {}, ["Lấy", "Tên trường", "Kiểu", "Giá trị đầu tiên"].map((name) => h("th", { scope: "col" }, name)))),
          h("tbody", {}, columns.map(columnRow)),
        ),
      ),
      h("div", { class: "actions sheet-actions" }, button(busy ? "Đang tạo bảng…" : `Tạo bảng có ${count(sheet.rows.length)} dòng`, make, { disabled: busy || used === 0 || sheet.rows.length > MOST })),
    ];
  }

  const opener = filePicker("excel-tao-bang", "Chọn file", (files) => read(files), { accept: ".xlsx,.csv" });
  const view = live(() =>
    h(
      "div",
      {},
      panel(
        "Tạo bảng từ Excel",
        [
          problem ? notice("error", problem) : null,
          h("p", { class: "lead" }, "Chọn file .xlsx hoặc .csv có dòng đầu là tên cột. Mỗi cột thành một trường, các dòng được thêm vào bảng khi phát hành."),
          h("div", { class: "actions", "data-key": "chon-file" }, opener.node, chosen ? h("span", { class: "muted" }, chosen.file.name) : null),
          chosen ? details() : null,
        ],
        { tools: button("Hủy", cancel, { kind: "secondary" }) },
      ),
    ),
  );
  return view;
}
