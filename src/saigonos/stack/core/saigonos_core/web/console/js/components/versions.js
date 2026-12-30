// SPDX-License-Identifier: Apache-2.0
import { confirm } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { panel, tag } from "../../../shared/js/components/panel.js";
import { row, table } from "../../../shared/js/components/table.js";
import { moment } from "../../../shared/js/utils/format.js";
import { startDraft } from "../services/drafts.js";

const CONFLICT = 409;

export function versionsPanel(app, versions, { go, fail }) {
  async function reopen(version) {
    const wanted = { app: app.name, version: version.id };
    try {
      go(`ban-nhap/${await startDraft(wanted)}`);
    } catch (error) {
      if (error.status !== CONFLICT) {
        throw error;
      }
      const text = "Ứng dụng đang có một bản nháp. Mở lại bản cũ thì những gì đang soạn trong bản nháp đó bị thay thế.";
      if (await confirm({ title: `Mở lại bản ${version.version}?`, text, action: "Thay bản nháp", cancel: "Giữ bản nháp" })) {
        go(`ban-nhap/${await startDraft({ ...wanted, replace: true })}`);
      }
    }
  }

  const rows = versions.map((version, index) =>
    row(
      h("td", { class: "nowrap number" }, version.version),
      h("td", { class: "nowrap number" }, moment(version.installed_at)),
      version.installed_name ?? "Cài đặt bằng lệnh",
      index === 0 ? tag(app.installed ? "Đang dùng" : "Bản cuối", app.installed ? "green" : "gray") : "",
      h("td", { class: "end" }, index > 0 && app.editable ? button("Mở lại thành bản nháp", () => reopen(version).catch(fail), { kind: "secondary" }) : null),
    ),
  );
  return panel("Các bản đã cài đặt", table([["Phiên bản"], ["Cài đặt lúc"], ["Người cài đặt"], [""], [""]], rows, "Chưa có bản nào."), { flush: true });
}
