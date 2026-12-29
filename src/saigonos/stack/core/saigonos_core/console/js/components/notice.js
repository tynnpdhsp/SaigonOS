// SPDX-License-Identifier: Apache-2.0
import { h } from "./dom.js";

export function notice(kind, content) {
  const items = Array.isArray(content) ? content : [content];
  const text =
    items.length > 1
      ? h("ul", {}, items.map((item) => h("li", {}, item)))
      : h("p", {}, items[0]);
  return h("div", { class: `notice notice-${kind}`, role: kind === "error" ? "alert" : "status" }, text);
}
