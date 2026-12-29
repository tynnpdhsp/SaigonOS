// SPDX-License-Identifier: Apache-2.0
import { inner } from "./model.js";

const RULE = /constraint "([^"]+)"/;
const COLUMN = /column "([^"]+)"/;
const MESSAGES = {
  unique: "Giá trị này đã được dùng.",
  ref: "Lựa chọn này không còn nữa. Hãy chọn lại.",
  text: "Giá trị trống hoặc dài hơn mức cho phép.",
  range: "Giá trị nằm ngoài khoảng cho phép.",
  choice: "Hãy chọn một giá trị trong danh sách.",
};
const NEEDED = "Hãy nhập giá trị.";
const NOT_ALLOWED = "Tài khoản không có quyền thực hiện việc này.";
const IN_USE = "Dữ liệu này đang được dùng ở nơi khác nên chưa xóa được.";

function ruleOf(model, name) {
  for (const entity of model.entities) {
    for (const field of entity.fields) {
      const start = `${entity.name}_${field.name}_`;
      if (name?.startsWith(start) && name.slice(start.length) in MESSAGES) {
        return { entity, field, kind: name.slice(start.length) };
      }
    }
  }
  return null;
}

export function explained(error, model, entity) {
  const { code, message } = error.data ?? {};
  if (code === "42501") {
    return { field: null, text: NOT_ALLOWED };
  }
  if (code === "23502") {
    const field = entity.field(COLUMN.exec(message)?.[1]);
    return field ? { field, text: NEEDED } : { field: null, text: error.message };
  }
  if (code === "23503" || code === "23505" || code === "23514") {
    const [, name] = RULE.exec(message) ?? [];
    const rule = ruleOf(model, name);
    if (code === "23503" && message.startsWith("update or delete")) {
      const place = rule ? `${rule.entity.title}` : null;
      return { field: null, text: place ? `Dữ liệu này đang được dùng ở phần ${inner(place)} nên chưa xóa được.` : IN_USE };
    }
    if (rule && rule.entity === entity) {
      return { field: rule.field, text: MESSAGES[rule.kind] };
    }
    return { field: null, text: `Dữ liệu không đạt quy tắc ${name} của ứng dụng.` };
  }
  return { field: null, text: error.message };
}
