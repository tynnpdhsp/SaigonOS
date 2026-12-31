// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { link, outside } from "../../../shared/js/components/link.js";
import { tag } from "../../../shared/js/components/panel.js";
import { dayText } from "../../../shared/js/utils/days.js";
import { moment } from "../../../shared/js/utils/format.js";
import { paired } from "../../../shared/js/utils/names.js";
import { measured } from "../../../shared/js/utils/numbers.js";
import { fileList } from "../components/files.js";
import { alias, kindOf, nameOf } from "./model.js";

const HIDDEN = "Không có quyền xem";
const SHOWN = 3;
const NUMERIC = new Set(["number", "date", "datetime", "time"]);
const CONTACTS = {
  email: (value) => h("a", { href: `mailto:${value}`, class: "text-link" }, value),
  phone: (value) => h("a", { href: `tel:${value.replace(/[^+\d]/g, "")}`, class: "text-link" }, value),
  url: (value) => outside(value, value.replace(/^https?:\/\//, "").replace(/\/$/, "")),
};

export const isNumeric = (field) => NUMERIC.has(kindOf(field));

function chosenRow(target, found, detailed) {
  const place = target.whole ? target.nameOf(found) : link(target.path(found.id), paired(target.nameOf(found)));
  const code = detailed ? target.codeOf(found) : null;
  return code === null ? place : [place, h("span", { class: "code" }, String(code))];
}

function reference(model, field, row, detailed) {
  const target = model.entity(field.entity);
  const found = [row[alias(field)] ?? []].flat();
  if (found.length === 0) {
    return HIDDEN;
  }
  if (!field.many) {
    return chosenRow(target, found[0], detailed);
  }
  const seen = detailed ? found : found.slice(0, SHOWN);
  const left = row[field.name].length - seen.length;
  const more = left > 0 ? h("li", { class: "muted" }, detailed ? `${left} dòng không có quyền xem` : `và ${left} dòng khác`) : null;
  return h("ul", { class: detailed ? "linked" : "linked linked-short" }, seen.map((item) => h("li", {}, chosenRow(target, item, detailed))), more);
}

function chosen(field, value) {
  const choice = field.choices.find((item) => item.value === value);
  return tag(choice?.title ?? value, choice?.color ?? "gray");
}

export function valueText(field, value) {
  switch (kindOf(field)) {
    case "number":
      return measured(value, field.unit, field.plain);
    case "boolean":
      return value ? "Có" : "Không";
    case "date":
      return dayText(value);
    case "datetime":
      return moment(value);
    case "time":
      return value.slice(0, 5);
    default:
      return String(value);
  }
}

export function shown(model, field, row, detailed = false) {
  const value = row[field.name] ?? null;
  if (value === null) {
    return null;
  }
  switch (field.type) {
    case "choice":
      return chosen(field, value);
    case "multi_choice":
      return h("span", { class: "tags" }, field.choices.filter((choice) => value.includes(choice.value)).map((choice) => chosen(field, choice.value)));
    case "reference":
      return reference(model, field, row, detailed);
    case "person":
      return row[nameOf(field)] ?? "Không rõ";
    case "file":
      return detailed ? fileList(value) : `${value.length} file`;
    default:
      return field.format ? CONTACTS[field.format](value) : valueText(field, value);
  }
}
