// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { operandsOf } from "../../model/formula.js";
import { addRule, dropRule, sayRule } from "../../model/manifest.js";
import { said } from "../../model/problems.js";
import { kindOf, MAKER, typeOf } from "../../model/types.js";
import { conditionList } from "./conditions.js";
import { focusOn } from "./focus.js";

const MOST = 20;
const KINDS = [
  { kind: "check", title: "Điều kiện phải đạt", about: "Ngày kết thúc không trước ngày bắt đầu" },
  { kind: "unique", title: "Không trùng nhau", about: "Mỗi nhân viên chỉ có một đơn trong ngày" },
  { kind: "no_overlap", title: "Không trùng thời gian", about: "Hai lượt đặt cùng phòng không trùng giờ" },
];
const COMPARED = {
  unique: new Set(["text", "integer", "number", "boolean", "date", "datetime", "time", "choice", "reference", "person", "code"]),
  no_overlap: new Set(["text", "integer", "boolean", "date", "choice", "reference", "person", "code"]),
};

export function rulesEditor(editor, at, refresh) {
  const entity = editor.manifest.entities[at];
  const rules = entity.rules ?? [];

  function row(rule, index) {
    const id = (part) => `quy-tac-${index}-${part}`;
    const opened = editor.openedRule === index;
    const problem = (...path) => {
      const found = editor.problemAt("entities", at, "rules", index, ...path);
      return found && said(found);
    };
    const under = (...path) => {
      const [found] = editor.problemsUnder("entities", at, "rules", index, ...path);
      return found && said(found);
    };
    const change = (edit, key = null) => editor.change((manifest) => edit(manifest.entities[at].rules[index], manifest.entities[at]), key && `${at}-quy-tac-${index}-${key}`);
    const conditions = (part, title, note, links) =>
      h(
        "div",
        { class: "field field-wide", "data-key": id(part) },
        h("span", { class: "field-label" }, title),
        note && !rule[part]?.length ? h("p", { class: "field-hint condition-none" }, note) : null,
        conditionList({
          id: id(part),
          conditions: rule[part] ?? [],
          operands: operandsOf(editor.manifest, entity, { links }),
          kinds: editor.kinds,
          moving: rule.kind === "check",
          change: (edit, key) =>
            change((item) => {
              item[part] ??= [];
              edit(item[part]);
              if (item[part].length === 0 && part === "when") {
                delete item[part];
              }
            }, key),
          problemOf: (place) => under(part, place),
          refresh,
        }),
      );

    function comparedFields() {
      const usable = [...entity.fields, MAKER].filter((field) => field.title && !field.many && COMPARED[rule.kind].has(typeOf(field)));
      const toggle = (name, checked) => change((item) => (item.fields = checked ? [...item.fields, name] : item.fields.filter((other) => other !== name)));
      return h(
        "div",
        { class: "field field-wide", "data-key": id("cung") },
        h("span", { class: "field-label" }, rule.kind === "unique" ? "Không có hai dòng cùng giá trị ở mọi trường này" : "Xét các dòng cùng"),
        h(
          "div",
          { class: "choices" },
          usable.map((field) =>
            h(
              "label",
              { class: "choice", "data-key": id(field.name) },
              h("input", { id: id(`cung-${field.name}`), type: "checkbox", checked: rule.fields.includes(field.name), onchange: (event) => toggle(field.name, event.target.checked) }),
              h("span", {}, field.title),
            ),
          ),
        ),
        under("fields") ? h("p", { class: "field-problem" }, under("fields")) : null,
      );
    }

    function ends() {
      const moments = entity.fields.filter((field) => field.title && ["date", "datetime"].includes(kindOf(entity, field, editor.kinds)) && field.type !== "rollup");
      const side = (part, title) =>
        labeled(
          id(part),
          title,
          selectInput(id(part), rule[part] ?? "", [...(rule[part] ? [] : [{ value: "", title: "Chọn trường" }]), ...moments.map((field) => ({ value: field.name, title: field.title }))], (name) => change((item) => (item[part] = name))),
          { needed: true, problem: problem(part) },
        );
      return [side("start", "Bắt đầu"), side("end", "Kết thúc")];
    }

    function details() {
      return h(
        "div",
        { class: "field-editor" },
        h(
          "div",
          { class: "fields" },
          h(
            "div",
            { class: "field field-wide", "data-key": id("cau-bao") },
            labeled(
              id("cau-bao"),
              "Câu báo khi không đạt",
              textInput(id("cau-bao"), rule.message, (typed) => editor.change((manifest) => sayRule(manifest.entities[at], editor.published, manifest.entities[at].rules[index], typed), id("cau-bao")), {
                maxlength: "200",
                placeholder: "Ví dụ: Phòng đã có người đặt trong khoảng giờ này.",
                onblur: refresh,
              }),
              { needed: true, problem: problem("message") },
            ),
          ),
          rule.kind === "check" ? null : comparedFields(),
          rule.kind === "no_overlap" ? ends() : null,
          rule.kind === "check" ? conditions("check", "Dòng phải đạt mọi điều kiện sau", null, true) : null,
          conditions("when", "Chỉ áp dụng khi", "Đang áp dụng cho mọi dòng.", rule.kind === "check"),
          problem() ? h("p", { class: "field-problem field-wide" }, problem()) : null,
        ),
        h("div", { class: "actions" }, button("Xóa quy tắc", () => {
          editor.openedRule = null;
          change((item, target) => dropRule(target, item));
        }, { kind: "danger-line", symbol: "trash" })),
      );
    }

    const wrong = editor.problemsUnder("entities", at, "rules", index).length > 0;
    return h(
      "li",
      { class: opened ? "field-row opened" : "field-row", "data-key": `quy-tac-${index}` },
      h(
        "div",
        { class: "field-line" },
        h(
          "button",
          {
            type: "button",
            class: "field-open rule-open",
            "aria-expanded": String(opened),
            onclick: () => {
              editor.openedRule = opened ? null : index;
              refresh();
            },
          },
          h("span", { class: "field-title" }, rule.message || "Quy tắc chưa có câu báo"),
          h("span", { class: "field-tags" }, h("span", { class: "field-type" }, KINDS.find((item) => item.kind === rule.kind).title), wrong ? h("span", { class: "tag tag-red" }, "Cần sửa") : null),
          icon(opened ? "up" : "down"),
        ),
      ),
      opened ? details() : null,
    );
  }

  function add(kind) {
    editor.change((manifest) => addRule(manifest.entities[at], kind));
    editor.openedRule = editor.manifest.entities[at].rules.length - 1;
    refresh();
    focusOn(`quy-tac-${editor.openedRule}-cau-bao`);
  }

  return [
    h("h3", { class: "part" }, "Quy tắc khi nhập"),
    rules.length > 0 ? h("ol", { class: "field-list" }, rules.map(row)) : h("p", { class: "muted rule-none" }, "Chưa có quy tắc nào. Quy tắc chặn dữ liệu sai ngay lúc lưu và báo bằng câu của bạn."),
    rules.length < MOST
      ? h(
          "div",
          { class: "type-choices" },
          h("p", { class: "muted" }, "Thêm quy tắc:"),
          h("ul", {}, KINDS.map(({ kind, title, about }) => h("li", {}, h("button", { type: "button", class: "type-choice", onclick: () => add(kind) }, h("strong", {}, title), h("span", {}, about))))),
        )
      : null,
  ];
}
