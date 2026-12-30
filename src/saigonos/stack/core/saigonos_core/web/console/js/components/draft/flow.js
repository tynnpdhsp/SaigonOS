// SPDX-License-Identifier: Apache-2.0
import { confirm } from "../../../../shared/js/components/dialog.js";
import { h } from "../../../../shared/js/components/dom.js";
import { selectInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { live } from "../../../../shared/js/components/morph.js";
import { panel } from "../../../../shared/js/components/panel.js";
import { ACTION_LIMIT, addAction, addState, droppedStates, replaceState, STATE_LIMIT } from "../../model/flows.js";
import { forgetFlow } from "../../model/follow.js";
import { said } from "../../model/problems.js";
import { flowParts } from "./flowparts.js";
import { flowPicture } from "./flowpicture.js";
import { flowStart } from "./flowstart.js";
import { focusOn } from "./focus.js";

const NO_TABLE = "Ứng dụng chưa có bảng nào. Hãy thêm bảng ở mục Dữ liệu trước.";
const NOT_MOVED = { value: "", title: "Chưa chọn" };

export function flowView({ editor }) {
  const refresh = () => view.refresh();
  const first = editor.manifest.entities.findIndex((entity) => !entity.part_of);
  if (editor.manifest.entities[editor.selected]?.part_of) {
    editor.selected = Math.max(0, first);
  }
  let starting = null;
  let startingAt = null;
  const view = live(draw);

  function select(index) {
    editor.selected = index;
    editor.openedStep = null;
    starting = null;
    refresh();
  }

  function toggle(part, index) {
    const same = editor.openedStep?.part === part && editor.openedStep.index === index;
    editor.openedStep = same ? null : { part, index };
    refresh();
  }

  function open(part, index) {
    editor.openedStep = { part, index };
    refresh();
    requestAnimationFrame(() => document.querySelector(`[data-key="${part}-${index}"]`)?.scrollIntoView({ block: "center", behavior: "smooth" }));
  }

  async function removeFlow(at) {
    const entity = editor.manifest.entities[at];
    const kept = editor.published.entity(entity.name)?.workflow ? " Trạng thái của các dòng được giữ lại sau khi phát hành." : "";
    if (await confirm({ title: `Bỏ quy trình của bảng ${entity.title}?`, text: `Các bước đã soạn bị xóa. Bấm Hoàn tác để lấy lại.${kept}`, action: "Bỏ quy trình", cancel: "Không bỏ" })) {
      editor.openedStep = null;
      editor.change((manifest) => {
        delete manifest.entities[at].workflow;
        manifest.entities[at].fields.forEach((field) => delete field.at);
        forgetFlow(manifest, manifest.entities[at]);
      });
    }
  }

  function tables() {
    return h(
      "nav",
      { class: "panel tables", "aria-label": "Các bảng của ứng dụng" },
      h("div", { class: "panel-head" }, h("h2", {}, "Bảng")),
      h(
        "ul",
        { class: "table-list" },
        editor.manifest.entities.map((entity, index) => {
          if (entity.part_of) {
            return null;
          }
          const wrong = editor.problemsUnder("entities", index, "workflow").length;
          return h(
            "li",
            { "data-key": `bang-${index}` },
            h(
              "button",
              { type: "button", class: "table-item", "aria-current": index === editor.selected ? "true" : null, onclick: () => select(index) },
              h("span", { class: "table-name" }, entity.title || "Bảng chưa đặt tên", h("span", { class: "table-part" }, entity.workflow ? `${entity.workflow.states.length} trạng thái` : "Chưa có quy trình")),
              wrong > 0 ? h("span", { class: "tag tag-red" }, String(wrong)) : null,
            ),
          );
        }),
      ),
    );
  }

  function gone(at, flow, published) {
    const dropped = droppedStates(flow, published);
    if (dropped.length === 0) {
      return null;
    }
    const others = flow.states.filter((state) => state.title).map(({ name, title }) => ({ value: name, title }));
    return h(
      "ul",
      { class: "gone-choices" },
      dropped.map((state) => {
        const box = `da-bo-${state.name}`;
        return h("li", { class: "gone-choice", "data-key": box }, h("label", { for: box }, `Dòng đang ở ${state.title} chuyển sang`), selectInput(box, state.moved, [NOT_MOVED, ...others], (value) => editor.change((manifest) => replaceState(manifest.entities[at].workflow, state.name, value))));
      }),
    );
  }

  function steps(entity, at) {
    const flow = entity.workflow;
    const published = editor.published.entity(entity.name)?.workflow ?? null;
    const parts = flowParts(editor, at, refresh, toggle);
    const { part, index } = editor.openedStep ?? {};
    const general = [editor.problemAt("entities", at, "workflow"), editor.problemAt("entities", at, "workflow", "states"), editor.problemAt("entities", at, "workflow", "actions"), editor.problemAt("entities", at, "workflow", "existing")].filter(Boolean);
    const add = (kind) => {
      editor.change((manifest) => (kind === "states" ? addState : addAction)(manifest.entities[at], published));
      editor.openedStep = { part: kind, index: editor.manifest.entities[at].workflow[kind].length - 1 };
      refresh();
      focusOn(`${kind}-${editor.openedStep.index}-${kind === "states" ? "ten" : "chu"}`);
    };
    return [
      flowPicture(flow, { openState: (place) => open("states", place), openAction: (place) => open("actions", place), chosenState: part === "states" ? index : null, chosenAction: part === "actions" ? index : null }),
      general.map((problem) => h("p", { class: "field-problem" }, said(problem))),
      h("h3", { class: "part" }, "Các trạng thái"),
      h("ol", { class: "field-list" }, parts.states()),
      gone(at, flow, published),
      button("Thêm trạng thái", () => add("states"), { kind: "secondary", symbol: "plus", disabled: flow.states.length >= STATE_LIMIT }),
      h("h3", { class: "part" }, "Các hành động"),
      h("ol", { class: "field-list" }, parts.actions()),
      button("Thêm hành động", () => add("actions"), { kind: "secondary", symbol: "plus", disabled: flow.actions.length >= ACTION_LIMIT }),
    ];
  }

  function draw() {
    const at = editor.selected;
    const entity = editor.manifest.entities[at];
    if (!entity || entity.part_of) {
      return h("div", {}, panel("Quy trình", h("p", { class: "empty" }, NO_TABLE)));
    }
    if (!entity.workflow && (!starting || startingAt !== at)) {
      startingAt = at;
      starting = flowStart(editor, at, refresh, () => (starting = null));
    }
    const title = entity.title || "Bảng chưa đặt tên";
    return h(
      "div",
      { class: "builder" },
      tables(),
      h(
        "div",
        { class: "builder-main" },
        entity.workflow
          ? panel(`Quy trình của ${title}`, steps(entity, at), { tools: button("Bỏ quy trình", () => removeFlow(at), { kind: "danger-line", symbol: "trash" }) })
          : panel(`${title} chưa có quy trình`, starting()),
      ),
    );
  }

  return view;
}
