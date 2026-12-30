// SPDX-License-Identifier: Apache-2.0
import { h } from "./dom.js";

const TITLE = "dialog-title";

export function confirm({ title, text, action, cancel }) {
  return new Promise((resolve) => {
    const box = h(
      "dialog",
      { class: "dialog", "aria-labelledby": TITLE },
      h("h2", { id: TITLE }, title),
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

// Hộp có form: work trả về lỗi dạng chữ thì hộp còn mở để người dùng sửa
export function ask({ title, text = null, body, action, danger = false, wide = false, work }) {
  return new Promise((resolve) => {
    let result = null;
    const problem = h("p", { class: "field-problem", role: "alert" });
    const save = h("button", { type: "submit", class: danger ? "button button-danger" : "button" }, action);
    const form = h(
      "form",
      { novalidate: true },
      body,
      problem,
      h("div", { class: "actions actions-end dialog-actions" }, h("button", { type: "button", class: "button button-secondary", onclick: () => box.close() }, "Hủy"), save),
    );
    const box = h("dialog", { class: wide ? "dialog dialog-wide" : "dialog", "aria-labelledby": TITLE }, h("h2", { id: TITLE }, title), text ? h("p", {}, text) : null, form);

    async function send(event) {
      event.preventDefault();
      problem.textContent = "";
      save.disabled = true;
      try {
        const wrong = await work((value) => (result = value));
        if (wrong) {
          problem.textContent = wrong;
        } else {
          box.close("yes");
        }
      } catch (error) {
        problem.textContent = error.message;
      } finally {
        save.disabled = false;
      }
    }

    form.addEventListener("submit", send);
    box.addEventListener("close", () => {
      box.remove();
      resolve(box.returnValue === "yes" ? { value: result } : null);
    });
    document.body.append(box);
    box.showModal();
  });
}
