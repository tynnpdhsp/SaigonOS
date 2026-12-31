// SPDX-License-Identifier: Apache-2.0
export const TYPES = [
  { type: "text", title: "Chữ ngắn", about: "Tên, tiêu đề, email" },
  { type: "long_text", title: "Đoạn văn", about: "Mô tả, ghi chú nhiều dòng" },
  { type: "integer", title: "Số nguyên", about: "Số lượng, số thứ tự" },
  { type: "number", title: "Số thập phân", about: "Giá tiền, diện tích, tỷ lệ" },
  { type: "choice", title: "Chọn một", about: "Trạng thái, loại, mức độ" },
  { type: "multi_choice", title: "Chọn nhiều", about: "Nhãn, thiết bị cần dùng" },
  { type: "boolean", title: "Có hoặc không", about: "Đã xử lý, còn sử dụng" },
  { type: "date", title: "Ngày", about: "Ngày mua, hạn nộp" },
  { type: "datetime", title: "Ngày và giờ", about: "Lúc bắt đầu, lúc kết thúc" },
  { type: "time", title: "Giờ", about: "Giờ mở cửa, giờ giao hàng" },
  { type: "person", title: "Người", about: "Người duyệt, người phụ trách" },
  { type: "file", title: "File đính kèm", about: "Ảnh, hợp đồng, biên bản" },
  { type: "reference", title: "Liên kết bảng khác", about: "Thiết bị thuộc phòng nào" },
  { type: "code", title: "Mã tự tăng", about: "Số phiếu DN-2026-0001", computed: true },
  { type: "formula", title: "Công thức", about: "Thành tiền, số ngày nghỉ", computed: true },
  { type: "rollup", title: "Tính từ bảng khác", about: "Tổng tiền, số lần mượn", computed: true },
];
export const COLORS = [
  { color: "gray", title: "Xám" },
  { color: "blue", title: "Xanh dương" },
  { color: "green", title: "Xanh lá" },
  { color: "gold", title: "Vàng" },
  { color: "red", title: "Đỏ" },
];
export const FORMATS = [
  { value: "", title: "Chữ bất kỳ" },
  { value: "email", title: "Email" },
  { value: "phone", title: "Số điện thoại" },
  { value: "url", title: "Đường dẫn" },
];
export const TAKES = [
  { value: "count", title: "Đếm số dòng" },
  { value: "sum", title: "Cộng" },
  { value: "avg", title: "Trung bình" },
  { value: "min", title: "Nhỏ nhất" },
  { value: "max", title: "Lớn nhất" },
];
export const NAMING = new Set(["text", "long_text", "code"]);
export const MAKER = { name: "owner", title: "Người tạo", type: "person" };
const TYPED = ["text", "long_text", "integer", "number", "boolean", "date", "datetime", "time"];
const ENTERED = [...TYPED, "choice", "multi_choice", "reference", "person", "file"];
const EVERY = [...ENTERED, "code", "formula", "rollup"];
const OPTIONS = {
  required: ENTERED,
  unique: ["text", "integer", "number", "date", "datetime", "time", "choice", "reference", "person"],
  max_length: ["text", "long_text"],
  format: ["text"],
  min: ["integer", "number"],
  max: ["integer", "number"],
  unit: ["integer", "number", "formula", "rollup"],
  decimals: ["number", "formula", "rollup"],
  plain: ["integer", "formula", "rollup"],
  choices: ["choice", "multi_choice"],
  default: [...TYPED, "choice", "person"],
  show_when: ENTERED,
  editors: ENTERED,
  viewers: EVERY,
  role: ["person"],
  many: ["file", "person", "reference"],
  at: ["code"],
  entity: ["reference"],
  pattern: ["code"],
  formula: ["formula"],
  rollup: ["rollup"],
};
const SAME_DEFAULT = [["text", "long_text"], ["integer", "number"]];
const WIDER = { text: ["long_text"], integer: ["number"] };
const KINDS = { long_text: "text", code: "text", choice: "text", integer: "number", reference: "link", multi_choice: "list" };

export const KIND_TITLES = { number: "số", text: "chữ", date: "ngày", datetime: "ngày giờ", time: "giờ", boolean: "có hoặc không" };
export const typeOf = (field) => field.type ?? "text";
export const typeTitle = (type) => TYPES.find((item) => item.type === type)?.title ?? type;
export const changesTo = (type) => [type, ...(WIDER[type] ?? [])];
export const takes = (type, option) => OPTIONS[option].includes(type);
export const isComputed = (field) => TYPES.find((item) => item.type === typeOf(field))?.computed ?? false;

export const stateField = ({ workflow }) => ({ name: "state", title: "Trạng thái", type: "choice", choices: workflow.states.filter((state) => state.title).map(({ name, title }) => ({ value: name, title })) });

export function keptOptions(field, type) {
  const old = typeOf(field);
  const shared = SAME_DEFAULT.some((pair) => pair.includes(old) && pair.includes(type));
  return Object.keys(OPTIONS).filter((option) => takes(old, option) && takes(type, option) && (option !== "default" || shared));
}

export function kindOf(entity, field, kinds) {
  const type = typeOf(field);
  if (type === "rollup" && field.rollup?.take === "count") {
    return "number";
  }
  if (type === "reference" && field.many) {
    return "links";
  }
  return type === "formula" || type === "rollup" ? (kinds[`${entity.name}.${field.name}`] ?? "number") : (KINDS[type] ?? type);
}
