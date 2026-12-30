// SPDX-License-Identifier: Apache-2.0
import { paired } from "../utils/names.js";
import { h } from "./dom.js";

export function table(headers, rows, empty) {
  if (rows.length === 0) {
    return h("p", { class: "empty" }, empty);
  }
  const head = headers.map((header) =>
    header instanceof HTMLTableCellElement ? header : h("th", { scope: "col", class: header[1] }, paired(header[0])),
  );
  return h(
    "div",
    { class: "table-wrap" },
    h("table", {}, h("thead", {}, h("tr", {}, head)), h("tbody", {}, rows)),
  );
}

export function row(...cells) {
  return h(
    "tr",
    {},
    cells.map((cell) => (cell instanceof HTMLTableCellElement ? cell : h("td", {}, cell))),
  );
}

export function lines(main, sub) {
  return [h("div", { class: "cell-main" }, main), sub ? h("div", { class: "cell-sub" }, sub) : null];
}
