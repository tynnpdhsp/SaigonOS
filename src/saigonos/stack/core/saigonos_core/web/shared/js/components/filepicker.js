// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "./dom.js";

export function filePicker(id, text, onchoose, { accept, many = false } = {}) {
  const input = h("input", {
    id,
    type: "file",
    accept,
    multiple: many,
    onchange: (event) => {
      event.stopPropagation();
      const chosen = [...input.files];
      input.value = "";
      if (chosen.length > 0) {
        onchoose(chosen);
      }
    },
  });
  return { input, node: h("div", { class: "file-picker" }, input, h("label", { for: id, class: "button button-secondary" }, icon("plus"), text)) };
}
