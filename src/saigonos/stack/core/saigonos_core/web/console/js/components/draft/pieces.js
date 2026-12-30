// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput } from "../../../../shared/js/components/labeled.js";
import { moved } from "../../model/manifest.js";
import { columnOf, EACH, isDay } from "../../model/screens.js";

export const named = (fields) => fields.map((field) => ({ value: field.name, title: field.title }));

export const check = (id, title, checked, onchange) => h("label", { class: "choice", "data-key": id }, h("input", { id, type: "checkbox", checked, onchange: (event) => onchange(event.target.checked) }), h("span", {}, title));

export const small = (symbol, label, onclick, disabled = false) => h("button", { type: "button", class: "icon-button small", "aria-label": label, title: label, disabled, onclick }, icon(symbol));

let dragged = null;

// Danh sách có thứ tự, chọn thêm ở ô bên dưới, đổi chỗ bằng nút hoặc kéo
export function chosenList({ id, title, names, options, change, add, most = 20, hint = null, problem = null }) {
  const left = options.filter((option) => !names.includes(option.value));
  const titleOf = (name) => options.find((option) => option.value === name)?.title ?? name;
  const move = (from, to) => change((list) => moved(list, from, to));
  return h(
    "div",
    { class: "field field-wide", "data-key": id },
    h("span", { class: "field-label" }, title),
    names.length > 0
      ? h(
          "ol",
          { class: "picked" },
          names.map((name, place) =>
            h(
              "li",
              {
                "data-key": `${id}-${name}`,
                draggable: "true",
                ondragstart: (event) => {
                  dragged = { id, place };
                  event.dataTransfer.effectAllowed = "move";
                  event.dataTransfer.setData("text/plain", titleOf(name));
                },
                ondragover: (event) => dragged?.id === id && event.preventDefault(),
                ondrop: (event) => {
                  event.preventDefault();
                  if (dragged?.id === id && dragged.place !== place) {
                    move(dragged.place, place);
                  }
                  dragged = null;
                },
              },
              small("back", `Chuyển ${titleOf(name)} lên trước`, () => move(place, place - 1), place === 0),
              h("span", {}, titleOf(name)),
              small("right", `Chuyển ${titleOf(name)} ra sau`, () => move(place, place + 1), place === names.length - 1),
              small("close", `Bỏ ${titleOf(name)}`, () => change((list) => list.splice(place, 1))),
            ),
          ),
        )
      : null,
    left.length > 0 && names.length < most ? selectInput(`${id}-them`, "", [{ value: "", title: add }, ...left], (name) => name && change((list) => list.push(name)), { "aria-label": add }) : null,
    hint ? h("p", { class: "field-hint" }, hint) : null,
    problem ? h("p", { class: "field-problem" }, problem) : null,
  );
}

// Trường để gom nhóm, kèm cách gom khi đó là ngày
export function sideInput({ id, title, side, fields, entity, kinds, none = null, put, problem = null }) {
  const day = side && columnOf(entity, side.field) && isDay(entity, columnOf(entity, side.field), kinds);
  const known = fields.some((field) => field.name === side?.field);
  const field = selectInput(id, side?.field ?? "", [...(none ? [{ value: "", title: none }] : known ? [] : [{ value: side?.field ?? "", title: "Chọn trường" }]), ...named(fields)], (name) => put({ field: name }));
  return labeled(id, title, day ? h("div", { class: "pair" }, field, selectInput(`${id}-each`, side.each ?? "month", EACH, (each) => put({ field: side.field, each }), { "aria-label": "Gom theo" })) : field, { problem });
}

export function rolesInput({ id, title, hint, manifest, roles = [], change }) {
  return h(
    "div",
    { class: "field field-wide", "data-key": id },
    h("span", { class: "field-label" }, title),
    h(
      "div",
      { class: "choices tight" },
      manifest.roles.filter((role) => role.description).map((role, place) => check(`${id}-${place}`, role.description, roles.includes(role.name), (checked) => change(checked ? [...roles, role.name] : roles.filter((name) => name !== role.name)))),
    ),
    h("p", { class: "field-hint" }, hint),
  );
}

export function placeNav({ title, label, places, chosen, choose }) {
  return h(
    "nav",
    { class: "panel tables", "aria-label": label },
    h("div", { class: "panel-head" }, h("h2", {}, title)),
    h(
      "ul",
      { class: "table-list" },
      places.map(({ key, name, note, wrong }) =>
        h(
          "li",
          { "data-key": `muc-${key}` },
          h(
            "button",
            { type: "button", class: "table-item", "aria-current": key === chosen ? "true" : null, onclick: () => choose(key) },
            h("span", { class: "table-name" }, name, note ? h("span", { class: "table-part" }, note) : null),
            wrong > 0 ? h("span", { class: "tag tag-red" }, String(wrong)) : null,
          ),
        ),
      ),
    ),
  );
}

export function openedRow({ key, opened, title, sentence, tags = [], wrong, toggle, details }) {
  return h(
    "li",
    { class: opened ? "field-row opened" : "field-row", "data-key": key },
    h(
      "div",
      { class: "field-line" },
      h(
        "button",
        { type: "button", class: "field-open rule-open", "aria-expanded": String(opened), onclick: toggle },
        h("span", { class: "field-title" }, h("strong", {}, title), sentence ? h("span", { class: "flow-sentence" }, sentence) : null),
        h("span", { class: "field-tags" }, tags.map((text) => h("span", { class: "tag tag-gray" }, text)), wrong ? h("span", { class: "tag tag-red" }, "Cần sửa") : null),
        icon(opened ? "up" : "down"),
      ),
    ),
    opened ? details() : null,
  );
}

export const typeChoices = (lead, options, choose) =>
  h(
    "div",
    { class: "type-choices" },
    h("p", { class: "muted" }, lead),
    h("ul", {}, options.map(({ kind, title, about, lacks }) => h("li", {}, h("button", { type: "button", class: "type-choice", disabled: Boolean(lacks), onclick: () => choose(kind) }, h("strong", {}, title), h("span", {}, lacks ?? about))))),
  );
