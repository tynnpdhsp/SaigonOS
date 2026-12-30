// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button, link, outside } from "../../../shared/js/components/link.js";
import { panel, tag } from "../../../shared/js/components/panel.js";
import { lines, row, table } from "../../../shared/js/components/table.js";
import { api } from "../../../shared/js/services/api.js";
import { moment } from "../../../shared/js/utils/format.js";
import { actionOf, stateOf } from "../utils/jobs.js";

const APP_HEADERS = [["Ứng dụng"], ["Phiên bản"], ["Trạng thái"], ["Role"], ["Quy trình"], ["Cập nhật lúc"], [""]];
const JOB_HEADERS = [["Thời điểm"], ["Yêu cầu"], ["Người yêu cầu"], ["Kết quả"], [""]];

function appRow(app) {
  const changed = app.installed ? app.applied_at : app.removed_at;
  return row(
    lines(link(`ung-dung/${app.name}`, app.title), app.name),
    h("td", { class: "nowrap number" }, app.version),
    app.installed ? tag("Đang dùng", "green") : tag("Đã gỡ", "gray"),
    h("td", { class: "number" }, String(app.roles.length)),
    h("td", { class: "number" }, String(app.processes.length)),
    h("td", { class: "nowrap number" }, changed ? moment(changed) : ""),
    h("td", { class: "end" }, app.ui ? outside(`/apps/${app.name}/`, "Mở") : null),
  );
}

export function jobRow(job, titles) {
  const [state, kind] = stateOf(job);
  const target = titles.get(job.app) ?? job.app ?? "gói ứng dụng";
  return row(
    h("td", { class: "nowrap number" }, moment(job.created_at)),
    `${actionOf(job)} ${target}`,
    job.requested_name ?? "",
    tag(state, kind),
    h("td", { class: "end" }, link(`yeu-cau/${job.id}`, "Chi tiết")),
  );
}

export async function appsPage({ signal, go }) {
  const [apps, jobs] = await Promise.all([api("apps", { signal }), api("jobs", { signal })]);
  const titles = new Map(apps.map((app) => [app.name, app.title]));
  return {
    title: "Ứng dụng",
    text: "Các ứng dụng đã cài đặt vào hệ thống.",
    tools: [button("Cài đặt ứng dụng", () => go("cai-dat"), { symbol: "plus" })],
    content: [
      panel("Danh sách ứng dụng", table(APP_HEADERS, apps.map(appRow), "Chưa có ứng dụng nào."), { flush: true }),
      panel("Lịch sử cài đặt", table(JOB_HEADERS, jobs.map((job) => jobRow(job, titles)), "Chưa có yêu cầu nào."), {
        flush: true,
      }),
    ],
  };
}
