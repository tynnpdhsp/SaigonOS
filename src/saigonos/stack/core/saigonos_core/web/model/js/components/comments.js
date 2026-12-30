// SPDX-License-Identifier: Apache-2.0
import { confirm } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { panel } from "../../../shared/js/components/panel.js";
import { moment } from "../../../shared/js/utils/format.js";
import { addComment, colleagues, commentsOf, dropComment } from "../services/rows.js";
import { fileBox, fileList } from "./files.js";
import { manyPicker } from "./picker.js";

const BODY = "trao-doi";
const NONE = "Chưa có trao đổi nào.";
const EMPTY = "Hãy nhập nội dung.";
const SENDING = "File đang tải lên. Hãy đợi ít giây rồi gửi lại.";
const people = { open: true, find: (typed, signal) => colleagues(typed, signal), titleOf: (person) => person.full_name, noteOf: (person) => person.unit, nameOf: (person) => person.full_name };

export function commentsPanel(entity, id, signal) {
  const list = h("ol", { class: "events comments" });
  const input = h("textarea", { id: BODY, class: "input", rows: "3", maxlength: "4000", spellcheck: "false", placeholder: "Viết trao đổi về dữ liệu này", "aria-label": "Nội dung trao đổi" });
  const problem = h("p", { class: "field-problem", role: "alert" });
  const send = h("button", { type: "submit", class: "button" }, "Gửi");
  const extra = h("div", { class: "fields comment-extra" });
  let named = null;
  let files = null;

  function clear() {
    named = manyPicker(people, `${BODY}-nhac`, []);
    files = fileBox({ many: true }, `${BODY}-file`, null);
    input.value = "";
    extra.replaceChildren(
      h("div", { class: "field" }, h("label", { for: `${BODY}-nhac`, class: "field-label" }, "Nhắc tới"), named.node, h("p", { class: "field-hint" }, "Người được nhắc nhận thông báo.")),
      h("div", { class: "field" }, h("span", { class: "field-label" }, "File đính kèm"), files.node),
    );
  }

  async function remove(comment) {
    if (await confirm({ title: "Xóa trao đổi này?", text: "File đính kèm của trao đổi cũng bị xóa.", action: "Xóa", cancel: "Không xóa" })) {
      await dropComment(entity, comment).catch((error) => (problem.textContent = error.message));
      await draw();
    }
  }

  const item = (comment) =>
    h(
      "li",
      { class: "event" },
      h("p", {}, h("strong", {}, comment.author_name ?? "Không rõ"), h("span", { class: "muted" }, ` ${moment(comment.created_at)}`), comment.mine ? h("button", { type: "button", class: "text-button comment-drop", onclick: () => remove(comment) }, "Xóa") : null),
      h("p", { class: "comment-body" }, comment.body),
      comment.mentions.length > 0 ? h("p", { class: "muted" }, `Nhắc tới ${comment.mentions.map((person) => person.full_name).join(", ")}`) : null,
      comment.files.length > 0 ? fileList(comment.files) : null,
    );

  async function draw() {
    const found = await commentsOf(entity, id, signal);
    list.replaceChildren(...(found.length > 0 ? found.map(item) : [h("li", { class: "empty" }, NONE)]));
  }

  async function write(event) {
    event.preventDefault();
    problem.textContent = "";
    if (files.busy() || !input.value.trim()) {
      problem.textContent = files.busy() ? SENDING : EMPTY;
      return;
    }
    send.disabled = true;
    try {
      await addComment(entity, id, { body: input.value.trim(), mentions: named.read() ?? [], files: files.read() ?? [] });
      clear();
      await draw();
    } catch (error) {
      problem.textContent = error.message;
    } finally {
      send.disabled = false;
    }
  }

  clear();
  draw().catch((error) => error.name !== "AbortError" && list.replaceChildren(h("li", { class: "field-problem" }, error.message)));
  return panel("Trao đổi", [list, h("form", { class: "comment-form", novalidate: true, onsubmit: write }, input, extra, problem, h("div", { class: "actions" }, send))]);
}
