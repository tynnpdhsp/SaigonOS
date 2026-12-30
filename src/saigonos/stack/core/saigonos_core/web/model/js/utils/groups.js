// SPDX-License-Identifier: Apache-2.0
import { fromLocal } from "../../../shared/js/utils/format.js";
import { isMoment } from "./filters.js";
import { kindOf } from "./model.js";
import { bucketText, span } from "./periods.js";
import { valueText } from "./values.js";

export const NOTHING = "Chưa có";
const ORDER = new Intl.Collator("vi", { numeric: true });

export const eachOf = (entity, side) => (isMoment(entity.kindAt(side.field)) ? (side.each ?? "month") : null);
export const choicesOf = (field) => (field.type === "boolean" ? [{ value: true, title: "Có" }, { value: false, title: "Không" }] : (field.choices ?? null));

// Bộ lọc lấy đúng các dòng của một nhóm
export function limitsFor(entity, side, key) {
  const { field } = side;
  if (key === null) {
    return [[field, "null", null]];
  }
  const each = eachOf(entity, side);
  if (!each) {
    return [[field, "eq", key]];
  }
  const start = (day) => (entity.kindAt(field) === "datetime" ? fromLocal(`${day}T00:00`) : day);
  const [first, next] = span(each, key);
  return [
    [field, "gte", start(first)],
    [field, "lt", start(next)],
  ];
}

export function titleOf(entity, side, key, names = {}) {
  if (key === null) {
    return NOTHING;
  }
  const field = entity.shown(side.field);
  const each = eachOf(entity, side);
  if (each) {
    return bucketText(each, key);
  }
  if (field.entity || field.type === "person") {
    return names[key] ?? "Không có quyền xem";
  }
  const choice = choicesOf(field)?.find((item) => item.value === key);
  return choice ? choice.title : valueText(field, key);
}

// Thứ tự của các nhóm: theo lựa chọn đã khai, theo ngày, theo tên, còn dòng chưa có giá trị thì đứng cuối
export function inOrder(entity, side, keys, titleFor) {
  const choices = choicesOf(entity.shown(side.field))?.map((choice) => choice.value);
  const numeric = kindOf(entity.shown(side.field)) === "number";
  const rank = (first, second) => {
    if (first === null || second === null) {
      return Number(first === null) - Number(second === null);
    }
    if (choices) {
      return choices.indexOf(first) - choices.indexOf(second);
    }
    return eachOf(entity, side) || numeric ? (first < second ? -1 : 1) : ORDER.compare(titleFor(first), titleFor(second));
  };
  return keys.toSorted(rank);
}

// Các lựa chọn mà bộ lọc của màn hình cho phép có dòng
export function choicesIn(entity, { by, where }) {
  const limits = where.filter(({ field }) => field === by.field);
  return entity.shown(by.field).choices.filter(({ value }) => limits.every(({ op, value: wanted }) => (op === "=" ? [wanted].flat().includes(value) : op !== "!=" || ![wanted].flat().includes(value))));
}
