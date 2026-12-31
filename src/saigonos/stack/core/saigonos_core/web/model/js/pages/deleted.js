// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { table } from "../../../shared/js/components/table.js";
import { explained } from "../../../shared/js/utils/errors.js";
import { moment } from "../../../shared/js/utils/format.js";
import { inner, paired, unbroken } from "../../../shared/js/utils/names.js";
import { deletedRows, PAGE_SIZE, restoreRow } from "../services/rows.js";
import { DAY } from "../utils/moments.js";

const KEPT = 30;
const NOT_ALLOWED = "Tài khoản không có quyền xóa dữ liệu ở đây nên không xem được các dòng đã xóa.";
const LINK_GONE = "23503";
const UNKNOWN = "Không rõ";

function reasonOf(error, model, entity) {
  const { field, text } = explained(error, model, entity);
  if (error.data?.code === LINK_GONE) {
    return `Dữ liệu được chọn ở trường ${field?.title ?? "liên kết"} cũng đã bị xóa. Hãy khôi phục dữ liệu đó trước.`;
  }
  return field ? `${field.title}: ${inner(text)}` : text;
}

export async function deletedPage({ model, entity, query, signal, go }) {
  if (!entity.can("delete")) {
    throw new Error(NOT_ALLOWED);
  }
  const page = Math.max(1, Number.parseInt(query.get("trang") ?? "1", 10) || 1);
  const { rows, total } = await deletedRows(entity, page, signal);
  const name = inner(entity.title);
  const last = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const problem = h("div");
  const open = (to) => go(`${entity.path("da-xoa")}?trang=${to}`);

  async function restore(row, { target }) {
    target.disabled = true;
    try {
      await restoreRow(entity, row);
      go(entity.path(row.item), `Đã khôi phục ${row.title}.`);
    } catch (error) {
      problem.replaceChildren(notice("error", `Chưa khôi phục được ${row.title}. ${reasonOf(error, model, entity)}`));
      problem.scrollIntoView({ block: "center" });
      target.disabled = false;
    }
  }

  const lines = rows.map((row) =>
    h(
      "tr",
      {},
      h("td", { class: "cell-main" }, paired(row.title)),
      h("td", {}, unbroken(row.owner_name ?? UNKNOWN)),
      h("td", {}, unbroken(row.deleted_name ?? UNKNOWN)),
      h("td", { class: "nowrap" }, moment(row.deleted_at)),
      h("td", { class: "nowrap" }, moment(new Date(Date.parse(row.deleted_at) + KEPT * DAY).toISOString())),
      h("td", { class: "row-action" }, button("Khôi phục", (event) => restore(row, event), { kind: "secondary" })),
    ),
  );
  const pager =
    last > 1
      ? h(
          "div",
          { class: "pager" },
          h("span", { class: "muted" }, `Trang ${page} trong ${last}`),
          button("Trang trước", () => open(page - 1), { kind: "secondary", disabled: page <= 1 }),
          button("Trang sau", () => open(page + 1), { kind: "secondary", disabled: page >= last }),
        )
      : null;
  const headers = [[entity.title], ["Người tạo"], ["Người xóa"], ["Xóa lúc"], ["Giữ tới"], [""]];
  return {
    title: `${entity.title} đã xóa`,
    back: [entity.path(), entity.title],
    content: [
      problem,
      panel(`${total} ${name}`, [table(headers, lines, `Không có ${name} nào bị xóa trong ${KEPT} ngày qua.`), pager], { flush: true }),
      h("p", { class: "field-note" }, `Dữ liệu đã xóa được giữ ${KEPT} ngày cùng file, lịch sử xử lý và trao đổi, sau đó bị xóa hẳn.`),
    ],
  };
}
