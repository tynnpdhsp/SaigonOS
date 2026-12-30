// SPDX-License-Identifier: Apache-2.0
export const TYPES = [
  { type: "text", title: "Chữ ngắn", about: "Tên, mã, tiêu đề" },
  { type: "long_text", title: "Đoạn văn", about: "Mô tả, ghi chú nhiều dòng" },
  { type: "integer", title: "Số nguyên", about: "Số lượng, số thứ tự" },
  { type: "number", title: "Số thập phân", about: "Giá tiền, diện tích, tỷ lệ" },
  { type: "choice", title: "Chọn một", about: "Trạng thái, loại, mức độ" },
  { type: "boolean", title: "Có hoặc không", about: "Đã xử lý, còn sử dụng" },
  { type: "date", title: "Ngày", about: "Ngày mua, hạn nộp" },
  { type: "datetime", title: "Ngày và giờ", about: "Lúc bắt đầu, lúc kết thúc" },
  { type: "reference", title: "Liên kết bảng khác", about: "Thiết bị thuộc phòng nào" },
];
export const COLORS = [
  { color: "gray", title: "Xám" },
  { color: "blue", title: "Xanh dương" },
  { color: "green", title: "Xanh lá" },
  { color: "gold", title: "Vàng" },
  { color: "red", title: "Đỏ" },
];
export const NAMING = new Set(["text", "long_text"]);
export const UNIQUE = new Set(["text", "integer", "number", "date", "datetime", "choice", "reference"]);
export const LIMITED = new Set(["integer", "number"]);
export const MEASURED = new Set(["text", "long_text"]);
const WIDER = { text: ["long_text"], integer: ["number"] };

export const typeOf = (field) => field.type ?? "text";
export const typeTitle = (type) => TYPES.find((item) => item.type === type)?.title ?? type;
export const changesTo = (type) => [type, ...(WIDER[type] ?? [])];
