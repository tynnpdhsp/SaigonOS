// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { labeled, textInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { inner } from "../../../../shared/js/utils/names.js";
import { numberOf, numberText } from "../../model/numbers.js";
import { said } from "../../model/problems.js";
import { answerable, askable, chooseField, MOST_SENDS, openForm, pathOf, SENDS, tidyForm } from "../../model/publicform.js";
import { check } from "./pieces.js";

const ABOUT = "Người chưa đăng nhập gửi dữ liệu vào bảng này qua một đường dẫn riêng, ví dụ người dân gửi phản ánh. Họ chỉ thêm được dòng mới và chỉ điền được các trường bạn chọn.";
const LEFT_OUT = "Trường người, trường liên kết, trường tự tính và trường giới hạn người nhập không có trong biểu mẫu.";
const RESULTS = "Sau khi gửi, người gửi nhận một mã để xem các trường này. Không chọn trường nào thì biểu mẫu không có mã tra cứu.";
const SHARED = "Cơ quan, trường học thường có nhiều người dùng chung một địa chỉ mạng.";

export function publicFormPanel({ editor, at, refresh, visit }) {
  const entity = editor.manifest.entities[at];
  const form = entity.public;
  if (!form) {
    const lacks = askable(entity).length === 0;
    return [
      h("p", { class: "lead" }, ABOUT),
      lacks ? h("p", { class: "field-hint condition-none" }, "Bảng chưa có trường nào dùng được cho biểu mẫu.") : null,
      button("Mở biểu mẫu", () => editor.change((manifest) => openForm(manifest.entities[at])), { kind: "secondary", symbol: "plus", disabled: lacks }),
    ];
  }
  const id = (part) => `bieu-mau-${part}`;
  const under = (...path) => {
    const [found] = editor.problemsUnder("entities", at, "public", ...path);
    return found && said(found);
  };
  const whole = editor.problemAt("entities", at, "public");
  const change = (edit, key = null) =>
    editor.change((manifest) => {
      const target = manifest.entities[at];
      edit(target.public, target);
      tidyForm(target.public);
    }, key && `${at}-${id(key)}`);
  const ticks = (part, title, fields, hint, problem) =>
    h(
      "div",
      { class: "field field-wide", "data-key": id(part) },
      h("span", { class: "field-label" }, title),
      h("div", { class: "choices tight" }, fields.map((field) => check(id(`${part}-${field.name}`), field.title, (form[part] ?? []).includes(field.name), (checked) => editor.change((manifest) => chooseField(manifest.entities[at], part, field.name, checked))))),
      h("p", { class: "field-hint" }, hint),
      problem ? h("p", { class: "field-problem" }, problem) : null,
    );

  return [
    h("p", { class: "lead" }, ABOUT),
    whole ? h("p", { class: "field-problem" }, said(whole)) : null,
    h(
      "div",
      { class: "fields" },
      labeled(id("title"), "Tên biểu mẫu", textInput(id("title"), form.title, (typed) => change((item) => (item.title = typed), "title"), { maxlength: "100", onblur: refresh }), { needed: true, problem: under("title") }),
      labeled(id("limit"), "Số lần gửi tối đa trong 10 phút", textInput(id("limit"), numberText(form.limit ?? SENDS), (typed) => change((item) => (item.limit = numberOf(typed)), "limit"), { inputmode: "numeric", onblur: refresh }), { problem: under("limit") && `Hãy nhập một số từ 1 đến ${numberText(MOST_SENDS)}.`, hint: `Tính theo từng địa chỉ mạng. ${SHARED}` }),
      labeled(id("intro"), "Đoạn hướng dẫn", h("textarea", { id: id("intro"), class: "input", rows: "3", maxlength: "1000", oninput: ({ target }) => change((item) => (item.intro = target.value), "intro"), onblur: refresh }, form.intro ?? ""), { wide: true, problem: under("intro") }),
      ticks("fields", "Các trường người gửi điền", askable(entity), LEFT_OUT, form.fields.length === 0 ? "Hãy chọn ít nhất một trường." : under("fields")),
      labeled(id("thanks"), "Lời cảm ơn khi gửi xong", textInput(id("thanks"), form.thanks, (typed) => change((item) => (item.thanks = typed), "thanks"), { maxlength: "1000", placeholder: "Nội dung của bạn đã được gửi.", onblur: refresh }), { wide: true, problem: under("thanks") }),
      ticks("results", "Các trường xem được bằng mã tra cứu", answerable(entity), RESULTS, under("results")),
    ),
    h("p", { class: "field-hint public-path" }, "Đường dẫn sau khi phát hành: ", h("code", {}, pathOf(editor.manifest, entity))),
    h(
      "div",
      { class: "actions" },
      button("Xem thử biểu mẫu", () => visit({ form: entity.name }), { kind: "secondary" }),
      button("Đóng biểu mẫu", () => editor.change((manifest) => delete manifest.entities[at].public), { kind: "danger-line" }),
    ),
    h("p", { class: "field-hint" }, `Đóng biểu mẫu không xóa các ${inner(entity.title)} đã nhận.`),
  ];
}
