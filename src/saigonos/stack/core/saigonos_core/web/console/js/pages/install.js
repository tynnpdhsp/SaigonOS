// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { jobLog } from "../components/joblog.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { facts, list, panel, tag } from "../../../shared/js/components/panel.js";
import { row, table } from "../../../shared/js/components/table.js";
import { api } from "../../../shared/js/services/api.js";
import { follow, request, upload } from "../services/jobs.js";
import { size } from "../../../shared/js/utils/format.js";
import { jobResult } from "./job.js";

const LARGEST = 100 * 1024 * 1024;

function change(plan) {
  if (plan.removed) {
    return "Cài đặt lại, dữ liệu cũ được dùng tiếp";
  }
  if (!plan.installed) {
    return "Cài đặt mới";
  }
  return plan.installed === plan.version ? "Cài đặt lại cùng phiên bản" : `Cập nhật từ ${plan.installed}`;
}

function planPanels(plan) {
  const roles = plan.roles.map((role) =>
    row(
      h("td", { class: "nowrap" }, role.name),
      role.description,
      role.new ? tag("Thêm mới", "blue") : tag("Đã có", "gray"),
    ),
  );
  return [
    panel(
      "Kế hoạch",
      facts([
        ["Ứng dụng", plan.title],
        ["Phiên bản", plan.version],
        ["Thay đổi", change(plan)],
        ["Giao diện", plan.ui ? `/apps/${plan.name}/` : "Không có"],
        ["File SQL sẽ chạy", list(plan.sql, "Không có file mới")],
        ["Quy trình", list(plan.processes, "Không có")],
      ]),
    ),
    ...(plan.model.length > 0 ? [panel("Thay đổi của mô hình dữ liệu", list(plan.model))] : []),
    panel("Vai trò", table([["Tên"], ["Mô tả"], ["Thay đổi"]], roles, "Ứng dụng không có vai trò riêng."), { flush: true }),
  ];
}

export async function installPage({ signal }) {
  const box = h("div");

  function fail(error) {
    if (error.name !== "AbortError") {
      box.replaceChildren(notice("error", error.message), chooser());
    }
  }

  function chooser() {
    const input = h("input", {
      type: "file",
      accept: ".zip,.gz,.tgz",
      class: "file-input",
      onchange: () => input.files[0] && prepare(input.files[0]).catch(fail),
    });
    return panel("Gói ứng dụng", [
      h(
        "p",
        { class: "lead" },
        "Gói là file .zip hoặc .tar.gz của thư mục ứng dụng, có file saigonos-app.json. Giao diện trong gói phải được build sẵn.",
      ),
      h("div", { class: "actions" }, button("Chọn gói ứng dụng", () => input.click()), h("span", { class: "muted" }, "Tối đa 100 MB.")),
      input,
    ]);
  }

  async function prepare(file) {
    if (file.size === 0 || file.size > LARGEST) {
      throw new Error(file.size === 0 ? "File vừa chọn không có nội dung." : "Gói ứng dụng lớn hơn 100 MB.");
    }
    const bar = h("progress", { max: "1", value: "0", "aria-label": "Tiến độ tải lên" });
    const state = h("p", { class: "muted", role: "status" }, "Đang tải gói lên.");
    box.replaceChildren(panel("Gói ứng dụng", [h("p", { class: "lead" }, `${file.name}, ${size(file.size)}`), bar, state]));
    const packageId = await upload(file, (part) => (bar.value = part), signal);
    state.textContent = "Đang quét mã độc và lập kế hoạch.";
    bar.removeAttribute("value");
    const id = await request({ action: "check", package_id: packageId }, signal);
    const job = await follow(id, () => {}, signal);
    if (job.status === "failed") {
      throw new Error(job.lines.at(-1) ?? "Chưa lập được kế hoạch.");
    }
    review(job.plan, packageId);
  }

  function review(plan, packageId) {
    const ready = plan.problems.length === 0;
    const again = button("Chọn gói khác", () => box.replaceChildren(chooser()), { kind: "secondary" });
    const label = plan.installed && !plan.removed ? "Cập nhật ứng dụng" : "Cài đặt ứng dụng";
    box.replaceChildren(
      ...[
        ready ? null : notice("error", ["Gói này chưa cài đặt được.", ...plan.problems]),
        plan.warnings.length > 0 ? notice("warning", plan.warnings) : null,
        ...(plan.name ? planPanels(plan) : []),
        h("div", { class: "actions" }, ready ? button(label, () => install(packageId).catch(fail)) : null, again),
      ].filter(Boolean),
    );
  }

  async function install(packageId) {
    const id = await request({ action: "install", package_id: packageId }, signal);
    const job = await follow(
      id,
      ({ lines }) =>
        box.replaceChildren(
          panel("Đang cài đặt", lines.length > 0 ? jobLog(lines) : h("p", { class: "muted" }, "Đang chờ service installer nhận yêu cầu.")),
        ),
      signal,
    );
    const app = (await api("apps", { signal })).find((item) => item.name === job.app);
    box.replaceChildren(jobResult(job, app), panel("Các bước đã làm", jobLog(job.lines)));
    if (job.status === "failed") {
      box.append(h("div", { class: "actions" }, button("Chọn gói khác", () => box.replaceChildren(chooser()), { kind: "secondary" })));
    }
  }

  box.append(chooser());
  return {
    title: "Cài đặt từ gói",
    text: "Cài đặt ứng dụng mới hoặc cập nhật ứng dụng đang dùng bằng gói có sẵn.",
    back: ["ung-dung", "Ứng dụng"],
    content: [box],
  };
}
