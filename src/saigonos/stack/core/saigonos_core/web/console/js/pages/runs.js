// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { selectInput } from "../../../shared/js/components/labeled.js";
import { button, outside } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel, tag } from "../../../shared/js/components/panel.js";
import { row, table } from "../../../shared/js/components/table.js";
import { api } from "../../../shared/js/services/api.js";
import { moment } from "../../../shared/js/utils/format.js";
import { fits, reasonOf, remains } from "../model/runs.js";
import { listAutomations, listRuns, PAGE_SIZE, retryRuns } from "../services/automations.js";

const PAUSE = 1500;
const HEADERS = [["Lúc"], ["Tự động hóa"], ["Dòng"], ["Kết quả"], [""]];
const RESULTS = { done: ["Đã xong", "green"], failed: ["Bị lỗi", "red"], stopped: ["Đã dừng", "gold"], waiting: ["Đang chờ", "blue"], calling: ["Đang gọi service", "blue"] };

export async function runsPage({ params: [name], query, signal, go }) {
  const status = query.get("ket-qua") ?? "";
  const before = query.get("truoc") ?? "";
  const [apps, { entities }, runs] = await Promise.all([api("apps", { signal }), listAutomations(name, signal), listRuns(name, { status, before }, signal)]);
  const app = apps.find((item) => item.name === name);
  if (!app) {
    throw new Error(`Không tìm thấy ứng dụng ${name}.`);
  }
  const result = h("div");
  const titles = new Map(entities.map((entity) => [entity.name, entity.title]));
  const open = (changes) => go(`ung-dung/${name}/nhat-ky?${new URLSearchParams(Object.entries({ "ket-qua": status, ...changes }).filter(([, value]) => value))}`);

  async function again(run) {
    try {
      const { length } = await retryRuns(name, run);
      result.replaceChildren(notice("info", `Đang chạy lại ${length} lần bị lỗi…`));
      setTimeout(() => signal.aborted || open({ truoc: before }), PAUSE);
    } catch (error) {
      result.replaceChildren(notice("error", error.message));
    }
  }

  function place(run) {
    const title = titles.get(run.table) ?? run.table;
    if (run.row === null) {
      return `Cả bảng ${title}`;
    }
    const text = `${title} số ${run.row}`;
    return app.ui && titles.has(run.table) ? outside(`/apps/${name}/du-lieu/${run.table}/${run.row}`, text) : text;
  }

  const rows = runs.map((run) =>
    row(
      h("td", { class: "nowrap number" }, moment(run.created_at)),
      h("td", { class: fits(run.title) }, run.title),
      h("td", { class: fits(titles.get(run.table) ?? run.table) }, place(run)),
      h("td", { class: "wrap" }, tag(...RESULTS[run.status]), run.error ? h("div", { class: "cell-sub reason" }, reasonOf(entities, run)) : null),
      h("td", { class: "end" }, run.status === "failed" && remains(entities, run) ? button("Chạy lại", () => again(run.id), { kind: "secondary" }) : null),
    ),
  );
  const filter = selectInput("ket-qua", status, [{ value: "", title: "Kết quả: tất cả" }, ...Object.entries(RESULTS).map(([value, [title]]) => ({ value, title }))], (value) => open({ "ket-qua": value }), { "aria-label": "Kết quả" });
  const pager =
    before || runs.length === PAGE_SIZE
      ? h(
          "div",
          { class: "pager" },
          h("span", { class: "muted" }, `Mỗi trang ${PAGE_SIZE} lần chạy`),
          before ? button("Mới nhất", () => open({}), { kind: "secondary" }) : null,
          runs.length === PAGE_SIZE ? button("Cũ hơn", () => open({ truoc: runs.at(-1).id }), { kind: "secondary" }) : null,
        )
      : null;
  return {
    title: "Nhật ký chạy",
    text: `Các lần tự động hóa của ${app.title} đã chạy trong 90 ngày gần đây.`,
    back: [`ung-dung/${name}`, app.title],
    tools: runs.some((run) => run.status === "failed") ? [button("Chạy lại mọi lần bị lỗi", () => again(null), { kind: "secondary" })] : [],
    content: [result, panel("Các lần chạy", [table(HEADERS, rows, status ? "Không có lần chạy nào có kết quả này." : "Chưa có lần chạy nào."), pager], { tools: h("div", { class: "toolbar" }, filter), flush: true })],
  };
}
