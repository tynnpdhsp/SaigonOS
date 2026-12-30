// SPDX-License-Identifier: Apache-2.0
import { confirm } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { button, outside } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { facts, list, panel, tag } from "../../../shared/js/components/panel.js";
import { row, table } from "../../../shared/js/components/table.js";
import { api } from "../../../shared/js/services/api.js";
import { request } from "../services/jobs.js";
import { moment } from "../../../shared/js/utils/format.js";

const REMOVAL =
  "Giao diện, API và quy trình của ứng dụng ngừng hoạt động. Dữ liệu, file và role được giữ lại. Cài đặt lại ứng dụng thì dùng tiếp dữ liệu này.";

function servicesTable(app) {
  const rows = app.services.map((service) =>
    row(
      service.name,
      h("td", { class: "wrap" }, service.url),
      service.key ?? "Không cần khóa",
      service.ready ? tag("Đang bật", "green") : tag("Thiếu khóa", "gold"),
    ),
  );
  return table([["Tên"], ["Địa chỉ"], ["Khóa trong file .env"], ["Trạng thái"]], rows, "");
}

export async function appPage({ params: [name], signal, go }) {
  const app = (await api("apps", { signal })).find((item) => item.name === name);
  if (!app) {
    throw new Error(`Không tìm thấy ứng dụng ${name}.`);
  }
  const problem = h("div");

  async function remove() {
    const agreed = await confirm({
      title: `Gỡ ứng dụng ${app.title}?`,
      text: REMOVAL,
      action: "Gỡ ứng dụng",
      cancel: "Không gỡ",
    });
    if (!agreed) {
      return;
    }
    try {
      go(`yeu-cau/${await request({ action: "remove", app: name })}`);
    } catch (error) {
      problem.replaceChildren(notice("error", error.message));
    }
  }

  const roles = app.roles.map((role) => row(h("td", { class: "nowrap" }, role.name), role.description));
  return {
    title: app.title,
    text: app.name,
    back: ["ung-dung", "Ứng dụng"],
    tools: [
      app.ui ? outside(`/apps/${name}/`, "Mở ứng dụng", "button button-secondary") : null,
      button(app.installed ? "Cập nhật" : "Cài đặt lại", () => go("cai-dat"), { kind: "secondary" }),
      app.installed ? button("Gỡ", remove, { kind: "danger-line" }) : null,
    ],
    content: [
      problem,
      app.installed
        ? null
        : notice("warning", "Ứng dụng đã được gỡ. Dữ liệu, file và role của ứng dụng vẫn được giữ lại."),
      panel(
        "Thông tin",
        facts([
          ["Phiên bản", app.version],
          ["Trạng thái", app.installed ? tag("Đang dùng", "green") : tag("Đã gỡ", "gray")],
          app.installed ? ["Cập nhật lúc", moment(app.applied_at)] : ["Gỡ lúc", moment(app.removed_at)],
          ["Giao diện", app.ui ? `/apps/${name}/` : "Không có"],
          ["API", app.installed ? `/apps/${name}/api/` : "Không có"],
          ["Quy trình", list(app.processes, "Không có")],
        ]),
      ),
      panel("Role", table([["Tên"], ["Mô tả"]], roles, "Ứng dụng không có role riêng."), { flush: true }),
      app.services.length > 0 ? panel("Service bên ngoài", servicesTable(app), { flush: true }) : null,
    ],
  };
}
