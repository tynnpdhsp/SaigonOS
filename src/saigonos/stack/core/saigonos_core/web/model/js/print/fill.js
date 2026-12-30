// SPDX-License-Identifier: Apache-2.0
import { dayText } from "../../../shared/js/utils/days.js";
import { moment } from "../../../shared/js/utils/format.js";
import { cellText } from "../utils/cells.js";
import { alias, kindOf, nameOf } from "../utils/model.js";
import { dayOf, today } from "../utils/moments.js";
import { isNumeric } from "../utils/values.js";
import { inWords } from "../utils/words.js";

export const PLACE = /\{([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)?)(?::(chu|ngay))?\}/g;
const BLANK = "…………";
export const ORDER = "STT";
const STEPS = ["Thời gian", "Người thực hiện", "Việc đã làm", "Ý kiến"];
const SYSTEM = "Hệ thống";

function valueAt(model, entity, row, path, spelled) {
  const [name, inside] = path.split(".");
  const own = entity.shown(name);
  const linked = inside ? model.entity(own.entity) : null;
  const field = linked ? linked.shown(inside) : own;
  const source = linked ? (row[alias(own)] ?? {}) : row;
  const value = source[field.name] ?? null;
  if (value === null) {
    return BLANK;
  }
  if (spelled === "ngay") {
    return dayText(dayOf(value));
  }
  if (spelled) {
    return inWords(Number(value), field.unit);
  }
  return field.type === "person" ? (source[nameOf(field)] ?? BLANK) : (cellText(model, field, source) ?? BLANK);
}

export const filled = (model, entity, row, text) => (text ?? "").replace(PLACE, (_, path, spelled) => valueAt(model, entity, row, path, spelled));

// Ngày viết theo thể thức văn bản: ngày dưới 10 và tháng 1, tháng 2 có thêm số 0
function dayLine(place, day) {
  const [year, month, date] = day.split("-");
  const text = `ngày ${date} tháng ${Number(month) < 3 ? month : Number(month)} năm ${year}`;
  return place ? `${place}, ${text}` : `${text.charAt(0).toUpperCase()}${text.slice(1)}`;
}

function linesTable(model, part, rows, columns) {
  const fields = columns.length > 0 ? columns.map((name) => part.shown(name)) : part.fields.filter((field) => field.type !== "file");
  const right = fields.map((field) => isNumeric(field) && kindOf(field) === "number");
  return {
    kind: "table",
    headers: [ORDER, ...fields.map((field) => field.title)],
    aligns: ["center", ...right.map((number) => (number ? "right" : "left"))],
    rows: rows.map((row, index) => [String(index + 1), ...fields.map((field) => cellText(model, field, row) ?? "")]),
  };
}

function stepsTable(steps) {
  const rows = steps.map(({ at, actor, on_behalf: other, title, to_title: target, note }) => [moment(at).replaceAll("\u00a0", " "), other ? `${actor ?? SYSTEM} thay ${other}` : (actor ?? SYSTEM), target ? `${title}, chuyển sang ${target}` : title, note ?? ""]);
  return { kind: "table", headers: STEPS, aligns: ["left", "left", "left", "left"], widths: [17, 22, 36, 25], rows };
}

// Nội dung của văn bản sau khi điền, dùng chung cho trang in và file Word
export function documentOf(model, entity, row, print, { lines, steps }) {
  const fill = (text) => filled(model, entity, row, text);
  const parts = {
    head({ over, agency, number, place, date }) {
      const value = date ? (row[date] ?? null) : today();
      const day = value === null ? null : value.length === 10 ? value : dayOf(value);
      return { kind: "head", over: fill(over), agency: fill(agency), number: fill(number), date: place || date ? (day ? dayLine(fill(place), day) : BLANK) : "" };
    },
    title: ({ text, sub }) => ({ kind: "title", text: fill(text), sub: fill(sub) }),
    text: ({ text, align = "justify", bold, italic }) => ({ kind: "text", lines: fill(text).split("\n"), align, bold, italic }),
    lines: ({ table, columns }) => linesTable(model, model.entity(table), lines[table] ?? [], columns),
    steps: () => stepsTable(steps),
    signs: ({ receivers, signs }) => ({ kind: "signs", receivers: receivers.map(fill), signs: signs.map(({ title, note, name }) => ({ title: fill(title), note: fill(note), name: fill(name) })) }),
  };
  return { title: print.title, landscape: print.paper === "landscape", blocks: print.blocks.map((block) => parts[block.kind](block)) };
}
