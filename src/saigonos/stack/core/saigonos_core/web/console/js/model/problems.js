// SPDX-License-Identifier: Apache-2.0
const NAMELESS = "Hãy nhập tên.";
const CHOOSE = "Hãy chọn trường cần xét.";
const REWORDED = [
  ["Loại notify cần có title.", "Hãy nhập tiêu đề."],
  ["Loại state cần có states.", "Hãy chọn ít nhất một trạng thái."],
  ["Loại late cần có states.", "Hãy chọn ít nhất một trạng thái."],
  ["Loại set cần có values.", "Hãy thêm ít nhất một trường cần đổi."],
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
  "entities automations title": NAMELESS,
  "entities automations when field": CHOOSE,
  "entities automations do title": "Hãy nhập tiêu đề.",
  "entities automations do values formula": "Hãy nhập công thức.",
  "entities automations do values copy": "Hãy chọn trường để lấy giá trị.",
  "entities automations on states": "Hãy chọn ít nhất một trạng thái.",
  "entities workflow states title": NAMELESS,
  "entities workflow actions title": "Hãy nhập chữ trên nút.",
  "entities workflow actions from": "Hãy chọn ít nhất một trạng thái.",
  "entities workflow actions by roles": "Hãy chọn vai trò được bấm.",
  "entities workflow actions when field": CHOOSE,
  "entities workflow states deadline after": "Hãy nhập một số từ 1 đến 1.000.",
  "entities workflow states deadline remind": "Hãy nhập một số từ 1 đến 1.000.",
  "roles": "Ứng dụng cần ít nhất một vai trò.",
  "roles description": "Hãy nhập tên vai trò.",
  "title": "Hãy nhập tên ứng dụng.",
};

export function said({ path, message }) {
  const [, reworded] = REWORDED.find(([start]) => message.startsWith(start)) ?? [];
  const blank = path.at(-1) === "formula" && message.startsWith("Giá trị không được để trống");
  return reworded ?? (blank ? "Hãy nhập công thức." : (SAID[path.filter((part) => typeof part === "string").join(" ")] ?? message));
}

function flowPlace(path, manifest, text) {
  const [, index, , kind, position] = path;
  const { title, workflow } = manifest.entities[index];
  const item = position === undefined ? null : workflow[kind][position];
  const named = kind === "states" ? "trạng thái" : "hành động";
  const where = item ? `, ${named} ${item.title || position + 1}` : "";
  return { tab: "quy-trinh", entity: index, field: null, rule: null, step: item && { part: kind, index: position }, where: `Quy trình của ${title || index + 1}${where}`, text };
}

export function placeOf(problem, manifest) {
  const [area, index, part, position] = problem.path;
  if (area === "entities" && part === "automations" && manifest.entities[index]?.automations) {
    const { title, automations } = manifest.entities[index];
    const named = position === undefined ? "" : `, ${automations[position].title || `việc ${position + 1}`}`;
    return { tab: "tu-dong", entity: index, field: null, rule: null, step: position === undefined ? null : { part: "automations", index: position }, where: `Tự động hóa của ${title || index + 1}${named}`, text: said(problem) };
  }
  if (area === "entities" && part === "workflow" && manifest.entities[index]?.workflow) {
    return flowPlace(problem.path, manifest, said(problem));
  }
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
