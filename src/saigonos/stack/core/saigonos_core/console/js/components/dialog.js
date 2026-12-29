// SPDX-License-Identifier: Apache-2.0
import { h } from "./dom.js";

export function confirm({ title, text, action, cancel }) {
  return new Promise((resolve) => {
    const box = h(
      "dialog",
      { class: "dialog", "aria-labelledby": "dialog-title" },
      h("h2", { id: "dialog-title" }, title),
      h("p", {}, text),
      h(
        "div",
        { class: "actions actions-end" },
        h("button", { type: "button", class: "button button-secondary", onclick: () => box.close() }, cancel),
        h("button", { type: "button", class: "button button-danger", onclick: () => box.close("yes") }, action),
      ),
    );
    box.addEventListener("close", () => {
      box.remove();
      resolve(box.returnValue === "yes");
    });
    document.body.append(box);
    box.showModal();
  });
}
