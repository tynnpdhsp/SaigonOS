// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { labeled, textInput } from "../../../../shared/js/components/labeled.js";
import { button, outside } from "../../../../shared/js/components/link.js";
import { live } from "../../../../shared/js/components/morph.js";
import { panel } from "../../../../shared/js/components/panel.js";
import { slug } from "../../../../shared/js/utils/names.js";
import { said } from "../../model/problems.js";
import { renameDraft } from "../../services/drafts.js";

const TITLE = "ten-ung-dung";
const ADDRESS = "dia-chi";

function askAddress(editor, done) {
  const input = textInput(ADDRESS, editor.manifest.name, () => problem.replaceChildren(), { maxlength: "32" });
  const problem = h("p", { class: "field-problem", role: "alert" });
  const box = h(
    "dialog",
    { class: "dialog", "aria-labelledby": "dialog-title" },
    h("h2", { id: "dialog-title" }, "Đổi địa chỉ của ứng dụng"),
    h("p", {}, "Người dùng mở ứng dụng ở địa chỉ này. Sau khi phát hành thì không đổi được nữa."),
    h("form", { method: "dialog", onsubmit: send }, labeled(ADDRESS, "Phần cuối của địa chỉ", input, { hint: "Gồm chữ thường không dấu, chữ số và dấu gạch ngang." }), problem, h(
      "div",
      { class: "actions actions-end dialog-actions" },
      h("button", { type: "button", class: "button button-secondary", onclick: () => box.close() }, "Hủy"),
      h("button", { type: "submit", class: "button" }, "Đổi địa chỉ"),
    )),
  );

  async function send(event) {
    event.preventDefault();
    const name = slug(input.value, "-");
    input.value = name;
    try {
      await editor.flush();
      await renameDraft(editor.id, name);
      box.close();
      done();
    } catch (error) {
      problem.replaceChildren(error.status === 422 ? "Hãy nhập ít nhất một chữ cái ở đầu." : error.message);
    }
  }

  box.onclose = () => box.remove();
  document.body.append(box);
  box.showModal();
}

export function infoView({ editor, open }) {
  const problem = () => {
    const found = editor.problemAt("title");
    return found && said(found);
  };
  const view = live(() => {
    const { name, title } = editor.manifest;
    const address = `/apps/${name}/`;
    const published = editor.published.version !== null;
    return h(
      "div",
      {},
      panel(
        "Thông tin",
        h(
          "div",
          { class: "fields" },
          labeled(
            TITLE,
            "Tên ứng dụng",
            textInput(TITLE, title, (typed) => editor.change((manifest) => (manifest.title = typed), TITLE), { maxlength: "100", onblur: () => view.refresh() }),
            { needed: true, problem: problem(), hint: "Tên này hiện ở đầu menu của ứng dụng và ở trang đăng nhập." },
          ),
          h(
            "div",
            { class: "field" },
            h("span", { class: "field-label" }, "Địa chỉ"),
            h("div", { class: "address" }, h("span", {}, published ? outside(address, address) : address), published ? null : button("Đổi", () => askAddress(editor, open), { kind: "secondary" })),
            h("p", { class: "field-hint" }, published ? "Ứng dụng đã phát hành nên địa chỉ giữ nguyên." : "Địa chỉ giữ nguyên sau lần phát hành đầu tiên."),
          ),
        ),
      ),
    );
  });
  return view;
}
