// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { jobLog } from "../components/joblog.js";
import { link, outside } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { facts, panel, tag } from "../../../shared/js/components/panel.js";
import { api } from "../../../shared/js/services/api.js";
import { follow } from "../services/jobs.js";
import { moment } from "../../../shared/js/utils/format.js";
import { actionOf, finished, stateOf } from "../utils/jobs.js";

const RESULTS = {
  install: ["Đã cài đặt ứng dụng.", "Chưa cài đặt được ứng dụng. Hệ thống giữ bản đang dùng trước đó."],
  remove: ["Đã gỡ ứng dụng. Dữ liệu được giữ lại.", "Chưa gỡ được ứng dụng."],
  check: ["Đã lập kế hoạch.", "Chưa lập được kế hoạch."],
};

export function jobResult(job, app) {
  const done = job.status === "done";
  const [good, bad] = RESULTS[job.action];
  const box = notice(done ? "success" : "error", done ? good : bad);
  if (done && job.action === "install" && app) {
    box.append(
      h(
        "p",
        { class: "notice-links" },
        app.ui ? outside(`/apps/${app.name}/`, "Mở ứng dụng") : null,
        link(`ung-dung/${app.name}`, "Xem chi tiết"),
        app.roles.length > 0 ? link("nguoi-dung", "Gán role cho người dùng") : null,
      ),
    );
  }
  return box;
}

export async function jobPage({ params: [id], signal }) {
  const box = h("div");

  async function draw(job) {
    const [state, kind] = stateOf(job);
    const app = finished(job) && job.app ? (await api("apps", { signal })).find((item) => item.name === job.app) : null;
    box.replaceChildren(
      ...[
        finished(job) ? jobResult(job, app) : null,
        panel(
          "Thông tin",
          facts([
            ["Ứng dụng", app?.title ?? job.app ?? ""],
            ["Người yêu cầu", job.requested_name ?? ""],
            ["Gửi lúc", moment(job.created_at)],
            ["Kết quả", tag(state, kind)],
          ]),
        ),
        panel("Các bước đã làm", job.lines.length > 0 ? jobLog(job.lines) : h("p", { class: "empty" }, "Chưa có bước nào.")),
      ].filter(Boolean),
    );
  }

  const job = await api(`jobs/${encodeURIComponent(id)}`, { signal });
  await draw(job);
  if (!finished(job)) {
    follow(id, draw, signal).catch((error) => {
      if (error.name !== "AbortError") {
        box.prepend(notice("error", error.message));
      }
    });
  }
  return { title: `Yêu cầu ${id}`, text: `${actionOf(job)} ứng dụng`, back: ["ung-dung", "Ứng dụng"], content: [box] };
}
