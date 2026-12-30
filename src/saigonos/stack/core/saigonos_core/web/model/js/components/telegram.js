// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { call } from "../../../shared/js/services/api.js";

const LINK = "/core/telegram/link";
const TITLE = "telegram-title";
const NOT_READY = "Hệ thống chưa có bot Telegram. Bạn vẫn nhận thông báo ở chuông trên trang này.";
const ABOUT = "Kết nối xong, mỗi thông báo của bạn cũng được gửi vào chat riêng với bot.";
const STEPS = "Bấm nút dưới đây để mở Telegram, rồi bấm Start trong khung chat với bot. Đường dẫn dùng được một lần, trong 10 phút.";

export async function telegramDialog() {
  const body = h("div", {}, h("p", { class: "muted" }, "Đang tải…"));
  const box = h("dialog", { class: "dialog", "aria-labelledby": TITLE }, h("h2", { id: TITLE }, "Nhận thông báo qua Telegram"), body, h("div", { class: "actions actions-end dialog-actions" }, button("Đóng", () => box.close(), { kind: "secondary" })));

  async function draw() {
    const { available, linked, telegram_name: name } = await call(LINK);
    if (linked) {
      body.replaceChildren(h("p", {}, `Đã kết nối với tài khoản Telegram ${name}.`), button("Hủy kết nối", () => safely(drop()), { kind: "danger-line" }));
    } else {
      body.replaceChildren(h("p", {}, available ? ABOUT : NOT_READY), available ? button("Tạo đường dẫn kết nối", () => safely(make())) : "");
    }
  }

  async function make() {
    const { url } = await call(LINK, { method: "POST" });
    body.replaceChildren(h("p", {}, STEPS), h("p", {}, h("a", { href: url, class: "button", target: "_blank", rel: "noopener" }, "Mở Telegram")), button("Tôi đã bấm Start", () => safely(draw()), { kind: "secondary" }));
  }

  async function drop() {
    await call(LINK, { method: "DELETE" });
    await draw();
  }

  const safely = (work) => work.catch((error) => body.replaceChildren(h("p", { class: "field-problem", role: "alert" }, error.message)));
  box.onclose = () => box.remove();
  document.body.append(box);
  box.showModal();
  await safely(draw());
}
