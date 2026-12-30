// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button, link } from "../../../shared/js/components/link.js";
import { live } from "../../../shared/js/components/morph.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel, tag } from "../../../shared/js/components/panel.js";
import { lines, row, table } from "../../../shared/js/components/table.js";
import { moment } from "../../../shared/js/utils/format.js";
import { sentence } from "../model/automations.js";
import { fits } from "../model/runs.js";
import { switchAutomation } from "../services/automations.js";

const HEADERS = [["Tên"], ["Bảng"], ["Lần chạy cuối"], ["Trạng thái"], [""]];

export function automationsPanel(app, { entities, automations }) {
  const manifest = { entities, roles: app.roles };
  let said = null;

  async function flip(state, title) {
    try {
      await switchAutomation(app.name, state, !state.off);
      state.off = !state.off;
      said = notice("success", state.off ? `Đã tắt ${title}. Các lần bị bỏ qua không được chạy bù khi bật lại.` : `Đã bật ${title}.`);
    } catch (error) {
      said = notice("error", error.message);
    }
    view.refresh();
  }

  function line(state) {
    const entity = entities.find((item) => item.name === state.table);
    const item = entity.automations.find((other) => other.name === state.name);
    const failed = state.failed > 0 ? link(`ung-dung/${app.name}/nhat-ky?ket-qua=failed`, `${state.failed} lần lỗi`, "tag tag-red") : null;
    return row(
      h("td", { class: "wrap" }, lines(item.title, sentence(manifest, entity, item))),
      h("td", { class: fits(entity.title) }, entity.title),
      h("td", { class: "nowrap number" }, state.last_at ? moment(state.last_at) : "Chưa chạy"),
      h("div", { class: "tags" }, state.off ? tag("Đã tắt", "gray") : tag("Đang bật", "green"), failed),
      h("td", { class: "end" }, button(state.off ? "Bật" : "Tắt", () => flip(state, item.title), { kind: "secondary" })),
    );
  }

  const view = live(() => h("div", {}, h("div", { class: "said" }, said), table(HEADERS, automations.map(line), "")));
  return panel("Tự động hóa", view.node, { tools: link(`ung-dung/${app.name}/nhat-ky`, "Nhật ký chạy"), flush: true });
}
