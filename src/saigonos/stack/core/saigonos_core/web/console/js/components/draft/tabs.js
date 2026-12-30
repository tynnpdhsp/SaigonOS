// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { labeled, textInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { partsFor } from "../../model/follow.js";
import { moved } from "../../model/manifest.js";
import { said } from "../../model/problems.js";
import { PARTS, splitTabs, TAB_LIMIT } from "../../model/screens.js";
import { chosenList, openedRow } from "./pieces.js";

const ABOUT = "Trang chi tiết hiện khi bấm vào một dòng. Bảng có nhiều phần thì chia thành các thẻ cho dễ đọc.";

export function tabsPanel({ editor, at, toggle, refresh }) {
  const entity = editor.manifest.entities[at];
  const tabs = entity.tabs ?? [];
  const known = partsFor(editor.manifest, entity);
  const used = tabs.flatMap((tab) => tab.parts);
  const free = known.filter((part) => !used.includes(part));
  const step = editor.openedStep;
  const change = (edit, key = null) =>
    editor.change((manifest) => {
      const target = manifest.entities[at];
      edit(target.tabs, target);
      if (target.tabs?.length === 0) {
        delete target.tabs;
      }
    }, key && `${at}-the-${key}`);

  if (tabs.length === 0) {
    return [h("p", { class: "lead" }, ABOUT), h("p", { class: "field-hint condition-none" }, "Mọi phần đang nằm trên một trang."), button("Chia thành các thẻ", () => editor.change((manifest) => splitTabs(manifest, manifest.entities[at])), { kind: "secondary", symbol: "plus" })];
  }

  function tabRow(tab, index) {
    const id = (part) => `the-${index}-${part}`;
    const problem = (...path) => {
      const [found] = editor.problemsUnder("entities", at, "tabs", index, ...path);
      return found && said(found);
    };
    const details = () =>
      h(
        "div",
        { class: "field-editor" },
        h(
          "div",
          { class: "fields" },
          labeled(id("ten"), "Chữ trên thẻ", textInput(id("ten"), tab.title, (typed) => change((list) => (list[index].title = typed), id("ten")), { maxlength: "100", onblur: refresh }), { needed: true, problem: problem("title") }),
          chosenList({
            id: id("phan"),
            title: "Các phần trong thẻ",
            names: tab.parts,
            options: [...tab.parts, ...free].map((part) => ({ value: part, title: PARTS[part] })),
            change: (edit) => change((list) => edit(list[index].parts)),
            add: "Thêm phần",
            problem: tab.parts.length === 0 ? "Hãy chọn ít nhất một phần." : problem("parts"),
          }),
        ),
        h(
          "div",
          { class: "actions" },
          button("Lên trên", () => {
            editor.openedStep = { part: "tabs", index: index - 1 };
            change((list) => moved(list, index, index - 1));
          }, { kind: "secondary", symbol: "up", disabled: index === 0 }),
          button("Xóa thẻ", () => {
            editor.openedStep = null;
            change((list) => list.splice(index, 1));
          }, { kind: "danger-line", symbol: "trash" }),
        ),
      );
    return openedRow({ key: `tabs-${index}`, opened: step?.part === "tabs" && step.index === index, title: tab.title || "Thẻ chưa có tên", sentence: tab.parts.map((part) => PARTS[part]).join(", ") || "Chưa có phần nào", wrong: Boolean(problem()), toggle: () => toggle("tabs", index), details });
  }

  return [
    h("p", { class: "lead" }, ABOUT),
    h("ol", { class: "field-list" }, tabs.map(tabRow)),
    free.length > 0 ? h("p", { class: "field-hint condition-none" }, `Chưa nằm trong thẻ nào nên không hiện: ${free.map((part) => PARTS[part]).join(", ")}.`) : null,
    h(
      "div",
      { class: "actions" },
      button("Thêm thẻ", () => {
        change((list) => list.push({ title: "", parts: free.slice(0, 1) }));
        editor.openedStep = { part: "tabs", index: tabs.length };
        refresh();
      }, { kind: "secondary", symbol: "plus", disabled: tabs.length >= TAB_LIMIT || free.length === 0 }),
      button("Gộp lại một trang", () => {
        editor.openedStep = null;
        editor.change((manifest) => delete manifest.entities[at].tabs);
      }, { kind: "secondary" }),
    ),
  ];
}
