// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { selectInput } from "../../../shared/js/components/labeled.js";
import { button, link } from "../../../shared/js/components/link.js";
import { panel } from "../../../shared/js/components/panel.js";
import { table } from "../../../shared/js/components/table.js";
import { moment } from "../../../shared/js/utils/format.js";
import { inner, paired, unbroken } from "../../../shared/js/utils/names.js";
import { stateTag } from "../components/flow.js";
import { listRows, PAGE_SIZE } from "../services/rows.js";
import { STATE } from "../utils/flow.js";
import { dueCell } from "./waiting.js";

const NO_ONE = "Chưa có ai xử lý được";

export async function watchPage({ model, query, signal, go }) {
  const flows = model.watched();
  const entity = flows.find((item) => item.name === query.get("bang")) ?? flows[0];
  const state = query.get("trang-thai") ?? "";
  const page = Math.max(1, Number.parseInt(query.get("trang") ?? "1", 10) || 1);
  const open = (changes) => {
    const next = { bang: entity.name, "trang-thai": state, trang: 1, ...changes };
    go(`theo-doi?${new URLSearchParams(Object.entries(next).filter(([, value]) => value))}`);
  };
  const filters = state ? [[STATE, "eq", state]] : [];
  const { rows, total } = await listRows(model, entity, { watched: true, filters, page }, signal);
  const last = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const busy = entity.flow.states.filter((item) => !item.end);
  const lines = rows.map((row) =>
    h(
      "tr",
      { class: "row-link", onclick: (event) => event.target.closest("a") || go(entity.path(row.id)) },
      h("td", { class: "cell-main" }, link(entity.path(row.id), paired(entity.nameOf(row)))),
      h("td", {}, stateTag(entity, row)),
      h("td", { class: row.waiting_for ? null : "late" }, row.waiting_for ? unbroken(row.waiting_for) : NO_ONE),
      h("td", { class: "nowrap" }, moment(row.state_at)),
      dueCell(row.due_at),
      h("td", {}, unbroken(row.owner_name ?? "Không rõ")),
    ),
  );
  const tools = h(
    "div",
    { class: "toolbar" },
    flows.length > 1 ? selectInput("bang-theo-doi", entity.name, flows.map((item) => ({ value: item.name, title: item.title })), (name) => open({ bang: name, "trang-thai": "" }), { "aria-label": "Bảng" }) : null,
    selectInput("trang-thai", state, [{ value: "", title: "Trạng thái: tất cả" }, ...busy.map((item) => ({ value: item.name, title: item.title }))], (value) => open({ "trang-thai": value }), { "aria-label": "Trạng thái" }),
  );
  const pager = last > 1 ? h("div", { class: "pager" }, h("span", { class: "muted" }, `Trang ${page} trong ${last}, ${total} ${inner(entity.title)}`), button("Trang trước", () => open({ trang: page - 1 }), { kind: "secondary", disabled: page <= 1 }), button("Trang sau", () => open({ trang: page + 1 }), { kind: "secondary", disabled: page >= last })) : null;
  const headers = [[entity.title], ["Trạng thái"], ["Đang chờ"], ["Chờ từ"], ["Hạn xử lý"], ["Người tạo"]];
  return {
    title: "Theo dõi xử lý",
    content: [panel(`${entity.title} đang xử lý: ${total}`, [table(headers, lines, `Không có ${inner(entity.title)} nào đang xử lý.`), pager], { tools, flush: true })],
  };
}
