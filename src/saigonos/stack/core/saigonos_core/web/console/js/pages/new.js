// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { labeled, textInput } from "../../../shared/js/components/labeled.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { api } from "../../../shared/js/services/api.js";
import { listTemplates, startDraft } from "../services/drafts.js";

const TITLE = "ten";
const BLANK = { value: "trang", title: "Trang trắng", about: "Tự thêm từng bảng, trường và vai trò." };

export async function newPage({ signal, go }) {
  const [templates, apps] = await Promise.all([listTemplates(signal), api("apps", { signal })]);
  const starts = [
    BLANK,
    ...templates.map((item) => ({ value: `mau:${item.name}`, title: `Mẫu ${item.title}`, about: `${item.description} Các bảng: ${item.tables.join(", ")}.`, wanted: { template: item.name }, name: item.title })),
    ...apps.filter((app) => app.editable).map((app) => ({ value: `sao:${app.name}`, title: `Sao chép ứng dụng ${app.title}`, about: "Lấy bảng, trường, vai trò và quyền. Dữ liệu không được chép.", wanted: { app: app.name } })),
  ];
  let start = BLANK;
  const problem = h("div");
  const input = textInput(TITLE, "", () => problem.replaceChildren(), { maxlength: "100", placeholder: "Ví dụ: Nghỉ phép" });
  const send = h("button", { type: "submit", class: "button" }, "Bắt đầu soạn");

  async function submit(event) {
    event.preventDefault();
    const title = input.value.trim() || start.name;
    if (!title) {
      problem.replaceChildren(notice("error", "Hãy đặt tên cho ứng dụng."));
      input.focus();
      return;
    }
    send.disabled = true;
    try {
      go(`ban-nhap/${await startDraft({ ...start.wanted, title })}`);
    } catch (error) {
      problem.replaceChildren(notice("error", error.message));
      send.disabled = false;
    }
  }

  const option = (item) =>
    h(
      "label",
      { class: "choice start" },
      h("input", { type: "radio", name: "bat-dau", value: item.value, checked: item === BLANK, onchange: () => (start = item) }),
      h("span", {}, h("span", { class: "choice-name" }, item.title), h("span", { class: "choice-text" }, item.about)),
    );
  return {
    title: "Tạo ứng dụng",
    text: "Tạo ứng dụng bằng cách chọn và điền, không cần viết code.",
    back: ["ung-dung", "Ứng dụng"],
    content: [
      problem,
      h(
        "form",
        { novalidate: true, onsubmit: submit },
        panel("Tên ứng dụng", h("div", { class: "fields" }, labeled(TITLE, "Tên", input, { hint: "Đổi lại được bất cứ lúc nào." }))),
        panel("Bắt đầu từ", h("div", { class: "starts" }, starts.map(option))),
        h("div", { class: "actions" }, send),
      ),
    ],
  };
}
