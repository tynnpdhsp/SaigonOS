// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { link } from "../../../shared/js/components/link.js";
import { tag } from "../../../shared/js/components/panel.js";
import { moment } from "../../../shared/js/utils/format.js";
import { dayText } from "./days.js";
import { alias } from "./model.js";
import { numberText } from "./numbers.js";

const HIDDEN = "Không có quyền xem";
const NUMERIC = new Set(["integer", "number", "date", "datetime"]);

export const isNumeric = (field) => NUMERIC.has(field.type);

function reference(model, field, row, detailed) {
  const target = model.entity(field.entity);
  const found = row[alias(field)];
  if (!found) {
    return HIDDEN;
  }
  const place = link(target.path(found.id), target.nameOf(found));
  const code = detailed ? target.codeOf(found) : null;
  return code === null ? place : [place, h("span", { class: "code" }, String(code))];
}

export function shown(model, field, row, detailed = false) {
  const value = row[field.name];
  if (value === null || value === undefined) {
    return null;
  }
  switch (field.type) {
    case "integer":
    case "number":
      return numberText(value);
    case "boolean":
      return value ? "Có" : "Không";
    case "date":
      return dayText(value);
    case "datetime":
      return moment(value);
    case "choice": {
      const choice = field.choices.find((item) => item.value === value);
      return tag(choice?.title ?? value, choice?.color ?? "gray");
    }
    case "reference":
      return reference(model, field, row, detailed);
    default:
      return value;
  }
}
