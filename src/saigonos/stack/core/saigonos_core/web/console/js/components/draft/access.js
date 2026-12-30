// SPDX-License-Identifier: Apache-2.0
import { confirm } from "../../../../shared/js/components/dialog.js";
import { h, icon } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput, tick } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { live } from "../../../../shared/js/components/morph.js";
import { notice } from "../../../../shared/js/components/notice.js";
import { panel } from "../../../../shared/js/components/panel.js";
import { addRole, changedRights, describeRole, dropRole, giveRights, levelOf, LEVELS, rightsOf, scopesOf } from "../../model/manifest.js";
import { said } from "../../model/problems.js";
import { focusOn } from "./focus.js";

const CUSTOM = { value: "custom", title: "Tự chọn…" };
const SCOPED = [
  { right: "read", title: "Xem" },
  { right: "update", title: "Sửa" },
  { right: "delete", title: "Xóa" },
];

const inner = (title) => title.charAt(0).toLowerCase() + title.slice(1);

function summary(entity, rights) {
  const rows = scopesOf(entity).map(({ scope, short }) => {
    const given = SCOPED.filter(({ right }) => rights[right]?.includes(scope)).map(({ title }) => inner(title));
    return given.length > 0 ? `${short}: ${given.join(", ")}` : null;
  });
  return [...rows, rights.create ? "Được thêm dòng mới" : null].filter(Boolean);
}

function askRights(entity, role, start) {
  return new Promise((resolve) => {
    let rights = { ...start };
    const change = (right, scope) => (event) => {
      rights = changedRights(entity, rights, right, scope, event.target.checked);
      view.refresh();
    };
    const cellOf = ({ right, title }, { scope, title: rows }) => {
      const covered = scope !== "all" && rights[right]?.includes("all");
      const checked = covered || Boolean(rights[right]?.includes(scope));
      return h("td", { "data-key": `${right}-${scope}` }, h("input", { id: `quyen-${right}-${scope}`, type: "checkbox", checked, disabled: covered, "aria-label": `${title} ${inner(rows)}`, onchange: change(right, scope) }));
    };
    const view = live(() =>
      h(
        "div",
        {},
        h(
          "div",
          { class: "table-wrap" },
          h(
            "table",
            { class: "scopes" },
            h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Các dòng"), SCOPED.map(({ title }) => h("th", { scope: "col" }, title)))),
            h("tbody", {}, scopesOf(entity).map((row) => h("tr", { "data-key": row.scope }, h("th", { scope: "row" }, row.title), SCOPED.map((part) => cellOf(part, row))))),
          ),
        ),
        tick("quyen-create", "Thêm được dòng mới", Boolean(rights.create), (checked) => {
          rights = changedRights(entity, checked ? rights : { ...rights, create: [] }, "create", "all", checked);
          view.refresh();
        }),
      ),
    );
    const box = h(
      "dialog",
      { class: "dialog dialog-scopes", "aria-labelledby": "dialog-title" },
      h("h2", { id: "dialog-title" }, `${role.description}: quyền ở bảng ${entity.title}`),
      h("p", {}, "Dòng của mình là dòng do chính người đó thêm. Đơn vị của mỗi người được đặt ở trang Người dùng. Người sửa hoặc xóa được thì cũng xem được."),
      view.node,
      h(
        "div",
        { class: "actions actions-end dialog-actions" },
        h("button", { type: "button", class: "button button-secondary", onclick: () => box.close() }, "Hủy"),
        h("button", { type: "button", class: "button", onclick: () => box.close("yes") }, "Dùng quyền này"),
      ),
    );
    box.onclose = () => {
      box.remove();
      resolve(box.returnValue === "yes" ? rights : null);
    };
    document.body.append(box);
    box.showModal();
  });
}

export function accessView({ editor }) {
  const refresh = () => view.refresh();
  const view = live(draw);

  function add() {
    editor.change((manifest) => addRole(manifest, editor.published, ""));
    refresh();
    focusOn(`vai-tro-${editor.manifest.roles.length - 1}`);
  }

  async function remove(role, index) {
    const text = "Vai trò bị gỡ khỏi mọi bảng. Người đang có vai trò này không còn dùng được các quyền đó sau khi phát hành.";
    if (!editor.published.role(role.name) || (await confirm({ title: `Xóa vai trò ${role.description}?`, text, action: "Xóa vai trò", cancel: "Không xóa" }))) {
      editor.change((manifest) => dropRole(manifest, manifest.roles[index]));
    }
  }

  function roleRow(role, index) {
    const id = `vai-tro-${index}`;
    const wrong = editor.problemAt("roles", index, "description");
    return h(
      "li",
      { class: "role-row", "data-key": id },
      labeled(
        id,
        `Vai trò ${index + 1}`,
        textInput(id, role.description, (typed) => editor.change((manifest) => describeRole(manifest, editor.published, manifest.roles[index], typed), id), {
          maxlength: "255",
          placeholder: "Ví dụ: Trưởng phòng",
          onblur: refresh,
        }),
        { problem: wrong && said(wrong) },
      ),
      h(
        "button",
        { type: "button", class: "icon-button small", "aria-label": `Xóa vai trò ${role.description}`, disabled: editor.manifest.roles.length === 1, onclick: () => remove(role, index) },
        icon("trash"),
      ),
    );
  }

  async function choose(at, role, level) {
    const entity = editor.manifest.entities[at];
    const rights = level === CUSTOM.value ? await askRights(entity, role, rightsOf(entity, role.name)) : LEVELS.find((item) => item.level === level).rights;
    if (rights) {
      editor.change((manifest) => giveRights(manifest, manifest.entities[at], role.name, rights));
    }
    refresh();
  }

  function cell(entity, at, role, place) {
    const rights = rightsOf(entity, role.name);
    const level = levelOf(rights);
    const custom = level === CUSTOM.value;
    const id = `muc-${at}-${place}`;
    const items = [...LEVELS.map((item) => ({ value: item.level, title: item.title })), CUSTOM];
    return h(
      "td",
      { "data-key": id },
      selectInput(id, level, items, (value) => choose(at, role, value), { "aria-label": `Quyền của ${role.description} ở bảng ${entity.title}` }),
      custom ? h("button", { type: "button", class: "text-button rights-text", onclick: () => choose(at, role, CUSTOM.value) }, summary(entity, rights).map((line) => h("span", {}, line))) : null,
    );
  }

  function draw() {
    const { roles, entities } = editor.manifest;
    const missing = editor.problems.filter((problem) => problem.path[0] === "entities" && problem.path[2] === "access");
    const parts = entities.filter((entity) => entity.part_of).map((entity) => entity.title);
    return h(
      "div",
      {},
      panel("Vai trò", [
        h("p", { class: "lead" }, "Mỗi vai trò là một nhóm người dùng có cùng quyền. Sau khi phát hành, bạn chọn ai giữ vai trò nào."),
        h("ol", { class: "role-rows" }, roles.map(roleRow)),
        button("Thêm vai trò", add, { kind: "secondary", symbol: "plus" }),
      ]),
      entities.length > 0
        ? panel(
            "Quyền ở từng bảng",
            [
              missing.length > 0 ? notice("error", missing.map((problem) => `Bảng ${entities[problem.path[1]]?.title}: ${said(problem)}`)) : null,
              h(
                "div",
                { class: "table-wrap" },
                h(
                  "table",
                  { class: "rights-table" },
                  h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Bảng"), roles.map((role, place) => h("th", { scope: "col", "data-key": `cot-${place}` }, role.description || `Vai trò ${place + 1}`)))),
                  h(
                    "tbody",
                    {},
                    entities.map((entity, at) =>
                      entity.part_of ? null : h("tr", { "data-key": `dong-${at}` }, h("th", { scope: "row" }, entity.title || "Bảng chưa đặt tên"), roles.map((role, place) => cell(entity, at, role, place))),
                    ),
                  ),
                ),
              ),
              parts.length > 0 ? h("p", { class: "muted table-note" }, `Quyền ở bảng con (${parts.join(", ")}) theo bảng cha: ai sửa được dòng cha thì sửa được các dòng con.`) : null,
            ],
            { flush: true },
          )
        : null,
    );
  }

  return view;
}
