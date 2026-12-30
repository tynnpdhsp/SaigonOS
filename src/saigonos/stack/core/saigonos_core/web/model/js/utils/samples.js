// SPDX-License-Identifier: Apache-2.0
import { plain } from "../../../shared/js/utils/names.js";

export const ME = { id: "toi", name: "Trần Minh Anh" };
const OTHER = { id: "nguoi-khac", name: "Lê Quốc Đạt" };
const COUNT = 8;
const DAY = 86_400_000;
const PEOPLE = ["Nguyễn Thu Hà", "Trần Minh Anh", "Lê Quốc Đạt", "Phạm Gia Bảo", "Đỗ Thanh Tâm", "Vũ Hoài Nam", "Bùi Khánh Linh", "Hồ Đăng Khoa"];
const PLACES = ["Tầng 1, nhà A", "Tầng 2, nhà A", "Tầng 3, nhà B", "Tầng 1, nhà C"];
const NOTES = [
  "Đã trao đổi qua điện thoại, chờ xác nhận bằng văn bản.",
  "Cần bổ sung giấy tờ trước khi thực hiện.",
  "Đã kiểm tra, không có vấn đề gì.",
  "Ưu tiên xử lý trong tuần này.",
];
const WHOLE = [12, 5, 30, 8, 20, 3, 15, 10];
const MONEY = [1_500_000, 320_000, 5_400_000, 780_000, 12_900_000, 2_150_000, 450_000, 8_600_000];
const DAYS = [-2, 5, -14, 12, -30, 1, -7, 21];

const pick = (list, index) => list[index % list.length];

function initials(title) {
  const words = plain(title).split(/[^a-z0-9]+/).filter(Boolean);
  return words.map((word) => word[0]).join("").slice(0, 3).toUpperCase() || "A";
}

function textOf(entity, field, index) {
  const title = ` ${plain(field.title)} `;
  if (title.includes("email")) {
    return `${plain(pick(PEOPLE, index)).replaceAll(" ", ".")}@example.com`;
  }
  if (/ (dien thoai|sdt|so dt) /.test(title)) {
    return `0900 000 ${String(index + 1).padStart(3, "0")}`;
  }
  if (/ (ho va ten|ho ten|nguoi) /.test(title)) {
    return pick(PEOPLE, index);
  }
  if (/ (dia chi|vi tri|noi) /.test(title)) {
    return pick(PLACES, index);
  }
  if (field.unique && / (ma|so) /.test(title)) {
    return `${initials(entity.title)}-${String(index + 1).padStart(3, "0")}`;
  }
  return `${field.name === entity.label ? entity.title : field.title} ${index + 1}`;
}

function numberOf(field, index) {
  const money = / (gia|tien|luong|phi|kinh phi) /.test(` ${plain(field.title)} `);
  const value = pick(money ? MONEY : WHOLE, index) + (field.unique ? index : 0);
  return Math.min(Math.max(value, field.min ?? 0), field.max ?? Infinity);
}

function dayOf(index, now) {
  return new Date(now + pick(DAYS, index) * DAY + 25_200_000).toISOString().slice(0, 10);
}

function valueOf(entity, field, index, now) {
  switch (field.type) {
    case "integer":
    case "number":
      return numberOf(field, index);
    case "boolean":
      return index % 3 !== 1;
    case "date":
      return dayOf(index, now);
    case "datetime":
      return `${dayOf(index, now)}T${pick(["08:30", "14:00", "09:15", "15:45"], index)}:00+07:00`;
    case "choice":
      return pick(field.choices, index).value;
    case "reference":
      return field.entity === entity.name ? null : (index % COUNT) + 1;
    case "long_text":
      return index % 2 === 0 || field.required ? pick(NOTES, index) : null;
    default:
      return textOf(entity, field, index).slice(0, field.max_length);
  }
}

function made(entity, now) {
  return Array.from({ length: COUNT }, (_, index) => Object.fromEntries(entity.fields.map((field) => [field.name, valueOf(entity, field, index, now)])));
}

function fitted(entity, rows, now) {
  return rows.map((row, index) =>
    Object.fromEntries(
      entity.fields.map((field) => [field.name, field.name in row ? row[field.name] : field.required ? valueOf(entity, field, index, now) : null]),
    ),
  );
}

export function sampleTables(entities, given = {}, now = Date.now()) {
  const tables = {};
  for (const entity of entities) {
    const rows = given[entity.name] ? fitted(entity, given[entity.name], now) : made(entity, now);
    tables[entity.name] = rows.map((row, index) => {
      const person = index % 3 === 1 ? OTHER : ME;
      const at = new Date(now - (rows.length - index) * DAY).toISOString();
      return { id: index + 1, owner: person.id, owner_name: person.name, created_at: at, updated_at: at, ...row };
    });
  }
  for (const entity of entities) {
    for (const field of entity.fields.filter((item) => item.entity)) {
      const last = tables[field.entity]?.length ?? 0;
      for (const row of tables[entity.name]) {
        if (row[field.name] > last) {
          row[field.name] = last === 0 ? null : ((row[field.name] - 1) % last) + 1;
        }
      }
    }
  }
  return tables;
}

export function keptTables(entities, tables, given, now = Date.now()) {
  const fresh = sampleTables(entities, given, now);
  for (const entity of entities.filter((item) => tables[item.name])) {
    fresh[entity.name] = tables[entity.name].map((row, index) => ({ ...(fresh[entity.name][index] ?? {}), ...row }));
  }
  return fresh;
}
