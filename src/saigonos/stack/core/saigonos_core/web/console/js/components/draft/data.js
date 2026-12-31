// SPDX-License-Identifier: Apache-2.0
import { confirm } from "../../../../shared/js/components/dialog.js";
import { h, icon } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput, tick } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { live } from "../../../../shared/js/components/morph.js";
import { panel } from "../../../../shared/js/components/panel.js";
import { addEntity, addField, dropEntity, ENTITY_LIMIT, FIELD_LIMIT, linksTo, mayHold, moved, partsOf, putInside, retitleEntity } from "../../model/manifest.js";
import { tidyTabs } from "../../model/follow.js";
import { said } from "../../model/problems.js";
import { NAMING, typeOf, TYPES } from "../../model/types.js";
import { fieldEditor, fieldTags } from "./field.js";
import { fromSheet } from "./fromsheet.js";
import { focusOn } from "./focus.js";
import { rulesEditor } from "./rules.js";

const NAME = "ten-bang";
const LABEL = "ten-dong";
const PARENT = "bang-cha";
const COMMENTS = "trao-doi";
const AUTOMATIC = { value: "", title: "Tự chọn trường chữ đầu tiên" };
const ALONE = { value: "", title: "Không, đây là bảng riêng" };

function talk(manifest, entity, on) {
  if (on) {
    entity.comments = true;
  } else {
    delete entity.comments;
    tidyTabs(manifest, entity);
  }
}

export function dataView({ editor }) {
  let choosing = false;
  let importing = null;
  let dragged = null;
  let over = null;
  const refresh = () => view.refresh();
  const view = live(draw);

  function select(index) {
    editor.selected = index;
    editor.opened = null;
    editor.openedRule = null;
    choosing = false;
    importing = null;
    refresh();
  }

  function addFromSheet() {
    importing = fromSheet({ editor, done: () => select(editor.manifest.entities.length - 1), cancel: () => select(editor.selected) });
    refresh();
  }

  function add() {
    editor.change((manifest) => addEntity(manifest, editor.published, ""));
    select(editor.manifest.entities.length - 1);
    focusOn(NAME);
  }

  async function removeTable(entity) {
    const linked = linksTo(editor.manifest, entity).map((item) => item.title);
    const parts = partsOf(editor.manifest, entity).map((item) => item.title);
    const known = editor.published.entity(entity.name);
    const text = [
      parts.length > 0 ? `Bảng con ${parts.join(", ")} cũng bị xóa.` : null,
      linked.length > 0 ? `Trường liên kết tới bảng này ở bảng ${linked.join(", ")} cũng bị xóa.` : null,
      known ? "Dữ liệu đã nhập được giữ lại sau khi phát hành." : null,
      "Bấm Hoàn tác để lấy lại bảng.",
    ];
    const agreed = await confirm({ title: `Xóa bảng ${entity.title || "này"}?`, text: text.filter(Boolean).join(" "), action: "Xóa bảng", cancel: "Không xóa" });
    if (agreed) {
      const at = editor.selected;
      editor.change((manifest) => dropEntity(manifest, manifest.entities[at]));
      select(Math.max(0, at - 1));
    }
  }

  function tableItem(entity, index) {
    const wrong = editor.problemsUnder("entities", index).filter((problem) => problem.path[2] !== "access").length;
    return h(
      "li",
      { "data-key": `bang-${index}` },
      h(
        "button",
        { type: "button", class: "table-item", "aria-current": index === editor.selected && !importing ? "true" : null, onclick: () => select(index) },
        h("span", { class: "table-name" }, entity.title || "Bảng chưa đặt tên", entity.part_of ? h("span", { class: "table-part" }, `Bảng con của ${titleOf(entity.part_of)}`) : null),
        wrong > 0 ? h("span", { class: "tag tag-red" }, String(wrong)) : h("span", { class: "muted number" }, String(entity.fields.length)),
      ),
    );
  }

  function titleOf(name) {
    return editor.manifest.entities.find((entity) => entity.name === name)?.title ?? name;
  }

  function dropped() {
    const found = editor.published.droppedEntities(editor.manifest);
    if (found.length === 0) {
      return null;
    }
    const restore = (entity) => {
      editor.change((manifest) => manifest.entities.push(structuredClone(entity)));
      select(editor.manifest.entities.length - 1);
    };
    return h(
      "div",
      { class: "dropped" },
      h("p", { class: "muted" }, "Bảng đã bỏ, dữ liệu vẫn còn:"),
      found.map((entity) => h("p", { "data-key": `bo-${entity.name}` }, entity.title, h("button", { type: "button", class: "text-button", onclick: () => restore(entity) }, "Dùng lại"))),
    );
  }

  function tables() {
    const { entities } = editor.manifest;
    return h(
      "nav",
      { class: "panel tables", "aria-label": "Các bảng của ứng dụng" },
      h("div", { class: "panel-head" }, h("h2", {}, "Bảng"), button("Thêm bảng", add, { kind: "secondary", symbol: "plus", disabled: entities.length >= ENTITY_LIMIT })),
      entities.length > 0 ? h("ul", { class: "table-list" }, entities.map(tableItem)) : null,
      h("p", { class: "from-sheet" }, h("button", { type: "button", class: "text-button", disabled: entities.length >= ENTITY_LIMIT, onclick: addFromSheet }, "Tạo bảng từ Excel")),
      dropped(),
    );
  }

  function fieldRow(entity, at, field, index) {
    const opened = editor.opened === index;
    const wrong = editor.problemsUnder("entities", at, "fields", index).length > 0;
    return h(
      "li",
      {
        class: ["field-row", opened ? "opened" : "", over === index && dragged !== null ? "over" : ""].filter(Boolean).join(" "),
        "data-key": `truong-${index}`,
        ondragover: (event) => {
          if (dragged !== null) {
            event.preventDefault();
            if (over !== index) {
              over = index;
              refresh();
            }
          }
        },
        ondrop: (event) => {
          event.preventDefault();
          const from = dragged;
          [dragged, over] = [null, null];
          editor.opened = null;
          editor.change((manifest) => moved(manifest.entities[at].fields, from, index));
        },
      },
      h(
        "div",
        { class: "field-line" },
        h(
          "span",
          {
            class: "grip",
            draggable: "true",
            title: "Kéo để đổi thứ tự",
            ondragstart: (event) => {
              dragged = index;
              event.dataTransfer.effectAllowed = "move";
              event.dataTransfer.setData("text/plain", field.title);
            },
            ondragend: () => {
              [dragged, over] = [null, null];
              refresh();
            },
          },
          icon("grip"),
        ),
        h(
          "button",
          {
            type: "button",
            class: "field-open",
            "aria-expanded": String(opened),
            onclick: () => {
              editor.opened = opened ? null : index;
              refresh();
            },
          },
          h("span", { class: "field-title" }, field.title || "Trường chưa đặt tên"),
          h("span", { class: "field-tags" }, fieldTags(field), wrong ? h("span", { class: "tag tag-red" }, "Cần sửa") : null),
          icon(opened ? "up" : "down"),
        ),
      ),
      opened ? fieldEditor(editor, at, index, refresh) : null,
    );
  }

  function typeChoices(at) {
    const choose = (type) => {
      choosing = false;
      editor.openedRule = null;
      editor.change((manifest) => addField(manifest, manifest.entities[at], editor.published, type));
      editor.opened = editor.manifest.entities[at].fields.length - 1;
      refresh();
      focusOn(`truong-${editor.opened}-ten`);
    };
    const offered = (computed) =>
      h(
        "ul",
        {},
        TYPES.filter((item) => Boolean(item.computed) === computed).map(({ type, title, about }) =>
          h("li", {}, h("button", { type: "button", class: "type-choice", onclick: () => choose(type) }, h("strong", {}, title), h("span", {}, about))),
        ),
      );
    return h(
      "div",
      { class: "type-choices" },
      h("p", { class: "muted" }, "Trường mới do người dùng nhập:"),
      offered(false),
      h("p", { class: "muted" }, "Hoặc do hệ thống tự tính:"),
      offered(true),
    );
  }

  function droppedFields(entity, at) {
    const found = editor.published.droppedFields(entity).filter((field) => !field.entity || editor.manifest.entities.some((item) => item.name === field.entity));
    if (found.length === 0) {
      return null;
    }
    return h(
      "p",
      { class: "dropped-fields" },
      h("span", { class: "muted" }, "Trường đã bỏ, dữ liệu vẫn còn:"),
      found.map((field) =>
        h(
          "span",
          { "data-key": `bo-${field.name}` },
          field.title,
          h("button", { type: "button", class: "text-button", onclick: () => editor.change((manifest) => manifest.entities[at].fields.push(structuredClone(field))) }, "Dùng lại"),
        ),
      ),
    );
  }

  function parentInput(entity, at) {
    const holders = mayHold(editor.manifest, entity);
    if (holders.length === 0) {
      return null;
    }
    const wrong = editor.problemAt("entities", at, "part_of");
    return labeled(
      PARENT,
      "Là bảng con của",
      selectInput(PARENT, entity.part_of ?? "", [ALONE, ...holders.map((item) => ({ value: item.name, title: item.title || "Bảng chưa đặt tên" }))], (value) => editor.change((manifest) => putInside(manifest, manifest.entities[at], value)), {
        disabled: Boolean(editor.published.entity(entity.name)),
      }),
      { problem: wrong && said(wrong), hint: "Dòng của bảng con được nhập ngay trong form của bảng cha, ví dụ các mặt hàng của một đề nghị." },
    );
  }

  function sheetNote(entity, at) {
    if (!entity.rows_from || editor.published.entity(entity.name)) {
      return null;
    }
    const { count, file } = entity.rows_from;
    return h(
      "div",
      { class: "notice notice-info sheet-rows", role: "status" },
      h("p", {}, `${count.toLocaleString("vi-VN")} dòng của file ${file} được thêm vào bảng khi phát hành. `, h("button", { type: "button", class: "text-button", onclick: () => editor.change((manifest) => delete manifest.entities[at].rows_from) }, "Bỏ các dòng này")),
    );
  }

  function table(entity, at) {
    const wrong = editor.problemAt("entities", at, "title") ?? editor.problemAt("entities", at, "name");
    const free = (field) => !field.viewers?.length || field.name === entity.label;
    const texts = entity.fields.filter((field) => field.title && free(field) && (NAMING.has(typeOf(field)) || (field.type === "formula" && editor.kinds[`${entity.name}.${field.name}`] === "text")));
    return panel(
      entity.title || "Bảng chưa đặt tên",
      [
        h(
          "div",
          { class: "fields" },
          labeled(
            NAME,
            "Tên bảng",
            textInput(NAME, entity.title, (typed) => editor.change((manifest) => retitleEntity(manifest, editor.published, manifest.entities[at], typed), `${at}-${NAME}`), {
              maxlength: "100",
              placeholder: "Ví dụ: Thiết bị",
              onblur: refresh,
            }),
            { needed: true, problem: wrong && said(wrong), hint: entity.part_of ? "Tên này hiện ở đầu phần nhập các dòng con." : "Mỗi bảng là một loại dữ liệu, và là một mục trên menu của ứng dụng." },
          ),
          parentInput(entity, at),
          entity.part_of
            ? null
            : labeled(
            LABEL,
            "Trường làm tên của mỗi dòng",
            selectInput(LABEL, entity.label ?? "", [AUTOMATIC, ...texts.map((field) => ({ value: field.name, title: field.title }))], (value) =>
              editor.change((manifest) => {
                if (value) {
                  manifest.entities[at].label = value;
                } else {
                  delete manifest.entities[at].label;
                }
              }),
            ),
            { hint: "Tên này hiện ở danh sách và khi bảng khác liên kết tới." },
          ),
        ),
        entity.part_of
          ? null
          : h("div", { class: "field-ticks" }, tick(COMMENTS, "Cho trao đổi ở từng dòng", entity.comments, (checked) => editor.change((manifest) => talk(manifest, manifest.entities[at], checked)), "Ai xem được dòng thì viết được, nhắc tên người khác và đính kèm file.")),
        sheetNote(entity, at),
        h("h3", { class: "part" }, "Các trường"),
        h("ol", { class: "field-list" }, entity.fields.map((field, index) => fieldRow(entity, at, field, index))),
        droppedFields(entity, at),
        choosing
          ? typeChoices(at)
          : button(
              "Thêm trường",
              () => {
                choosing = true;
                editor.opened = null;
                refresh();
              },
              { kind: "secondary", symbol: "plus", disabled: entity.fields.length >= FIELD_LIMIT },
            ),
        rulesEditor(editor, at, refresh),
      ],
      { tools: button("Xóa bảng", () => removeTable(entity), { kind: "danger-line", symbol: "trash" }) },
    );
  }

  function draw() {
    const { entities } = editor.manifest;
    const entity = entities[editor.selected];
    return h(
      "div",
      { class: "builder" },
      tables(),
      h(
        "div",
        { class: "builder-main" },
        importing
          ? importing.node
          : entity
          ? table(entity, editor.selected)
          : panel("Bắt đầu", [h("p", { class: "lead" }, "Ứng dụng chưa có bảng nào. Hãy thêm bảng đầu tiên, ví dụ Đơn nghỉ phép, Thiết bị hoặc Khách hàng."), h("div", { class: "actions" }, button("Thêm bảng", add, { symbol: "plus" }), button("Tạo bảng từ Excel", addFromSheet, { kind: "secondary" }))]),
      ),
    );
  }

  return view;
}
