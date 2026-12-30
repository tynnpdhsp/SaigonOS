// SPDX-License-Identifier: Apache-2.0
import { inner } from "./model.js";
import { numberText } from "./numbers.js";

const RULE = /constraint "([^"]+)"/;
const COLUMN = /column "([^"]+)"/;
const FORMATS = {
  email: "Hãy nhập địa chỉ email, ví dụ ten@example.com.",
  phone: "Hãy nhập số điện thoại, ví dụ 0900 000 001.",
  url: "Hãy nhập đường dẫn bắt đầu bằng https://.",
};
const MESSAGES = {
  unique: () => "Giá trị này đã được dùng.",
  ref: () => "Lựa chọn này không còn nữa. Hãy chọn lại.",
  text: () => "Giá trị trống hoặc dài hơn mức cho phép.",
  format: ({ format }) => FORMATS[format],
  range: () => "Giá trị nằm ngoài khoảng cho phép.",
  scale: ({ decimals }) => tooManyDecimals(decimals),
  choice: () => "Hãy chọn một giá trị trong danh sách.",
  files: ({ many }) => (many ? "Trường này nhận tối đa 20 file." : "Trường này chỉ nhận một file."),
};
const NEEDED = "Hãy nhập giá trị.";
const NOT_ALLOWED = "Tài khoản không có quyền thực hiện việc này.";
const OWN_WORDS = "Vai trò của bạn";
const IN_USE = "Dữ liệu này đang được dùng ở nơi khác nên chưa xóa được.";
const BROKEN = new Set(["23505", "23514", "23P01"]);

export function tooManyDecimals(decimals) {
  return decimals === 0 ? "Hãy nhập một số không có phần thập phân." : `Phần thập phân có tối đa ${numberText(decimals)} chữ số.`;
}

export const formatProblem = (format) => FORMATS[format];

function fieldRule(entity, name) {
  for (const field of entity.fields) {
    const start = `${entity.name}_${field.name}_`;
    if (name.startsWith(start) && name.slice(start.length) in MESSAGES) {
      return { entity, field, text: MESSAGES[name.slice(start.length)](field) };
    }
  }
  const rule = entity.rules.find((item) => name === `${entity.name}_${item.name}_rule`);
  return rule ? { entity, field: null, text: rule.message } : null;
}

function ruleOf(model, name) {
  for (const entity of model.entities) {
    const found = name && fieldRule(entity, name);
    if (found) {
      return found;
    }
  }
  return null;
}

function placed(rule, entity) {
  if (rule.entity === entity || rule.field === null) {
    return { field: rule.field, text: rule.text };
  }
  return { field: null, text: `${rule.entity.title}, ${inner(rule.field.title)}: ${inner(rule.text)}` };
}

function missing(message, model, entity) {
  const owner = model.entities.find((item) => message.includes(`relation "${item.name}"`)) ?? entity;
  const field = owner.field(COLUMN.exec(message)?.[1]);
  return field ? placed({ entity: owner, field, text: NEEDED }, entity) : { field: null, text: message };
}

export function explained(error, model, entity) {
  const { code, message = "" } = error.data ?? {};
  if (code === "42501") {
    return { field: null, text: message.startsWith(OWN_WORDS) ? message : NOT_ALLOWED };
  }
  if (code === "23502") {
    return missing(message, model, entity);
  }
  const [, name] = RULE.exec(message) ?? [];
  const rule = ruleOf(model, name);
  if (code === "23503" && message.startsWith("update or delete")) {
    return { field: null, text: rule ? `Dữ liệu này đang được dùng ở phần ${inner(rule.entity.title)} nên chưa xóa được.` : IN_USE };
  }
  if (rule) {
    return placed(rule, entity);
  }
  if ((code === "23503" || BROKEN.has(code)) && name) {
    return { field: null, text: `Dữ liệu không đạt quy tắc ${name} của ứng dụng.` };
  }
  return { field: null, text: error.message };
}
