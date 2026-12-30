// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { labeled, textInput, tick } from "../../../shared/js/components/labeled.js";
import { newPassword } from "../utils/people.js";

export const withPassword = (before, password, after) => [[before, h("code", { class: "secret" }, password), after]];

export function askPassword(name, save) {
  return new Promise((resolve) => {
    const problem = h("p", { class: "field-problem", role: "alert" });
    const input = textInput("mat-khau-moi", newPassword(), () => problem.replaceChildren(), { maxlength: "100" });
    let temporary = true;
    const box = h(
      "dialog",
      { class: "dialog", "aria-labelledby": "dialog-title" },
      h("h2", { id: "dialog-title" }, `Đặt lại mật khẩu của ${name}`),
      h("p", {}, "Hãy chép mật khẩu này và gửi cho người dùng. Hệ thống không cho xem lại."),
      h(
        "form",
        { novalidate: true, onsubmit: send },
        labeled("mat-khau-moi", "Mật khẩu mới", input),
        problem,
        tick("mat-khau-tam", "Bắt đổi mật khẩu ở lần đăng nhập tiếp theo", true, (checked) => (temporary = checked)),
        h(
          "div",
          { class: "actions actions-end dialog-actions" },
          h("button", { type: "button", class: "button button-secondary", onclick: () => box.close() }, "Hủy"),
          h("button", { type: "submit", class: "button" }, "Đặt mật khẩu"),
        ),
      ),
    );
    let done = null;

    async function send(event) {
      event.preventDefault();
      try {
        await save(input.value, temporary);
        done = input.value;
        box.close();
      } catch (error) {
        problem.replaceChildren(error.message);
      }
    }

    box.onclose = () => {
      box.remove();
      resolve(done);
    };
    document.body.append(box);
    box.showModal();
    input.select();
  });
}
