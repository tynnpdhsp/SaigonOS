// SPDX-License-Identifier: Apache-2.0
import { link } from "../../../shared/js/components/link.js";
import { tag } from "../../../shared/js/components/panel.js";
import { moment } from "../../../shared/js/utils/format.js";
import { dayText } from "./days.js";
import { alias } from "./model.js";

const HIDDEN = "Không có quyền xem";
const numbers = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 20 });
const NUMERIC = new Set(["integer", "number", "date", "datetime"]);

export const isNumeric = (field) => NUMERIC.has(field.type);

function reference(model, field, row) {
  const target = model.entity(field.entity);
  const found = row[alias(field)];
  return found ? link(target.path(found.id), target.nameOf(found)) : HIDDEN;
}

export function shown(model, field, row) {
  const value = row[field.name];
  if (value === null || value === undefined) {
    return null;
  }
  switch (field.type) {
    case "integer":
    case "number":
      return numbers.format(value);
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
      return reference(model, field, row);
    default:
      return value;
  }
}
