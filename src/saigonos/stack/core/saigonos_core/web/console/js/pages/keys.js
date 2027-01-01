// SPDX-License-Identifier: Apache-2.0
import { confirm } from "../../../shared/js/components/dialog.js";
import { h, icon } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { facts, panel, tag, tile } from "../../../shared/js/components/panel.js";
import { lines, row, table } from "../../../shared/js/components/table.js";
import { moment } from "../../../shared/js/utils/format.js";
import { askEmail, askKey, askTelegram, askTestEmail, showHistory } from "../components/keyforms.js";
import { passwordsPanel } from "../components/passwords.js";
import { appPath, callText, channelState, securityText } from "../model/keys.js";
import { listKeys, removeKey, testChannel } from "../services/keys.js";

const PAGE = "khoa";
const TELEGRAM = "channels/telegram";
const EMAIL = "channels/email";
const NO_APPS = "Chưa có ứng dụng nào dùng service bên ngoài cần khóa.";
const SAVED = "Đã lưu. Hệ thống dùng giá trị mới ngay.";

const changed = (item) => (item.changed_at ? [moment(item.changed_at), item.changed_name ?? "Hệ thống"] : [null, null]);
const shown = (main, sub, none) => (main ? lines(main, sub) : h("span", { class: "muted nowrap" }, none));

export async function keysPage({ signal, go }) {
  const found = await listKeys(signal);
  const { services, telegram, email, passwords, rotation } = found;
  const ready = services.filter((service) => service.ready).length;
  const problem = h("div");
  const say = (kind, text) => problem.replaceChildren(notice(kind, text));
  const attempt = (work) => (...given) => work(...given).catch((error) => say("error", error.message));
  const after = (done, text = SAVED) => done && go(PAGE, text);

  const history = (path, title) => button("Lịch sử", attempt(async () => after(await showHistory(path, title), "Đã dùng lại bản cũ.")), { kind: "secondary" });

  async function remove(path, title, text) {
    if (await confirm({ title, text, action: "Xóa", cancel: "Không xóa" })) {
      await removeKey(path);
      go(PAGE, "Đã xóa. Bản cũ còn trong lịch sử.");
    }
  }

  const rows = services.map((service) => {
    const call = callText(service);
    const path = appPath(service);
    return row(
      h("td", {}, lines(service.title, service.service)),
      h("td", {}, h("div", { class: "cell-main nowrap" }, service.key), h("div", { class: "cell-sub address-text" }, service.url)),
      service.ready ? tag("Đang bật", "green") : tag("Thiếu khóa", "gold"),
      h("td", {}, shown(call.text, service.last_call_at && moment(service.last_call_at), "Chưa gọi")),
      h("td", {}, shown(...changed(service), "Chưa nhập")),
      h(
        "td",
        { class: "end" },
        h(
          "div",
          { class: "row-actions" },
          button(service.ready ? "Đổi khóa" : "Nhập khóa", attempt(async () => after(await askKey(service))), { kind: service.ready ? "secondary" : "primary" }),
          service.changed_at ? history(path, service.key) : null,
          service.ready
            ? h("button", { type: "button", class: "icon-button small", "aria-label": `Xóa khóa ${service.key}`, title: "Xóa khóa", onclick: attempt(() => remove(path, `Xóa khóa ${service.key}?`, `${service.title} không gọi được ${service.service} cho tới khi có khóa mới.`)) }, icon("trash"))
            : null,
        ),
      ),
    );
  });

  function channelPanel({ title, channel, path, name, edit, test, pairs, off }) {
    const state = channelState(channel);
    const [at, who] = changed(channel);
    const tools = h(
      "div",
      { class: "row-actions" },
      channel.ready ? button("Gửi thử", attempt(test), { kind: "secondary" }) : null,
      channel.changed_at ? history(path, name) : null,
      button(channel.ready || channel.problem ? "Sửa" : "Cấu hình", attempt(async () => after(await edit(channel))), { kind: channel.ready ? "secondary" : "primary" }),
      channel.ready || channel.problem ? button("Tắt", attempt(() => remove(path, `Tắt ${name}?`, off)), { kind: "danger-line" }) : null,
    );
    const known = [["Trạng thái", tag(state.text, state.kind)], ...(channel.ready ? pairs : []), ...(channel.changed_at ? [["Đổi lần cuối", who ? `${at}, ${who}` : at]] : [])];
    return panel(title, [channel.problem ? notice("error", channel.problem) : null, facts(known)], { tools });
  }

  const report = (result) => say(result.ok ? "success" : "error", result.detail);

  return {
    title: "Khóa và mật khẩu",
    text: "Mọi khóa và mật khẩu được lưu mã hóa. Giá trị đã lưu không hiện lại.",
    content: [
      problem,
      h(
        "div",
        { class: "tiles" },
        tile("Khóa của ứng dụng", `${ready}/${services.length}`, ready < services.length ? `${services.length - ready} service đang thiếu khóa` : "Mọi service đã có khóa", ready < services.length),
        tile("Telegram", channelState(telegram).text, telegram.ready ? (telegram.chat_id ? "Gửi vào nhóm và gửi riêng" : "Chỉ gửi riêng từng người") : "Thông báo không gửi qua Telegram", !telegram.ready),
        tile("Email", channelState(email).text, email.ready ? email.host : "Thông báo không gửi qua email", !email.ready),
        tile("Mật khẩu giữa các service", String(passwords.length), rotation.every_days ? `Tự đổi mỗi ${rotation.every_days} ngày` : "Không tự đổi"),
      ),
      panel(
        "Khóa của ứng dụng",
        table([["Ứng dụng"], ["Khóa và địa chỉ"], ["Trạng thái"], ["Lần gọi gần nhất"], ["Đổi lần cuối"], [""]], rows, NO_APPS),
        { flush: true },
      ),
      channelPanel({
        title: "Telegram",
        name: "Telegram",
        channel: telegram,
        path: TELEGRAM,
        edit: askTelegram,
        test: async () => report(await testChannel("telegram")),
        off: "Hệ thống không gửi tin Telegram nữa. Các kết nối riêng của mọi người vẫn được giữ lại.",
        pairs: [
          ["Mã nhóm", telegram.chat_id || "Không gửi vào nhóm"],
          ...(telegram.topic_id ? [["Mã chủ đề", telegram.topic_id]] : []),
          ["Đọc tin của bot", telegram.receive ? "Có" : "Không"],
        ],
      }),
      channelPanel({
        title: "Email",
        name: "email",
        channel: email,
        path: EMAIL,
        edit: askEmail,
        test: async () => {
          const sent = await askTestEmail();
          return sent && report(sent.value);
        },
        off: "Hệ thống không gửi email thông báo nữa.",
        pairs: [
          ["Máy chủ SMTP", email.port ? `${email.host}, cổng ${email.port}` : email.host],
          ["Mã hóa kết nối", securityText(email.security)],
          ["Tài khoản", email.username || "Không đăng nhập"],
          ["Người gửi", email.name ? `${email.name}, ${email.sender}` : email.sender],
        ],
      }),
      passwordsPanel(found, { go, attempt }),
    ],
  };
}
