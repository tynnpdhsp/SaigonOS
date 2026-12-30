// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { accountForm } from "../components/accountform.js";
import { withPassword } from "../components/password.js";
import { createUser } from "../services/keycloak.js";
import { knownUnits } from "../services/units.js";

export async function newUserPage({ signal, go }) {
  const problem = h("div");
  const form = accountForm({ start: {}, units: await knownUnits(signal) });
  const send = h("button", { type: "submit", class: "button" }, "Tạo tài khoản");

  async function submit(event) {
    event.preventDefault();
    const typed = form.read();
    if (!typed) {
      return;
    }
    send.disabled = true;
    const { person, unit, password } = typed;
    try {
      const id = await createUser({ ...person, attributes: unit ? { unit: [unit] } : {} }, password);
      go(`nguoi-dung/${id}`, withPassword("Đã tạo tài khoản. Mật khẩu lần đầu là ", password, ". Hãy chép lại, gửi cho người dùng, rồi chọn vai trò ở bên dưới."));
    } catch (error) {
      problem.replaceChildren(notice("error", error.message));
      send.disabled = false;
    }
  }

  return {
    title: "Tạo tài khoản",
    text: "Một tài khoản đăng nhập được mọi ứng dụng mà người đó có vai trò.",
    back: ["nguoi-dung", "Người dùng"],
    content: [
      problem,
      h(
        "form",
        { novalidate: true, onsubmit: submit },
        panel("Thông tin", form.node),
        h("div", { class: "actions" }, send),
      ),
    ],
  };
}
