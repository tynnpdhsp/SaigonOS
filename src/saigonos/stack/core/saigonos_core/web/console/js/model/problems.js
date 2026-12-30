// SPDX-License-Identifier: Apache-2.0
const NAMELESS = "Hãy nhập tên.";
const CHOOSE = "Hãy chọn trường cần xét.";
const REWORDED = [
  ["Điều kiện filled, empty không cần giá trị.", "Hãy nhập giá trị để so sánh."],
  ["Quy tắc check cần check.", "Quy tắc này còn thiếu điều kiện hoặc trường cần xét."],
];
const SAID = {
  "entities fields": "Bảng này chưa có trường nào.",
  "entities access": "Chưa có vai trò nào được dùng bảng này.",
  "entities title": NAMELESS,
  "entities fields title": NAMELESS,
  "entities fields choices": "Hãy thêm ít nhất một lựa chọn.",
  "entities fields choices title": "Hãy nhập chữ hiển thị của lựa chọn.",
  "entities fields entity": "Hãy chọn bảng cần liên kết.",
  "entities fields rollup table": "Hãy chọn bảng cần tính.",
  "entities fields rollup field": "Hãy chọn trường được tính.",
  "entities fields rollup where field": CHOOSE,
  "entities fields show_when field": CHOOSE,
  "entities rules when field": CHOOSE,
  "entities rules check field": CHOOSE,
  "entities rules message": "Hãy nhập câu báo khi dòng không đạt.",
  "entities rules start": "Hãy chọn trường bắt đầu.",
  "entities rules end": "Hãy chọn trường kết thúc.",
  "roles": "Ứng dụng cần ít nhất một vai trò.",
  "roles description": "Hãy nhập tên vai trò.",
  "title": "Hãy nhập tên ứng dụng.",
};

export function said({ path, message }) {
  const [, reworded] = REWORDED.find(([start]) => message.startsWith(start)) ?? [];
  const blank = path.at(-1) === "formula" && message.startsWith("Giá trị không được để trống");
  return reworded ?? (blank ? "Hãy nhập công thức." : (SAID[path.filter((part) => typeof part === "string").join(" ")] ?? message));
}

export function placeOf(problem, manifest) {
  const [area, index, part, position] = problem.path;
  if (area === "entities" && index !== undefined) {
    const entity = manifest.entities[index];
    const table = `Bảng ${entity?.title || index + 1}`;
    const field = part === "fields" && position !== undefined ? entity?.fields[position] : null;
    const rule = part === "rules" && position !== undefined ? position : null;
    const place = field ? `, trường ${field.title || position + 1}` : rule === null ? "" : `, quy tắc ${rule + 1}`;
    return {
      tab: part === "access" ? "vai-tro" : "du-lieu",
      entity: index,
      field: field ? position : null,
      rule,
      where: `${table}${place}`,
      text: said(problem),
    };
  }
  if (area === "roles") {
    return { tab: "vai-tro", entity: null, field: null, where: "Vai trò", text: said(problem) };
  }
  if (area === "entities") {
    return { tab: "du-lieu", entity: null, field: null, where: "Dữ liệu", text: said(problem) };
  }
  return { tab: "thong-tin", entity: null, field: null, where: "Thông tin", text: said(problem) };
}
