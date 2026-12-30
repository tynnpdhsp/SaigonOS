// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { button } from "../../../../shared/js/components/link.js";
import { notice } from "../../../../shared/js/components/notice.js";
import { facts, list, panel } from "../../../../shared/js/components/panel.js";
import { sameApp } from "../../model/manifest.js";
import { dropDraft, exportDraft, forget, packDraft } from "../../services/drafts.js";
import { follow, request } from "../../services/jobs.js";
import { keepRows, rowsFromSheets } from "../../services/sheets.js";
import { jobLog } from "../joblog.js";
import { problemList } from "./problems.js";

const NOTHING = "Bản nháp giống hệt bản đang dùng nên chưa có gì để phát hành.";
const SHOWN = 5;
const TECHNICAL = / \([a-z0-9_]+\)/g;

function changesOf(plan, editor) {
  const roles = plan.roles.filter((role) => role.new).map((role) => `Thêm vai trò ${role.description}.`);
  const gone = plan.dropped_roles.map((name) => {
    const role = editor.published.manifest?.roles.find((item) => item.name === name);
    return `Bỏ vai trò ${role?.description ?? name}.`;
  });
  const renamed = editor.published.manifest && editor.published.manifest.title !== plan.title ? [`Đổi tên ứng dụng thành ${plan.title}.`] : [];
  return [...renamed, ...plan.model.map((line) => line.replace(TECHNICAL, "")), ...roles, ...gone];
}

export function publishView({ editor, signal, open, go }) {
  const node = h("div", {}, panel("Phát hành", h("p", { class: "muted" }, "Đang kiểm tra bản nháp…")));

  function fail(error) {
    if (error.name !== "AbortError") {
      node.replaceChildren(panel("Phát hành", [notice("error", error.message), button("Thử lại", () => start().catch(fail), { kind: "secondary" })]));
    }
  }

  async function start() {
    await editor.flush();
    if (editor.problems.length > 0) {
      node.replaceChildren(panel("Chưa phát hành được", problemList(editor, open)));
      return;
    }
    if (sameApp(editor.manifest, editor.published.manifest)) {
      node.replaceChildren(panel("Phát hành", h("p", { class: "empty" }, NOTHING)));
      return;
    }
    const sheets = await rowsFromSheets(editor, signal);
    await keepRows(editor, sheets);
    const packageId = await packDraft(editor.id);
    const job = await follow(await request({ action: "check", package_id: packageId }, signal), () => {}, signal);
    if (job.status === "failed") {
      throw new Error(job.lines.at(-1) ?? "Chưa lập được kế hoạch phát hành.");
    }
    review(job.plan, packageId, sheets.filter(({ left }) => left.length > 0));
  }

  function skipped({ title, left }) {
    const reasons = left.slice(0, SHOWN).map(({ line, problems }) => `Dòng ${line}: ${problems.join(", ")}.`);
    const more = left.length > SHOWN ? [`Và ${left.length - SHOWN} dòng khác.`] : [];
    return h(
      "div",
      { class: "notice notice-warning", role: "status" },
      h("p", {}, `${left.length} dòng của bảng ${title} chưa đúng nên sẽ được bỏ qua. Bạn sửa file rồi nhập thêm sau khi phát hành, hoặc đổi kiểu của trường.`),
      h("ul", {}, [...reasons, ...more].map((text) => h("li", {}, text))),
    );
  }

  function review(plan, packageId, sheets) {
    const ready = plan.problems.length === 0;
    const changes = changesOf(plan, editor);
    const { installed, version } = plan;
    node.replaceChildren(
      panel(installed ? "Phát hành bản mới" : "Phát hành lần đầu", [
        ready ? null : notice("error", plan.problems),
        plan.warnings.length > 0 ? notice("warning", plan.warnings) : null,
        sheets.map(skipped),
        facts([
          ["Phiên bản", installed ? `${installed} lên ${version}` : version],
          ["Địa chỉ", `/apps/${plan.name}/`],
          ["Dữ liệu đang có", installed ? "Được giữ nguyên" : "Chưa có"],
        ]),
        h("h3", { class: "part" }, "Những gì sẽ thay đổi"),
        changes.length > 0 ? list(changes) : h("p", { class: "empty" }, "Chỉ đổi thứ tự hoặc cách hiển thị."),
        h(
          "div",
          { class: "actions publish-actions" },
          ready ? button("Phát hành", () => install(packageId).catch(fail)) : null,
          button("Xuất gói", () => exportDraft(editor.id).catch(fail), { kind: "secondary" }),
        ),
      ]),
    );
  }

  async function install(packageId) {
    node.replaceChildren(panel("Đang phát hành", [h("progress", { "aria-label": "Tiến độ phát hành" }), h("p", { class: "muted" }, "Đang tạo bảng, quyền và màn hình. Việc này mất vài giây.")]));
    const job = await follow(await request({ action: "install", package_id: packageId }, signal), () => {}, signal);
    if (job.status === "failed") {
      node.replaceChildren(
        panel("Chưa phát hành được", [
          notice("error", "Hệ thống giữ bản đang dùng trước đó. Bản nháp của bạn vẫn còn."),
          jobLog(job.lines),
          h("div", { class: "actions publish-actions" }, button("Thử lại", () => start().catch(fail), { kind: "secondary" })),
        ]),
      );
      return;
    }
    await dropDraft(editor.id);
    forget();
    const first = editor.published.version === null;
    go(`ung-dung/${job.app}`, `Đã phát hành ${editor.manifest.title}.${first ? " Bước tiếp theo là chọn người dùng cho từng vai trò." : ""}`);
  }

  start().catch(fail);
  return { node, refresh() {} };
}
