// SPDX-License-Identifier: Apache-2.0
import { MAKER, stateField } from "./types.js";

const PIECES = /"(?:[^"]|"")*"|\[[^\]]*\]|[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)?|[^"[a-z_]+|[\s\S]/g;
const NAME = /^[a-z_]/;
const LINKED = new Set(["multi_choice", "reference", "file"]);

export const FUNCTIONS = [
  { name: "IF", about: "IF(điều kiện, a, b) là a khi điều kiện đúng, ngược lại là b" },
  { name: "AND", about: "AND(a, b) đúng khi mọi điều kiện đúng" },
  { name: "OR", about: "OR(a, b) đúng khi có một điều kiện đúng" },
  { name: "NOT", about: "NOT(a) đảo một điều kiện" },
  { name: "EMPTY", about: "EMPTY(trường) đúng khi trường để trống" },
  { name: "ROUND", about: "ROUND(a, 2) làm tròn tới 2 chữ số thập phân" },
  { name: "ABS", about: "ABS(a) bỏ dấu âm" },
  { name: "MIN", about: "MIN(a, b) là số nhỏ nhất" },
  { name: "MAX", about: "MAX(a, b) là số lớn nhất" },
  { name: "DAYS", about: "DAYS(ngày sau, ngày trước) là số ngày ở giữa" },
  { name: "HOURS", about: "HOURS(lúc sau, lúc trước) là số giờ ở giữa" },
  { name: "YEAR", about: "YEAR(ngày) là năm" },
  { name: "MONTH", about: "MONTH(ngày) là tháng" },
  { name: "DAY", about: "DAY(ngày) là ngày trong tháng" },
  { name: "CONCAT", about: "CONCAT(a, b) ghép các giá trị thành chữ" },
];

export const mapNames = (text, change) => (text.match(PIECES) ?? []).map((piece) => (NAME.test(piece) ? change(piece) : piece)).join("");

export function operandsOf(manifest, entity, { except = null, links = true, maker = true } = {}) {
  const own = [...(entity.workflow ? [stateField(entity)] : []), ...entity.fields.filter((field) => field !== except && field.title), ...(maker ? [MAKER] : [])];
  const inside = links ? own.filter((field) => field.entity && !field.many) : [];
  const found = [
    ...own.map((field) => ({ name: field.name, title: field.title, field, entity })),
    ...inside.flatMap((link) => {
      const target = manifest.entities.find((item) => item.name === link.entity);
      const fields = [...(target?.workflow ? [stateField(target)] : []), ...(target?.fields.filter((field) => field.title && !LINKED.has(field.type)) ?? [])];
      return fields.map((field) => ({ name: `${link.name}.${field.name}`, title: `${link.title}.${field.title}`, field, entity: target }));
    }),
  ];
  const times = Map.groupBy(found, ({ title }) => plainTitle(title));
  return found.map((item) => (times.get(plainTitle(item.title)).length > 1 ? { ...item, title: `${item.title} (${item.name})` } : item));
}

const plainTitle = (title) => title.trim().toLowerCase().replace(/\s+/g, " ");

export function shownFormula(text, operands) {
  return mapNames(text ?? "", (name) => {
    const found = operands.find((item) => item.name === name);
    return found ? `[${found.title}]` : name;
  });
}

export function storedFormula(text, operands) {
  const nameOf = (title) => operands.find((item) => plainTitle(item.title) === plainTitle(title))?.name;
  return (text.match(PIECES) ?? []).map((piece) => (piece.startsWith("[") ? (nameOf(piece.slice(1, -1)) ?? piece) : piece)).join("");
}

export function bracketed(text, operands) {
  const titles = operands.map((item) => item.title).sort((first, second) => second.length - first.length);
  const escaped = titles.map((title) => title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (escaped.length === 0) {
    return text;
  }
  const loose = new RegExp(`("(?:[^"]|"")*"|\\[[^\\]]*\\])|(?<![\\p{L}\\p{N}_.])(${escaped.join("|")})(?![\\p{L}\\p{N}_])`, "giu");
  return text.replace(loose, (whole, kept) => kept ?? `[${whole}]`);
}
