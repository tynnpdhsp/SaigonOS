// SPDX-License-Identifier: Apache-2.0
import { confirm } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { selectInput } from "../../../shared/js/components/labeled.js";
import { button, link } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { lines, row, table } from "../../../shared/js/components/table.js";
import { moment } from "../../../shared/js/utils/format.js";
import { CYCLES } from "../model/keys.js";
import { request } from "../services/jobs.js";
import { saveRotation } from "../services/keys.js";

const ABOUT = "Các service đăng nhập vào nhau bằng những mật khẩu này. Hệ thống tự tạo và tự lưu nên không ai phải nhớ. Lịch tự đổi chạy lúc 3 giờ sáng.";
const ONE = "Các service dùng mật khẩu này chạy lại, thường dưới một phút. Trong lúc đó, một số trang chưa mở được.";
const ALL = "Mọi service chạy lại nên hệ thống gián đoạn khoảng một phút. Nên đổi ngoài giờ làm việc.";

export function passwordsPanel({ passwords, rotation }, { go, attempt }) {
  async function change(keys, title, text) {
    if (await confirm({ title, text, action: "Đổi mật khẩu", cancel: "Không đổi" })) {
      go(`khoa/${await request({ action: "rotate", keys })}`);
    }
  }

  async function plan(value) {
    await saveRotation(value ? Number(value) : null);
    go("khoa", "Đã lưu lịch đổi mật khẩu.");
  }

  const rows = passwords.map((item) =>
    row(
      h("td", {}, lines(item.purpose, item.name)),
      h("td", { class: "nowrap" }, item.used_by.join(", ")),
      h("td", { class: "nowrap" }, item.changed_at ? lines(moment(item.changed_at), item.changed_name ?? "Lúc cài đặt") : null),
      h("td", { class: "end" }, button("Đổi", attempt(() => change([item.name], `Đổi ${item.name}?`, ONE)), { kind: "secondary" })),
    ),
  );
  const tools = h(
    "div",
    { class: "row-actions" },
    selectInput("lich-doi", String(rotation.every_days ?? ""), CYCLES, attempt(plan), { "aria-label": "Lịch tự đổi mật khẩu" }),
    button("Đổi tất cả", attempt(() => change(passwords.map((item) => item.name), "Đổi mọi mật khẩu?", ALL)), { kind: "secondary" }),
  );
  const failed = rotation.failed_job && h("span", {}, `Lần đổi lúc ${moment(rotation.failed_at)} không thành công. `, link(`khoa/${rotation.failed_job}`, "Xem lý do"));
  const about = h("div", { class: "panel-note" }, failed ? notice("error", failed) : null, h("p", {}, ABOUT));
  return panel("Mật khẩu giữa các service", [about, table([["Mật khẩu"], ["Service dùng"], ["Đổi lần cuối"], [""]], rows, "")], { tools, flush: true });
}
