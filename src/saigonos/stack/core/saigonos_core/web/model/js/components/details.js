// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { facts } from "../../../shared/js/components/panel.js";
import { shown } from "../utils/values.js";

export const NOTHING = "Chưa có";

// Các giá trị của một dòng, đoạn văn dài đứng riêng ở cuối
export function details(model, fields, row) {
  const short = fields.filter((field) => field.type !== "long_text");
  const long = fields.filter((field) => field.type === "long_text" && row[field.name]);
  return [
    short.length > 0 ? facts(short.map((field) => [field.title, shown(model, field, row, true) ?? h("span", { class: "muted" }, NOTHING)])) : null,
    long.map((field) => h("div", { class: "passage" }, h("h3", {}, field.title), h("p", {}, row[field.name]))),
  ];
}
