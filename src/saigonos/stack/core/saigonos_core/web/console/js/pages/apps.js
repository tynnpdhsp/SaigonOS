// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { confirm } from "../../../shared/js/components/dialog.js";
import { button, link, outside } from "../../../shared/js/components/link.js";
import { panel, tag } from "../../../shared/js/components/panel.js";
import { lines, row, table } from "../../../shared/js/components/table.js";
import { api } from "../../../shared/js/services/api.js";
import { dropDraft, listDrafts } from "../services/drafts.js";
import { moment } from "../../../shared/js/utils/format.js";
import { actionOf, stateOf } from "../utils/jobs.js";

const APP_HEADERS = [["Ứng dụng"], ["Phiên bản"], ["Trạng thái"], ["Vai trò"], ["Quy trình"], ["Cập nhật lúc"], [""]];
const DRAFT_HEADERS = [["Ứng dụng"], ["Trạng thái"], ["Sửa lần cuối"], [""]];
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
  const target = job.action === "rotate" ? `của ${job.keys.length} mục` : (titles.get(job.app) ?? job.app ?? "gói ứng dụng");
  return row(
    h("td", { class: "nowrap number" }, moment(job.created_at)),
    `${actionOf(job)} ${target}`,
    job.requested_name ?? "",
    tag(state, kind),
    h("td", { class: "end" }, link(`yeu-cau/${job.id}`, "Chi tiết")),
  );
}

export async function appsPage({ signal, go }) {
  const [apps, jobs, drafts] = await Promise.all([api("apps", { signal }), api("jobs", { signal }), listDrafts(signal)]);
  const titles = new Map(apps.map((app) => [app.name, app.title]));

  async function remove(draft) {
    const text = draft.installed ? "Ứng dụng đang dùng không bị ảnh hưởng." : "Bản nháp đã xóa không khôi phục được.";
    if (await confirm({ title: `Xóa bản nháp ${draft.title}?`, text, action: "Xóa bản nháp", cancel: "Không xóa" })) {
      await dropDraft(draft.id);
      go("ung-dung", `Đã xóa bản nháp ${draft.title}.`);
    }
  }

  function draftRow(draft) {
    return row(
      lines(link(`ban-nhap/${draft.id}`, draft.title || "Ứng dụng chưa đặt tên"), draft.app),
      draft.installed ? tag(`Đang dùng ${draft.installed}`, "green") : tag("Chưa phát hành", "gold"),
      [h("div", { class: "nowrap number" }, moment(draft.updated_at)), h("div", { class: "cell-sub" }, draft.updated_name ?? "")],
      h("td", { class: "end" }, h("div", { class: "actions actions-end" }, button("Soạn tiếp", () => go(`ban-nhap/${draft.id}`), { kind: "secondary" }), button("Xóa", () => remove(draft), { kind: "danger-line" }))),
    );
  }
  return {
    title: "Ứng dụng",
    text: "Các ứng dụng đã cài đặt vào hệ thống.",
    tools: [button("Cài đặt từ gói", () => go("cai-dat"), { kind: "secondary" }), button("Tạo ứng dụng", () => go("tao-ung-dung"), { symbol: "plus" })],
    content: [
      drafts.length > 0 ? panel("Bản nháp đang soạn", table(DRAFT_HEADERS, drafts.map(draftRow), ""), { flush: true }) : null,
      panel("Danh sách ứng dụng", table(APP_HEADERS, apps.map(appRow), "Chưa có ứng dụng nào."), { flush: true }),
      panel("Lịch sử cài đặt", table(JOB_HEADERS, jobs.map((job) => jobRow(job, titles)), "Chưa có yêu cầu nào."), {
        flush: true,
      }),
    ],
  };
}
