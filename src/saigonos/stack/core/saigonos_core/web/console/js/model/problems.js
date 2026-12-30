// SPDX-License-Identifier: Apache-2.0
const NAMELESS = "Hãy nhập tên.";
const SAID = {
  "entities fields": "Bảng này chưa có trường nào.",
  "entities access": "Chưa có vai trò nào được dùng bảng này.",
  "entities title": NAMELESS,
  "entities fields title": NAMELESS,
  "entities fields choices": "Hãy thêm ít nhất một lựa chọn.",
  "entities fields choices title": "Hãy nhập chữ hiển thị của lựa chọn.",
  "entities fields entity": "Hãy chọn bảng cần liên kết.",
  "roles": "Ứng dụng cần ít nhất một vai trò.",
  "roles description": "Hãy nhập tên vai trò.",
  "title": "Hãy nhập tên ứng dụng.",
};

export function said({ path, message }) {
  return SAID[path.filter((part) => typeof part === "string").join(" ")] ?? message;
}

export function placeOf(problem, manifest) {
  const [area, index, part, position] = problem.path;
  if (area === "entities" && index !== undefined) {
    const entity = manifest.entities[index];
    const table = `Bảng ${entity?.title || index + 1}`;
    const field = part === "fields" && position !== undefined ? entity?.fields[position] : null;
    return {
      tab: part === "access" ? "vai-tro" : "du-lieu",
      entity: index,
      field: field ? position : null,
      where: field ? `${table}, trường ${field.title || position + 1}` : table,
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
