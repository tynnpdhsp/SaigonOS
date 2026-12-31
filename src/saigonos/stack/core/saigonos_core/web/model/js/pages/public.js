// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { labeled } from "../../../shared/js/components/labeled.js";
import { button, link } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { details } from "../components/details.js";
import { attached, MOST_FILES } from "../utils/attached.js";
import { formPage } from "./form.js";

const CODE = "ma-tra-cuu";
const THANKS = "Nội dung của bạn đã được gửi.";
const LOOK_UP = "Tra cứu kết quả";
const TOO_MANY = `Mỗi lần gửi đính kèm được tối đa ${MOST_FILES} file.`;
const SENT_AT = { name: "created_at", title: "Lúc gửi", type: "datetime" };

export const pathOf = (form, page = null) => ["gui", form.name, page].filter(Boolean).join("/");

export async function sendPage({ model, entity, form, source, keep, go }) {
  const status = h("p", { class: "public-status", role: "status" });
  const told = (text) => (status.textContent = text);

  async function store(values) {
    if (attached(entity, values).length > MOST_FILES) {
      throw new Error(TOO_MANY);
    }
    try {
      keep(await source.send(entity, values, told));
      go(pathOf(form, "da-gui"));
    } finally {
      told("");
    }
  }

  const { content } = formPage({ model, entity, go }, { title: form.title, back: null, action: "Gửi", store });
  const tools = form.results.length > 0 ? [link(pathOf(form, "tra-cuu"), LOOK_UP, "button button-secondary")] : null;
  return { title: form.title, text: form.intro, tools, content: [...content, status] };
}

export async function sentPage({ form, kept, go }) {
  const code = kept();
  const again = button("Gửi thêm", () => go(pathOf(form)), { kind: "secondary" });
  const thanks = notice("success", form.thanks ?? THANKS);
  if (!code) {
    return { title: "Đã gửi", content: [thanks, h("div", { class: "actions" }, again)] };
  }
  const copied = h("span", { class: "muted", role: "status" });
  const copy = button("Sao chép mã", () => navigator.clipboard.writeText(code).then(() => (copied.textContent = "Đã sao chép.")), { kind: "secondary" });
  return {
    title: "Đã gửi",
    content: [
      thanks,
      panel("Mã tra cứu của bạn", [
        h("p", { class: "receipt" }, code),
        h("p", {}, "Hãy lưu lại mã này để xem kết quả. Hệ thống không cấp lại mã, và ai có mã cũng xem được kết quả."),
        h("div", { class: "actions" }, navigator.clipboard ? copy : null, copied),
      ]),
      h("div", { class: "actions" }, button(LOOK_UP, () => go(pathOf(form, "tra-cuu"))), again),
    ],
  };
}

export async function resultPage({ model, form, source, kept }) {
  const input = h("input", { id: CODE, class: "input receipt-input", type: "text", autocomplete: "off", spellcheck: "false", maxlength: "20", placeholder: "XXXX-XXXX-XXXX", value: kept() });
  const area = h("div");
  const send = h("button", { type: "submit", class: "button" }, "Tra cứu");
  const node = h("form", { novalidate: true, onsubmit: (event) => (event.preventDefault(), find()) }, h("section", { class: "panel" }, h("div", { class: "panel-body" }, labeled(CODE, "Mã tra cứu", input), h("div", { class: "actions public-find" }, send))));

  async function find() {
    const code = input.value.trim();
    if (!code) {
      area.replaceChildren(notice("error", "Hãy nhập mã tra cứu."));
      input.focus();
      return;
    }
    send.disabled = true;
    try {
      const row = await source.result(code);
      const asked = [SENT_AT, ...form.results.filter((field) => field.name !== SENT_AT.name)];
      const fields = asked.map((field) => (field.type === "long_text" && !row[field.name] ? { ...field, type: "text" } : field));
      area.replaceChildren(panel("Kết quả", details(model, fields, row)));
    } catch (error) {
      area.replaceChildren(notice("error", error.message));
    } finally {
      send.disabled = false;
    }
  }

  if (kept()) {
    await find();
  }
  return { title: LOOK_UP, back: [pathOf(form), form.title], text: "Nhập mã bạn nhận được sau khi gửi.", content: [node, area] };
}
