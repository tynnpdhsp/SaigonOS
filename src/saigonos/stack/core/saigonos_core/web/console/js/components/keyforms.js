// SPDX-License-Identifier: Apache-2.0
import { ask, confirm } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput, tick } from "../../../shared/js/components/labeled.js";
import { button } from "../../../shared/js/components/link.js";
import { tag } from "../../../shared/js/components/panel.js";
import { row, table } from "../../../shared/js/components/table.js";
import { moment } from "../../../shared/js/utils/format.js";
import { appPath, historyRows, SECURITY } from "../model/keys.js";
import { listHistory, reuseKey, saveChannel, saveKey, testChannel } from "../services/keys.js";

const LONGEST = "4096";
const KEPT = "Để trống thì giữ giá trị đang lưu.";

function secretInput(id, props = {}) {
  const input = h("input", { id, type: "password", class: "input", autocomplete: "new-password", spellcheck: "false", maxlength: LONGEST, ...props });
  const show = button("Hiện", () => {
    const hidden = input.type === "password";
    input.type = hidden ? "text" : "password";
    show.textContent = hidden ? "Ẩn" : "Hiện";
  }, { kind: "secondary" });
  return { input, control: h("div", { class: "secret-input" }, input, show) };
}

export function askKey(service) {
  const value = secretInput("khoa-moi");
  return ask({
    title: `${service.ready ? "Đổi" : "Nhập"} khóa của ${service.title}`,
    text: `Khóa chỉ được gửi tới ${new URL(service.url).host}. Trình duyệt của người dùng không nhận được khóa.`,
    body: labeled("khoa-moi", service.key, value.control),
    action: "Lưu khóa",
    work: async () => {
      if (!value.input.value.trim()) {
        return "Hãy nhập khóa.";
      }
      await saveKey(appPath(service), value.input.value);
      return null;
    },
  });
}

export function askTelegram(now) {
  const given = { chat_id: now.chat_id, topic_id: now.topic_id, receive: now.receive };
  const token = secretInput("tg-token", { placeholder: now.has_token ? "Đã lưu" : "123456789:AA…" });
  const chat = textInput("tg-nhom", given.chat_id, (value) => (given.chat_id = value), { maxlength: "255", placeholder: "-1001234567890" });
  const topic = textInput("tg-chu-de", given.topic_id, (value) => (given.topic_id = value), { maxlength: "16", inputmode: "numeric" });
  const choose = (group) => {
    given.chat_id = chat.value = group.chat_id;
    given.topic_id = topic.value = group.topic_id;
  };
  const groups = now.groups.map((group) =>
    button(group.topic_id ? `${group.title}, chủ đề ${group.topic_id}` : group.title, () => choose(group), { kind: "secondary" }),
  );
  return ask({
    title: "Cấu hình Telegram",
    wide: true,
    body: h(
      "div",
      { class: "fields" },
      labeled("tg-token", "Token của bot", token.control, { hint: now.has_token ? KEPT : "BotFather cấp token khi tạo bot.", needed: !now.has_token, wide: true }),
      labeled("tg-nhom", "Mã nhóm", chat, { hint: "Để trống khi chỉ gửi tin riêng cho từng người." }),
      labeled("tg-chu-de", "Mã chủ đề", topic, { hint: "Chỉ dùng cho nhóm có bật chủ đề." }),
      groups.length > 0
        ? h("div", { class: "field field-wide" }, h("p", { class: "field-label" }, "Nhóm vừa có tin gửi tới bot"), h("div", { class: "actions" }, groups))
        : null,
      h("div", { class: "field field-wide" }, tick("tg-doc", "Đọc tin gửi cho bot", given.receive, (checked) => (given.receive = checked), "Cần bật để mọi người kết nối Telegram riêng. Chỉ một hệ thống được đọc tin của một bot.")),
    ),
    action: "Lưu cấu hình",
    work: async () => {
      if (!now.has_token && !token.input.value.trim()) {
        return "Hãy nhập token của bot.";
      }
      await saveChannel("telegram", { ...given, bot_token: token.input.value.trim() || null });
      return null;
    },
  });
}

export function askEmail(now) {
  const given = { host: now.host, port: now.port, security: now.security, username: now.username, sender: now.sender, name: now.name };
  const password = secretInput("mail-mat-khau", { placeholder: now.has_password ? "Đã lưu" : null });
  const field = (id, title, name, options = {}, props = {}) =>
    labeled(id, title, textInput(id, given[name], (value) => (given[name] = value), { maxlength: "255", ...props }), options);
  return ask({
    title: "Cấu hình email",
    wide: true,
    body: h(
      "div",
      { class: "fields" },
      field("mail-may-chu", "Máy chủ SMTP", "host", { needed: true }, { placeholder: "smtp.gmail.com" }),
      field("mail-cong", "Cổng", "port", {}, { inputmode: "numeric", placeholder: "587" }),
      labeled("mail-ma-hoa", "Mã hóa kết nối", selectInput("mail-ma-hoa", given.security, SECURITY, (value) => (given.security = value))),
      field("mail-tai-khoan", "Tài khoản", "username", {}, { placeholder: "thong-bao@example.com" }),
      labeled("mail-mat-khau", "Mật khẩu", password.control, { hint: now.has_password ? KEPT : "Gmail cần mật khẩu ứng dụng 16 chữ cái." }),
      field("mail-nguoi-gui", "Địa chỉ người gửi", "sender", { needed: true }, { inputmode: "email", placeholder: "thong-bao@example.com" }),
      field("mail-ten", "Tên người gửi", "name", { wide: true }, { placeholder: "Phòng Kỹ thuật" }),
    ),
    action: "Lưu cấu hình",
    work: async () => {
      await saveChannel("email", { ...given, password: password.input.value || null });
      return null;
    },
  });
}

export function askTestEmail() {
  let address = "";
  return ask({
    title: "Gửi email thử",
    text: "Để trống thì gửi tới địa chỉ email của tài khoản đang đăng nhập.",
    body: labeled("mail-thu", "Địa chỉ nhận", textInput("mail-thu", "", (value) => (address = value), { inputmode: "email", maxlength: "254" })),
    action: "Gửi thử",
    work: async (give) => give(await testChannel("email", { address })) && null,
  });
}

export async function showHistory(path, title) {
  const versions = historyRows(await listHistory(path));
  return new Promise((resolve) => {
    const problem = h("p", { class: "field-problem", role: "alert" });
    const reuse = async (version) => {
      const agreed = await confirm({
        title: `Dùng lại bản số ${version}?`,
        text: "Hệ thống dùng ngay giá trị của bản này. Bản đang dùng vẫn còn trong lịch sử.",
        action: "Dùng lại",
        cancel: "Không đổi",
      });
      if (!agreed) {
        return;
      }
      try {
        await reuseKey(path, version);
        box.close("yes");
      } catch (error) {
        problem.textContent = error.message;
      }
    };
    const rows = versions.map((item) =>
      row(
        h("td", { class: "number" }, String(item.version)),
        h("td", { class: "nowrap number" }, moment(item.changed_at)),
        item.who,
        item.how,
        h("td", { class: "end" }, item.state ? tag(item.state, item.current ? "green" : "gray") : item.reusable ? button("Dùng lại", () => reuse(item.version), { kind: "secondary" }) : null),
      ),
    );
    const box = h(
      "dialog",
      { class: "dialog dialog-wide", "aria-labelledby": "dialog-title" },
      h("h2", { id: "dialog-title" }, `Lịch sử của ${title}`),
      h("p", {}, "Hệ thống giữ 10 bản gần nhất. Giá trị của từng bản không được hiện lại."),
      table([["Bản"], ["Lúc"], ["Người đổi"], ["Cách đổi"], [""]], rows, "Chưa có bản nào."),
      problem,
      h("div", { class: "actions actions-end dialog-actions" }, h("button", { type: "button", class: "button button-secondary", onclick: () => box.close() }, "Đóng")),
    );
    box.addEventListener("close", () => {
      box.remove();
      resolve(box.returnValue === "yes");
    });
    document.body.append(box);
    box.showModal();
  });
}
