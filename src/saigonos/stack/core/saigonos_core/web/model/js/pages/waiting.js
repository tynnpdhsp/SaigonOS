// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button, link } from "../../../shared/js/components/link.js";
import { panel } from "../../../shared/js/components/panel.js";
import { table } from "../../../shared/js/components/table.js";
import { moment } from "../../../shared/js/utils/format.js";
import { inner } from "../../../shared/js/utils/names.js";
import { stateTag } from "../components/flow.js";
import { listRows, PAGE_SIZE } from "../services/rows.js";
import { dueText, isLate } from "../utils/due.js";

const NONE = "Không có việc nào đang chờ bạn xử lý.";
const HEADERS = ["Trạng thái", "Người tạo", "Chờ từ", "Hạn xử lý"];

export const dueCell = (due) => h("td", { class: isLate(due) ? "nowrap late" : "nowrap" }, due ? [moment(due), h("div", { class: "cell-sub" }, dueText(due))] : "Không có");

export async function waitingPage({ model, signal, go, query }) {
  const flows = model.flows();
  const asked = query.get("bang");
  const page = Math.max(1, Number.parseInt(query.get("trang") ?? "1", 10) || 1);
  const shown = flows.filter((entity) => !asked || entity.name === asked);
  const found = await Promise.all(shown.map(async (entity) => ({ entity, ...(await listRows(model, entity, { waiting: true, page: asked ? page : 1 }, signal)) })));
  const busy = found.filter(({ total }) => total > 0);

  function tableOf({ entity, rows, total }) {
    const last = Math.ceil(total / PAGE_SIZE);
    const at = asked ? page : 1;
    const move = (to) => go(`cho-xu-ly?bang=${entity.name}&trang=${to}`);
    const lines = rows.map((row) =>
      h(
        "tr",
        { class: "row-link", onclick: (event) => event.target.closest("a") || go(entity.path(row.id)) },
        h("td", { class: "cell-main" }, link(entity.path(row.id), entity.nameOf(row))),
        h("td", {}, stateTag(entity, row)),
        h("td", {}, row.owner_name ?? "Không rõ"),
        h("td", { class: "nowrap" }, moment(row.state_at)),
        dueCell(row.due_at),
      ),
    );
    const pager = last > 1 ? h("div", { class: "pager" }, h("span", { class: "muted" }, `Trang ${at} trong ${last}, ${total} ${inner(entity.title)}`), button("Trang trước", () => move(at - 1), { kind: "secondary", disabled: at <= 1 }), button("Trang sau", () => move(at + 1), { kind: "secondary", disabled: at >= last })) : null;
    return panel(`${entity.title}: ${total}`, [table([[entity.title], ...HEADERS.map((title) => [title])], lines, NONE), pager], { flush: true });
  }

  return {
    title: "Chờ tôi xử lý",
    tools: [button("Ủy quyền xử lý", () => go("uy-quyen"), { kind: "secondary" })],
    content: busy.length > 0 ? busy.map(tableOf) : [panel("Việc đang chờ", h("p", { class: "empty" }, NONE))],
  };
}

export async function countWaiting(model) {
  const found = await Promise.all(model.flows().map((entity) => listRows(model, entity, { waiting: true, size: 1 }).then(({ total }) => total, () => 0)));
  return found.reduce((sum, total) => sum + total, 0);
}
