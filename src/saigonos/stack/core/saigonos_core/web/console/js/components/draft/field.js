// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput, tick } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { addChoice, dropChoice, dropField, moved, retitleChoice, retitleField, retypeField, tidy } from "../../model/manifest.js";
import { said } from "../../model/problems.js";
import { changesTo, COLORS, LIMITED, MEASURED, TYPES, typeOf, typeTitle, UNIQUE } from "../../model/types.js";

const NUMBER = /^-?\d+(?:[.,]\d+)?$/;
const EMPTY = { value: "", title: "Không có" };
const TICKS = [{ value: "true", title: "Có" }, { value: "false", title: "Không" }];

const numberText = (value) => (value === undefined || value === null ? "" : String(value).replace(".", ","));

function numberOf(typed) {
  const text = typed.trim();
  return NUMBER.test(text) ? Number(text.replace(",", ".")) : text === "" ? undefined : text;
}

export const focusOn = (id) => requestAnimationFrame(() => document.getElementById(id)?.focus());

export function fieldEditor(editor, at, index, refresh) {
  const entity = editor.manifest.entities[at];
  const field = entity.fields[index];
  const type = typeOf(field);
  const live = editor.published.field(entity.name, field.name);
  const id = (part) => `truong-${index}-${part}`;
  const problem = (...path) => {
    const found = editor.problemAt("entities", at, "fields", index, ...path);
    return found && said(found);
  };
  const change = (edit, key = null) =>
    editor.change((manifest) => {
      const target = manifest.entities[at];
      edit(target.fields[index], target, manifest);
    }, key && `${at}-${index}-${key}`);
  const put = (key, value) =>
    change((item) => {
      item[key] = value;
      tidy(item);
    }, key);

  function choiceRow(choice, place) {
    const known = live?.choices?.some((item) => item.value === choice.value);
    const box = `${id("lua-chon")}-${place}`;
    const wrong = problem("choices", place, "title");
    return h(
      "li",
      { class: "choice-row", "data-key": box },
      textInput(box, choice.title, (typed) => change((item) => retitleChoice(item, item.choices[place], typed, known), `lua-chon-${place}`), {
        maxlength: "100",
        placeholder: "Chữ hiển thị",
        "aria-label": `Lựa chọn ${place + 1}`,
        "aria-invalid": Boolean(wrong) && document.activeElement?.id !== box,
        onblur: refresh,
        onkeydown: (event) => event.key === "Enter" && newChoice(event),
      }),
      selectInput(
        `${box}-mau`,
        choice.color ?? "gray",
        COLORS.map(({ color, title }) => ({ value: color, title })),
        (color) =>
          change((item) => {
            item.choices[place].color = color;
            if (color === "gray") {
              delete item.choices[place].color;
            }
          }),
        { "aria-label": "Màu của nhãn" },
      ),
      h("span", { class: `tag tag-${choice.color ?? "gray"}` }, choice.title || "Nhãn"),
      h(
        "button",
        { type: "button", class: "icon-button small", "aria-label": `Xóa lựa chọn ${choice.title}`, onclick: () => change((item) => dropChoice(item, item.choices[place])) },
        icon("close"),
      ),
    );
  }

  function newChoice(event) {
    event.preventDefault();
    change((item) => addChoice(item, ""));
    focusOn(`${id("lua-chon")}-${field.choices.length}`);
  }

  function choices() {
    return h(
      "div",
      { class: "field field-wide", "data-key": id("lua-chon") },
      h("span", { class: "field-label" }, "Các lựa chọn"),
      h("ol", { class: "choice-rows" }, field.choices.map(choiceRow)),
      problem("choices") ? h("p", { class: "field-problem" }, problem("choices")) : null,
      button("Thêm lựa chọn", newChoice, { kind: "secondary", symbol: "plus" }),
    );
  }

  function defaultInput() {
    const box = id("mac-dinh");
    const more = { problem: problem("default") ?? problem() };
    if (type === "choice") {
      const items = [EMPTY, ...field.choices.filter((choice) => choice.title).map(({ value, title }) => ({ value, title }))];
      return labeled(box, "Giá trị mặc định", selectInput(box, field.default ?? "", items, (value) => put("default", value)), more);
    }
    if (type === "boolean") {
      const items = [EMPTY, ...TICKS];
      const value = field.default === undefined ? "" : String(field.default);
      return labeled(box, "Giá trị mặc định", selectInput(box, value, items, (chosen) => put("default", chosen === "" ? undefined : chosen === "true")), more);
    }
    if (type === "date") {
      return labeled(box, "Giá trị mặc định", h("input", { id: box, type: "date", class: "input", value: field.default ?? "", onchange: (event) => put("default", event.target.value) }), more);
    }
    if (type === "reference" || type === "datetime") {
      return null;
    }
    const number = LIMITED.has(type);
    const input = textInput(box, number ? numberText(field.default) : field.default, (typed) => put("default", number ? numberOf(typed) : typed.trim()), {
      inputmode: number ? "decimal" : null,
      onblur: refresh,
    });
    return labeled(box, "Giá trị mặc định", input, more);
  }

  function limits() {
    const box = (part, title) =>
      labeled(id(part), title, textInput(id(part), numberText(field[part]), (typed) => put(part, numberOf(typed)), { inputmode: "decimal", onblur: refresh }), { problem: problem(part) });
    return [box("min", "Nhỏ nhất"), box("max", "Lớn nhất")];
  }

  const types = live ? TYPES.filter((item) => changesTo(typeOf(live)).includes(item.type)) : TYPES;
  const targets = editor.manifest.entities.map((item) => ({ value: item.name, title: item.title || "Bảng chưa đặt tên" }));
  const size = id("max_length");
  const step = (to) => {
    editor.opened = to;
    editor.change((manifest) => moved(manifest.entities[at].fields, index, to));
  };
  return h(
    "div",
    { class: "field-editor" },
    h(
      "div",
      { class: "fields" },
      labeled(
        id("ten"),
        "Tên trường",
        textInput(id("ten"), field.title, (typed) => change((item, target) => retitleField(target, editor.published, item, typed), "ten"), { maxlength: "100", placeholder: "Ví dụ: Ngày mua", onblur: refresh }),
        { needed: true, problem: problem("title") ?? problem("name") },
      ),
      labeled(
        id("kieu"),
        "Kiểu",
        selectInput(id("kieu"), type, types.map((item) => ({ value: item.type, title: item.title })), (value) => change((item, target) => retypeField(target, item, value)), { disabled: types.length < 2 }),
        { hint: live ? "Trường đã phát hành nên chỉ đổi được sang kiểu rộng hơn." : TYPES.find((item) => item.type === type).about },
      ),
      type === "reference"
        ? labeled(id("bang"), "Bảng cần liên kết", selectInput(id("bang"), field.entity, targets, (value) => put("entity", value), { disabled: Boolean(live) }), {
            needed: true,
            problem: problem("entity") ?? problem(),
          })
        : null,
      type === "choice" ? choices() : null,
      LIMITED.has(type) ? limits() : null,
      MEASURED.has(type)
        ? labeled(size, "Số ký tự tối đa", textInput(size, numberText(field.max_length), (typed) => put("max_length", numberOf(typed)), { inputmode: "numeric", placeholder: type === "text" ? "200" : "5000", onblur: refresh }), {
            problem: problem("max_length"),
          })
        : null,
      defaultInput(),
      labeled(id("goi-y"), "Gợi ý dưới ô nhập", textInput(id("goi-y"), field.hint, (typed) => put("hint", typed), { maxlength: "200", onblur: refresh }), { problem: problem("hint") }),
    ),
    h(
      "div",
      { class: "field-ticks" },
      tick(id("bat-buoc"), "Bắt buộc nhập", field.required, (checked) => put("required", checked)),
      UNIQUE.has(type) ? tick(id("khong-trung"), "Không được trùng", field.unique, (checked) => put("unique", checked)) : null,
      problem("required") ? h("p", { class: "field-problem" }, problem("required")) : null,
    ),
    h(
      "div",
      { class: "actions" },
      button("Chuyển lên", () => step(index - 1), { kind: "secondary", symbol: "up", disabled: index === 0 }),
      button("Chuyển xuống", () => step(index + 1), { kind: "secondary", symbol: "down", disabled: index === entity.fields.length - 1 }),
      button("Xóa trường", remove, { kind: "danger-line", symbol: "trash", disabled: entity.fields.length === 1 }),
      h("span", { class: "muted technical" }, `Tên trong API: ${field.name}`),
    ),
  );

  function remove() {
    editor.opened = null;
    change((item, target) => dropField(target, item));
  }
}

export function fieldTags(field) {
  return [
    h("span", { class: "field-type" }, typeTitle(typeOf(field))),
    field.required ? h("span", { class: "tag tag-gray" }, "Bắt buộc") : null,
    field.unique ? h("span", { class: "tag tag-gray" }, "Không trùng") : null,
  ];
}
