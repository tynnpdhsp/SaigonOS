// SPDX-License-Identifier: Apache-2.0
import { plain } from "../../../shared/js/utils/names.js";
import { STATE } from "./flow.js";
import { dayOf, defaultOf, HOUR, workday } from "./moments.js";
import { logOf } from "./turns.js";

const COUNT = 8;
const DAY = 86_400_000;
const EACH = 3;
const PEOPLE = [
  ...["Nguyễn Thu Hà", "Trần Minh Anh", "Lê Quốc Đạt", "Phạm Gia Bảo", "Đỗ Thanh Tâm", "Vũ Hoài Nam", "Bùi Khánh Linh", "Hồ Đăng Khoa"],
  ...["Đặng Ngọc Mai", "Hoàng Tuấn Kiệt", "Ngô Phương Thảo", "Dương Quang Huy", "Lý Hải Yến", "Phan Đức Long", "Trịnh Bảo Châu", "Mai Xuân Phúc"],
];
const UNITS = ["Phòng Kế toán", "Phòng Hành chính", "Phòng Kỹ thuật"];
const FILES = [
  ["bien-ban.pdf", "application/pdf", 184_320],
  ["danh-sach.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", 24_576],
];
const PLACES = ["Tầng 1, nhà A", "Tầng 2, nhà A", "Tầng 3, nhà B", "Tầng 1, nhà C"];
const NOTES = [
  "Đã trao đổi qua điện thoại, chờ xác nhận bằng văn bản.",
  "Cần bổ sung giấy tờ trước khi thực hiện.",
  "Đã kiểm tra, không có vấn đề gì.",
  "Ưu tiên xử lý trong tuần này.",
];
const SUBJECTS = ["Họp giao ban tháng", "Rà soát hồ sơ lưu trữ", "Bảo trì máy in tầng 2", "Chuẩn bị hội nghị cuối năm", "Cập nhật danh bạ đơn vị", "Kiểm kê tài sản", "Tập huấn an toàn thông tin", "Sửa mái che nhà xe"];
const WHOLE = [12, 5, 30, 8, 20, 3, 15, 10];
const MONEY = [1_500_000, 320_000, 5_400_000, 780_000, 12_900_000, 2_150_000, 450_000, 8_600_000];
const DAYS = [-2, 5, -14, 12, -30, 1, -7, 21];
const TIMES = ["08:30", "14:00", "09:15", "15:45"];
const LATER = / (ket thuc|den luc|den ngay|den gio|tra|xong|hoan thanh) /;
const COMPUTED = new Set(["code", "formula", "rollup"]);

const SHIFT = /^([+-]?\d+)(?: (\d\d:\d\d))?$/;
const YEAR = /^year([+-]\d+)?$/;

const pick = (list, index) => list[index % list.length];

// Mỗi vai trò có từ ba người, mỗi đơn vị có đủ các vai trò để thử được bước cần nhiều người duyệt và quyền theo đơn vị
export function castOf(roles) {
  const size = Math.min(Math.max(roles.length * EACH, COUNT), PEOPLE.length);
  return PEOPLE.slice(0, size).map((name, index) => ({
    id: `nguoi-${index + 1}`,
    full_name: name,
    unit: pick(UNITS, Math.max(0, Math.floor((index - 1) / roles.length))),
    roles: roles.length > size ? roles.filter((_, place) => place % size === index) : [pick(roles, index)],
  }));
}

function makers(entity, entities, cast) {
  const { access } = entity.part_of ? entities.find((item) => item.name === entity.part_of) : entity;
  const roles = new Set(access.filter((rule) => rule.allow.includes("create")).flatMap((rule) => rule.roles));
  const found = cast.filter((person) => person.roles.some((role) => roles.has(role)));
  return found.length > 0 ? found : cast;
}

function someone(field, index, cast) {
  const known = cast.filter((person) => !field.role || person.roles.includes(field.role));
  const [first, second] = [pick(known, index + 1), pick(known, index + 2)];
  return field.many ? [...new Set([first.id, second.id])] : first.id;
}

function initials(title) {
  const words = plain(title).split(/[^a-z0-9]+/).filter(Boolean);
  return words.map((word) => word[0]).join("").slice(0, 3).toUpperCase() || "A";
}

function textOf(entity, field, index) {
  const title = ` ${plain(field.title)} `;
  if (field.format === "url") {
    return `https://example.com/${initials(field.title).toLowerCase()}-${index + 1}`;
  }
  if (field.format === "email" || title.includes("email")) {
    return `${plain(pick(PEOPLE, index)).replaceAll(" ", ".")}@example.com`;
  }
  if (field.format === "phone" || / (dien thoai|sdt|so dt) /.test(title)) {
    return `0900 000 ${String(index + 1).padStart(3, "0")}`;
  }
  if (/ (ho va ten|ho ten|nguoi) /.test(title)) {
    return pick(PEOPLE, index);
  }
  if (/ (dia chi|vi tri|noi (o|lam|cap|giao|nhan)) /.test(title)) {
    return pick(PLACES, index);
  }
  if (/ (noi dung|tieu de|tom tat|cong viec|yeu cau) /.test(title)) {
    return pick(SUBJECTS, index);
  }
  if (field.unique && / (ma|so) /.test(title)) {
    return `${initials(entity.title)}-${String(index + 1).padStart(3, "0")}`;
  }
  return `${field.name === entity.label ? entity.title : field.title} ${index + 1}`;
}

function numberOf(field, index, now) {
  if (field.plain) {
    return new Date(now).getFullYear() + (index % 2);
  }
  const money = / (gia|tien|luong|phi|kinh phi) /.test(` ${plain(field.title)} `);
  const value = pick(money ? MONEY : WHOLE, index) + (field.unique ? index : 0);
  return Math.min(Math.max(value, field.min ?? 0), field.max ?? Infinity);
}

const sampleDay = (index, now, more = 0) => new Date(now + (pick(DAYS, index) + more) * DAY + 25_200_000).toISOString().slice(0, 10);

function hourOf(index, later) {
  const [hour, minute] = pick(TIMES, index).split(":");
  return `${String(Number(hour) + (later ? 2 : 0)).padStart(2, "0")}:${minute}`;
}

function fileOf(index) {
  const [name, type, size] = pick(FILES, index);
  return { id: `file-${index + 1}`, name, type, size };
}

function valueOf(entity, field, index, now, cast) {
  const later = LATER.test(` ${plain(field.title)} `);
  switch (field.type) {
    case "integer":
    case "number":
      return numberOf(field, index, now);
    case "boolean":
      return index % 3 !== 1;
    case "date":
      return sampleDay(index, now, later ? 2 : 0);
    case "datetime":
      return `${sampleDay(index, now)}T${hourOf(index, later)}:00+07:00`;
    case "time":
      return `${hourOf(index, later)}:00`;
    case "choice":
      return pick(field.choices, index).value;
    case "multi_choice":
      return [...new Set([index, index % 3 === 0 ? index + 1 : index].map((place) => pick(field.choices, place).value))];
    case "reference":
      return field.entity === entity.name ? null : field.many ? [(index % COUNT) + 1, ((index + 3) % COUNT) + 1] : (index % COUNT) + 1;
    case "long_text":
      return index % 2 === 0 || field.required ? pick(NOTES, index) : null;
    case "person":
      return someone(field, index, cast);
    case "file":
      return index % 3 === 0 || field.required ? [fileOf(index)] : null;
    default:
      return textOf(entity, field, index).slice(0, field.max_length);
  }
}

// Mẫu ghi ngày theo số ngày làm việc tính từ hôm nay, ví dụ "-3" hoặc "+1 08:30", để lúc nào mở ra cũng quanh hôm nay
function given(value, now) {
  const [, shift, time] = (typeof value === "string" && SHIFT.exec(value)) || [];
  if (shift) {
    const day = workday(Number(shift), dayOf(now));
    return time ? `${day}T${time}:00+07:00` : day;
  }
  const year = typeof value === "string" && YEAR.exec(value);
  return year ? Number(dayOf(now).slice(0, 4)) + Number(year[1] ?? 0) : value;
}

const DATED = new Set(["date", "datetime", "integer"]);

function placesIn(entity, parents) {
  if (!entity.part_of) {
    return Array.from({ length: COUNT }, () => ({}));
  }
  return Array.from({ length: parents }, (_, parent) => Array.from({ length: 1 + (parent % 3) }, (__, index) => ({ parent: parent + 1, position: index + 1 }))).flat();
}

function made(entity, now, parents, cast) {
  return placesIn(entity, parents).map((place, index) => ({
    ...place,
    ...Object.fromEntries(entity.fields.map((field) => [field.name, COMPUTED.has(field.type) ? null : valueOf(entity, field, index, now, cast)])),
  }));
}

function fitted(entity, rows, now, owners, cast) {
  const seen = {};
  return rows.map((row, index) => {
    const values = entity.fields.map((field) => {
      const needed = field.required && !COMPUTED.has(field.type);
      const unknown = field.type === "person" && [row[field.name] ?? []].flat().some((id) => !cast.some((person) => person.id === id && (!field.role || person.roles.includes(field.role))));
      if (unknown) {
        return [field.name, someone(field, index, cast)];
      }
      if (DATED.has(field.type) && field.name in row) {
        return [field.name, given(row[field.name], now)];
      }
      return [field.name, field.name in row ? row[field.name] : (defaultOf(field, pick(owners, index)) ?? (needed ? valueOf(entity, field, index, now, cast) : null))];
    });
    seen[row.parent] = (seen[row.parent] ?? 0) + 1;
    return { ...(entity.part_of ? { parent: row.parent, position: seen[row.parent] } : {}), ...Object.fromEntries(values) };
  });
}

function started({ workflow }, row, index, at) {
  if (!workflow) {
    return {};
  }
  return { [STATE]: row[STATE] ?? pick(workflow.states, index).name, state_at: at, due_at: null };
}

export function sampleTables(entities, samples = {}, now = Date.now(), cast = castOf(["mau.nhan-vien"])) {
  const tables = {};
  for (const entity of [...entities].sort((first, second) => Boolean(first.part_of) - Boolean(second.part_of))) {
    const owners = makers(entity, entities, cast);
    const rows = samples[entity.name] ? fitted(entity, samples[entity.name], now, owners, cast) : made(entity, now, tables[entity.part_of]?.length, cast);
    tables[entity.name] = rows.map((row, index) => {
      const sample = samples[entity.name]?.[index] ?? {};
      const person = cast.find((item) => item.id === sample.owner) ?? pick(owners, index);
      const made = sample.created_at ? Date.parse(given(sample.created_at, now)) : now - (rows.length - index) * DAY;
      const at = new Date(Math.min(made, now - HOUR)).toISOString();
      const state = started(entity, sample, index, at);
      return { id: index + 1, owner: person.id, owner_name: person.full_name, owner_unit: person.unit, created_at: at, updated_at: at, ...state, ...row };
    });
  }
  for (const entity of entities) {
    for (const field of entity.fields.filter((item) => item.entity)) {
      const last = tables[field.entity]?.length ?? 0;
      for (const row of tables[entity.name]) {
        const fit = (id) => (id > last ? ((id - 1) % last) + 1 : id);
        const ids = last === 0 ? [] : [...new Set([row[field.name] ?? []].flat().map(fit))];
        row[field.name] = ids.length === 0 ? null : field.many ? ids : ids[0];
      }
    }
  }
  return tables;
}

export function keptTables(entities, tables, samples, now = Date.now(), cast = undefined) {
  const fresh = sampleTables(entities, samples, now, cast);
  Object.assign(logOf(fresh), logOf(tables));
  for (const entity of entities.filter((item) => tables[item.name])) {
    fresh[entity.name] = tables[entity.name].map((row, index) => ({ ...(fresh[entity.name][index] ?? {}), ...row }));
  }
  return fresh;
}
