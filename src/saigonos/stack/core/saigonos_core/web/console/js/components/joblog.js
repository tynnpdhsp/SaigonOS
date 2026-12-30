// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";

export function jobLog(items) {
  return h("ol", { class: "job-log", "aria-live": "polite" }, items.map((item) => h("li", {}, item)));
}
