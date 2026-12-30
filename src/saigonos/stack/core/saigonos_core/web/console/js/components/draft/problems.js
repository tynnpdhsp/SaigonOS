// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { placeOf } from "../../model/problems.js";

const SHOWN = 12;

export function problemList(editor, open) {
  const places = editor.problems.map((problem) => placeOf(problem, editor.manifest));
  const visit = (place) => {
    if (place.entity !== null) {
      editor.selected = place.entity;
      editor.opened = place.field;
      editor.openedRule = place.rule;
      editor.openedStep = place.step ?? null;
      editor.area = "table";
    } else if (place.area) {
      editor.area = place.area;
      editor.openedStep = place.step ?? null;
    }
    open(place.tab);
  };
  return h(
    "div",
    {},
    h("p", { class: "lead" }, `Còn ${places.length} chỗ cần sửa:`),
    h(
      "ul",
      { class: "problem-list" },
      places.slice(0, SHOWN).map((place) => h("li", {}, h("span", {}, h("strong", {}, place.where), ` ${place.text}`), h("button", { type: "button", class: "text-button", onclick: () => visit(place) }, "Sửa"))),
    ),
    places.length > SHOWN ? h("p", { class: "muted" }, `Và ${places.length - SHOWN} chỗ khác.`) : null,
  );
}
