// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { outside } from "../../../shared/js/components/link.js";
import { panel, tag, tile } from "../../../shared/js/components/panel.js";
import { lines, row, table } from "../../../shared/js/components/table.js";
import { api } from "../../../shared/js/services/api.js";
import { moment, size } from "../../../shared/js/utils/format.js";
import { workdaysPanel } from "../components/workdays.js";

const LITTLE_SPACE = 0.1;

export async function systemPage({ signal }) {
  const [system, calendar] = await Promise.all([api("system", { signal }), api("workdays", { signal })]);
  const working = system.services.filter((service) => service.ok).length;
  const broken = system.services.length - working;
  const [newest] = system.backups;
  const little = system.disk_total && system.disk_free / system.disk_total < LITTLE_SPACE;
  const services = system.services.map((service) =>
    h(
      "li",
      {},
      h("div", {}, lines(service.name, service.detail ? `${service.purpose}, ${service.detail}` : service.purpose)),
      service.ok ? tag("Bình thường", "green") : tag("Lỗi", "red"),
    ),
  );
  const backups = system.backups.map((backup) =>
    row(
      h("td", { class: "wrap" }, backup.name),
      h("td", { class: "nowrap number" }, moment(backup.created_at)),
      h("td", { class: "nowrap number" }, size(backup.size)),
    ),
  );
  const tools = system.links.map((item) =>
    row(h("td", { class: "nowrap" }, item.title), item.purpose, h("td", { class: "end" }, outside(item.url, "Mở"))),
  );
  return {
    title: "Hệ thống",
    text: "Trạng thái các service, bản sao lưu, lịch làm việc và các công cụ quản trị.",
    content: [
      h(
        "div",
        { class: "tiles" },
        tile("Phiên bản SaigonOS", system.version, "Bản đang chạy"),
        tile(
          "Service bình thường",
          `${working}/${system.services.length}`,
          broken > 0 ? `${broken} service đang lỗi` : "Mọi service trả lời",
          broken > 0,
        ),
        tile(
          "Ổ cứng còn trống",
          system.disk_free === null ? "Chưa rõ" : size(system.disk_free),
          system.disk_total === null ? "" : `Trong tổng số ${size(system.disk_total)}`,
          little,
        ),
        tile(
          "Bản sao lưu gần nhất",
          newest ? moment(newest.created_at).slice(6) : "Chưa có",
          newest ? `Lúc ${moment(newest.created_at).slice(0, 5)}, ${size(newest.size)}` : "Trong thư mục backups",
          !newest,
        ),
      ),
      panel("Service", h("ul", { class: "services" }, services)),
      panel(
        "Bản sao lưu",
        table(
          [["File"], ["Tạo lúc"], ["Dung lượng"]],
          backups,
          "Chưa có bản sao lưu nào trong thư mục backups. Lệnh saigonos backup trên máy chủ tạo bản sao lưu.",
        ),
        { flush: true },
      ),
      workdaysPanel(calendar),
      panel("Công cụ quản trị", table([["Tên"], ["Nhiệm vụ"], [""]], tools, ""), { flush: true }),
    ],
  };
}
