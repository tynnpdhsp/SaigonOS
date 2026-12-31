// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput, tick } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { toLocal } from "../../../../shared/js/utils/format.js";
import { operandsOf } from "../../model/formula.js";
import { addChoice, dropChoice, dropField, droppedChoices, moved, replaceChoice, restoreChoice, retitleChoice, retitleField, retypeField, tidy } from "../../model/manifest.js";
import { numberOf, numberText } from "../../model/numbers.js";
import { said } from "../../model/problems.js";
import { changesTo, COLORS, FORMATS, isComputed, takes, TYPES, typeOf, typeTitle } from "../../model/types.js";
import { codeInputs, rollupInputs } from "./computed.js";
import { conditionList } from "./conditions.js";
import { focusOn } from "./focus.js";
import { formulaInput } from "./formula.js";

const EMPTY = { value: "", title: "Không có" };
const NOT_MOVED = { value: "", title: "Chưa chọn" };
const TICKS = [{ value: "true", title: "Có" }, { value: "false", title: "Không" }];
const NOW = { date: { value: "today", title: "Ngày nhập" }, datetime: { value: "now", title: "Lúc nhập" } };
const FIXED = { value: "fixed", title: "Một ngày cố định" };
const ANY = { value: "", title: "Không giới hạn" };
const ANYONE = { value: "", title: "Mọi người dùng của ứng dụng" };
const ENTERING = { value: "me", title: "Người nhập" };
const DECIMALS = [0, 1, 2, 3, 4, 5, 6].map((count) => ({ value: String(count), title: count === 0 ? "Không có" : `${count} chữ số` }));
const MANY = { file: "Nhận nhiều file", person: "Chọn được nhiều người", reference: "Chọn được nhiều dòng" };
const ANYONE_EDITS = "Không chọn vai trò nào thì ai sửa được dòng đều sửa được trường này.";
const ANYONE_SEES = "Không chọn vai trò nào thì ai xem được dòng đều thấy trường này.";
const ENTERS_ONCE = "Vai trò không được chọn chỉ nhập được lúc thêm dòng, sau đó không xem và không sửa được.";
const expanded = new Set();

export function fieldEditor(editor, at, index, refresh) {
  const entity = editor.manifest.entities[at];
  const field = entity.fields[index];
  const type = typeOf(field);
  const live = editor.published.field(entity.name, field.name);
  const computed = isComputed(field);
  const id = (part) => `truong-${index}-${part}`;
  const problem = (...path) => {
    const found = editor.problemAt("entities", at, "fields", index, ...path);
    return found && said(found);
  };
  const under = (...path) => {
    const [found] = editor.problemsUnder("entities", at, "fields", index, ...path);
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
    const box = `${id("lua-chon")}-${place}`;
    const wrong = problem("choices", place, "title");
    return h(
      "li",
      { class: "choice-row", "data-key": box },
      textInput(box, choice.title, (typed) => change((item, target, manifest) => retitleChoice(item, item.choices[place], typed, live, { manifest, entity: target }), `lua-chon-${place}`), {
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
    change((item) => addChoice(item, "", live));
    focusOn(`${id("lua-chon")}-${field.choices.length}`);
  }

  function goneChoice(choice) {
    const box = id(`da-bo-${choice.value}`);
    const others = field.choices.filter((item) => item.title).map(({ value, title }) => ({ value, title }));
    return h(
      "li",
      { class: "gone-choice", "data-key": box },
      h("label", { for: box }, `Dòng đang chọn ${choice.title} chuyển sang`),
      selectInput(box, choice.moved, [NOT_MOVED, ...others], (value) => change((item) => replaceChoice(item, choice.value, value))),
      h("button", { type: "button", class: "text-button", onclick: () => change((item) => restoreChoice(item, choice)) }, "Lấy lại"),
    );
  }

  function choices() {
    const gone = droppedChoices(field, live);
    return h(
      "div",
      { class: "field field-wide", "data-key": id("lua-chon") },
      h("span", { class: "field-label" }, "Các lựa chọn"),
      h("ol", { class: "choice-rows" }, field.choices.map(choiceRow)),
      problem("choices") ? h("p", { class: "field-problem" }, problem("choices")) : null,
      gone.length > 0 ? h("ul", { class: "gone-choices" }, gone.map(goneChoice)) : null,
      button("Thêm lựa chọn", newChoice, { kind: "secondary", symbol: "plus" }),
    );
  }

  function momentDefault(box, more) {
    const now = NOW[type];
    const state = field.default === undefined ? "" : field.default === now.value ? now.value : FIXED.value;
    const items = [EMPTY, now, ...(type === "date" || state === FIXED.value ? [FIXED] : [])];
    const chosen = selectInput(box, state, items, (value) => put("default", value === FIXED.value ? toLocal(Date.now()).slice(0, 10) : value));
    if (state !== FIXED.value) {
      return labeled(box, "Giá trị mặc định", chosen, more);
    }
    const day = type === "date" ? h("input", { id: `${box}-ngay`, type: "date", class: "input", "aria-label": "Ngày cố định", value: field.default, onchange: (event) => put("default", event.target.value) }) : h("span", { class: "muted" }, field.default);
    return labeled(box, "Giá trị mặc định", h("div", { class: "pair" }, chosen, day), more);
  }

  function defaultInput() {
    const box = id("mac-dinh");
    const more = { problem: problem("default") ?? problem() };
    if (!takes(type, "default")) {
      return null;
    }
    if (type === "choice") {
      const items = [EMPTY, ...field.choices.filter((choice) => choice.title).map(({ value, title }) => ({ value, title }))];
      return labeled(box, "Giá trị mặc định", selectInput(box, field.default ?? "", items, (value) => put("default", value)), more);
    }
    if (type === "boolean") {
      const value = field.default === undefined ? "" : String(field.default);
      return labeled(box, "Giá trị mặc định", selectInput(box, value, [EMPTY, ...TICKS], (chosen) => put("default", chosen === "" ? undefined : chosen === "true")), more);
    }
    if (type in NOW) {
      return momentDefault(box, more);
    }
    if (type === "person") {
      return labeled(box, "Giá trị mặc định", selectInput(box, field.default ?? "", [EMPTY, ENTERING], (value) => put("default", value)), more);
    }
    if (type === "time") {
      return labeled(box, "Giá trị mặc định", h("input", { id: box, type: "time", class: "input", value: field.default ?? "", onchange: (event) => put("default", event.target.value) }), more);
    }
    const number = takes(type, "min");
    const input = textInput(box, number ? numberText(field.default) : field.default, (typed) => put("default", number ? numberOf(typed) : typed.trim()), {
      inputmode: number ? "decimal" : null,
      onblur: refresh,
    });
    return labeled(box, "Giá trị mặc định", input, more);
  }

  const numberInput = (part, title, more = {}) =>
    labeled(id(part), title, textInput(id(part), numberText(field[part]), (typed) => put(part, numberOf(typed)), { inputmode: "decimal", onblur: refresh, ...more }), { problem: problem(part) });

  function personRole() {
    const roles = editor.manifest.roles.filter((role) => role.description).map((role) => ({ value: role.name, title: role.description }));
    return labeled(id("role"), "Chọn trong số", selectInput(id("role"), field.role ?? "", [ANYONE, ...roles], (value) => put("role", value)), {
      problem: problem("role"),
      hint: "Người có vai trò nào thì chọn được ở trường này.",
    });
  }

  const measured = () => !computed || (editor.kinds[`${entity.name}.${field.name}`] ?? "number") === "number";
  const plainTick = () => tick(id("so-lien"), "Hiện số liền, không tách hàng nghìn", field.plain, (checked) => put("plain", checked));

  function measures() {
    const number = field.rollup?.take !== "count" && measured();
    return [
      takes(type, "min") ? [numberInput("min", "Nhỏ nhất"), numberInput("max", "Lớn nhất")] : null,
      takes(type, "unit") && (number || field.unit)
        ? labeled(id("unit"), "Đơn vị", textInput(id("unit"), field.unit, (typed) => put("unit", typed), { maxlength: "20", placeholder: "Ví dụ: đồng, kg, %", onblur: refresh }), { problem: problem("unit") })
        : null,
      takes(type, "decimals") && number
        ? labeled(
            id("decimals"),
            "Phần thập phân",
            selectInput(id("decimals"), field.decimals === undefined ? "" : String(field.decimals), [computed ? { value: "", title: "Theo cách tính" } : ANY, ...DECIMALS], (value) => put("decimals", value === "" ? undefined : Number(value))),
          )
        : null,
    ];
  }

  function sizes() {
    return [
      takes(type, "format") ? labeled(id("format"), "Dạng", selectInput(id("format"), field.format ?? "", FORMATS, (value) => put("format", value))) : null,
      takes(type, "max_length") ? numberInput("max_length", "Số ký tự tối đa", { inputmode: "numeric", placeholder: type === "text" ? "200" : "5000" }) : null,
    ];
  }

  function shownWhen() {
    const before = { ...entity, fields: entity.fields.slice(0, index).filter((item) => !isComputed(item)) };
    const operands = operandsOf(editor.manifest, before, { maker: false });
    const none = operands.length === 0 ? "Trường đầu tiên luôn hiện. Hãy kéo trường này xuống dưới trường cần xét." : "Trường luôn hiện trên form.";
    return h(
      "div",
      { class: "field field-wide", "data-key": id("hien-khi") },
      h("span", { class: "field-label" }, "Chỉ hiện khi"),
      field.show_when?.length ? null : h("p", { class: "field-hint condition-none" }, none),
      conditionList({
        id: id("hien-khi"),
        conditions: field.show_when ?? [],
        operands,
        kinds: editor.kinds,
        change: (edit, key) =>
          change((item) => {
            item.show_when ??= [];
            edit(item.show_when);
            tidy(item);
          }, key),
        problemOf: (place) => under("show_when", place),
        refresh,
      }),
    );
  }

  function limitedTo(part, key, title, hint) {
    const roles = editor.manifest.roles.filter((role) => role.description);
    const chosen = (field[part] ?? []).filter((name) => roles.some((role) => role.name === name));
    const toggle = (name, checked) => put(part, checked ? [...chosen, name] : chosen.filter((role) => role !== name));
    return h(
      "div",
      { class: "field field-wide", "data-key": id(key) },
      h("span", { class: "field-label" }, title),
      h("div", { class: "choices" }, roles.map((role, place) => tick(id(`${key}-${place}`), role.description, chosen.includes(role.name), (checked) => toggle(role.name, checked)))),
      under(part) ? h("p", { class: "field-problem" }, under(part)) : null,
      h("p", { class: "field-hint" }, hint),
    );
  }

  function moreOptions() {
    const set = [field.hint, field.group, field.wide, field.show_when?.length, field.editors?.length, field.viewers?.length].filter(Boolean).length;
    const wrong = ["show_when", "editors", "viewers"].some((part) => under(part));
    const key = `${entity.name}-${index}`;
    return h(
      "details",
      { class: "more", "data-key": id("them"), open: expanded.has(key) || wrong, ontoggle: (event) => (event.target.open ? expanded.add(key) : expanded.delete(key)) },
      h("summary", {}, set > 0 ? `Tùy chọn khác (${set})` : "Tùy chọn khác"),
      h(
        "div",
        { class: "fields" },
        labeled(id("goi-y"), "Gợi ý dưới ô nhập", textInput(id("goi-y"), field.hint, (typed) => put("hint", typed), { maxlength: "200", onblur: refresh }), { problem: problem("hint") }),
        labeled(id("nhom"), "Bắt đầu một nhóm mới", textInput(id("nhom"), field.group, (typed) => put("group", typed), { maxlength: "100", placeholder: "Tên nhóm, ví dụ: Thông tin liên hệ", onblur: refresh }), {
          problem: problem("group"),
          hint: "Trường này và các trường sau nằm trong khung mang tên nhóm.",
        }),
        takes(type, "show_when") ? shownWhen() : null,
        takes(type, "editors") ? limitedTo("editors", "vai-tro-sua", "Chỉ các vai trò sau được nhập và sửa", ANYONE_EDITS) : null,
        limitedTo("viewers", "vai-tro-xem", "Chỉ các vai trò sau được xem", computed ? ANYONE_SEES : `${ANYONE_SEES} ${ENTERS_ONCE}`),
      ),
      type === "long_text" ? null : tick(id("rong"), "Ô nhập rộng cả dòng", field.wide, (checked) => put("wide", checked)),
    );
  }

  const types = live ? TYPES.filter((item) => changesTo(typeOf(live)).includes(item.type)) : TYPES;
  const targets = editor.manifest.entities.filter((item) => !item.part_of || item.name === field.entity).map((item) => ({ value: item.name, title: item.title || "Bảng chưa đặt tên" }));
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
        textInput(id("ten"), field.title, (typed) => change((item, target, manifest) => retitleField(manifest, target, editor.published, item, typed), "ten"), { maxlength: "100", placeholder: "Ví dụ: Ngày mua", onblur: refresh }),
        { needed: true, problem: problem("title") ?? problem("name") },
      ),
      labeled(
        id("kieu"),
        "Kiểu",
        selectInput(id("kieu"), type, types.map((item) => ({ value: item.type, title: item.title })), (value) => change((item, target, manifest) => retypeField(manifest, target, item, value)), { disabled: types.length < 2 }),
        { hint: live && !computed ? "Trường đã phát hành nên chỉ đổi được sang kiểu rộng hơn." : TYPES.find((item) => item.type === type).about },
      ),
      type === "reference"
        ? labeled(id("bang"), "Bảng cần liên kết", selectInput(id("bang"), field.entity, targets, (value) => put("entity", value), { disabled: Boolean(live) }), {
            needed: true,
            problem: problem("entity") ?? problem(),
          })
        : null,
      type === "person" ? personRole() : null,
      type === "choice" || type === "multi_choice" ? choices() : null,
      type === "code" ? codeInputs({ id, field, entity, put, refresh, problem }) : null,
      type === "formula"
        ? formulaInput({
            id: id("cong-thuc"),
            field,
            operands: operandsOf(editor.manifest, entity, { except: field }),
            kinds: editor.kinds,
            kind: editor.kinds[`${entity.name}.${field.name}`],
            problem: problem("formula") ?? problem(),
            put: (text) => put("formula", text),
            refresh,
          })
        : null,
      type === "rollup" ? rollupInputs({ id, editor, entity, field, change, refresh, problem, under }) : null,
      measures(),
      sizes(),
      defaultInput(),
    ),
    computed
      ? measured() && takes(type, "plain")
        ? h("div", { class: "field-ticks" }, plainTick())
        : null
      : h(
          "div",
          { class: "field-ticks" },
          tick(id("bat-buoc"), "Bắt buộc nhập", field.required, (checked) => put("required", checked)),
          takes(type, "unique") ? tick(id("khong-trung"), "Không được trùng", field.unique, (checked) => put("unique", checked)) : null,
          takes(type, "many") ? tick(id("nhieu"), MANY[type], field.many, (checked) => put("many", checked)) : null,
          takes(type, "plain") ? plainTick() : null,
          problem("required") ? h("p", { class: "field-problem" }, problem("required")) : null,
        ),
    moreOptions(),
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
    change((item, target, manifest) => dropField(manifest, target, item));
  }
}

export function fieldTags(field) {
  return [
    h("span", { class: "field-type" }, typeTitle(typeOf(field))),
    field.required ? h("span", { class: "tag tag-gray" }, "Bắt buộc") : null,
    field.unique ? h("span", { class: "tag tag-gray" }, "Không trùng") : null,
    field.show_when?.length ? h("span", { class: "tag tag-gray" }, "Hiện có điều kiện") : null,
    field.editors?.length ? h("span", { class: "tag tag-gray" }, "Giới hạn người sửa") : null,
    field.viewers?.length ? h("span", { class: "tag tag-gray" }, "Giới hạn người xem") : null,
  ];
}
