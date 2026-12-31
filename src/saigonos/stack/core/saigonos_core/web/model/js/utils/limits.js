// SPDX-License-Identifier: Apache-2.0
import { dayText } from "../../../shared/js/utils/days.js";
import { moment } from "../../../shared/js/utils/format.js";
import { measured } from "../../../shared/js/utils/numbers.js";
import { choicesOf } from "./groups.js";
import { periodOf } from "./periods.js";

const SIGNS = { gte: "từ", lte: "đến", gt: "trên", lt: "dưới", neq: "khác", out: "khác" };
const IN_TIME = { gte: "từ", lte: "đến", gt: "sau", lt: "trước", neq: "khác" };

// Câu đọc được của một bộ lọc, ví dụ Ngày mua: tháng này
export function limitTitle(entity, [name, op, value], nameFor = () => null) {
  const field = entity.shown(name);
  const kind = entity.kindAt(name);
  if (op === "null" || op === "set") {
    return `${field.title}: ${op === "set" ? "có giá trị" : "để trống"}`;
  }
  if (op === "during") {
    return `${field.title}: ${periodOf(value).title.toLowerCase()}`;
  }
  const shown = [value].flat().map((item) => {
    if (kind === "person" || kind === "people" || kind === "link" || kind === "links") {
      return item === "me" ? "tôi" : (nameFor(name, item) ?? "đã chọn");
    }
    const choice = choicesOf(field)?.find((other) => String(other.value) === String(item));
    if (choice) {
      return choice.title;
    }
    if (kind === "date" || kind === "datetime") {
      return item === "today" ? "hôm nay" : item === "now" ? "lúc này" : item.length === 10 ? dayText(item) : moment(item);
    }
    return kind === "number" ? measured(Number(item), field.unit, field.plain) : String(item);
  });
  const sign = (kind === "date" || kind === "datetime" ? IN_TIME : SIGNS)[op];
  return `${field.title}: ${sign ? `${sign} ` : ""}${shown.join(", ")}`;
}

export const sameLimit = (first, second) => JSON.stringify(first) === JSON.stringify(second);
