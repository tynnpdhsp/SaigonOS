// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { labeled } from "../../../shared/js/components/labeled.js";
import { live } from "../../../shared/js/components/morph.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { row, table } from "../../../shared/js/components/table.js";
import { api } from "../../../shared/js/services/api.js";
import { dayIn, dayText } from "../../../shared/js/utils/days.js";
import { spansOf, withoutSpan, withSpan } from "../model/workdays.js";

const WEEK = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"];
const ABOUT = "Hạn xử lý tính theo ngày làm việc bỏ qua các ngày nghỉ ở đây. Hạn của các dòng đang xử lý không đổi.";
const NONE = "Chưa nhập ngày nghỉ nào.";
const WRONG_DAY = "Hãy nhập ngày theo dạng 31/12/2026.";
const WRONG_SPAN = "Khoảng nghỉ dài từ 1 đến 60 ngày, ngày cuối không trước ngày đầu.";
const NAMELESS = "Hãy nhập tên ngày nghỉ.";
const SHAPE = "ngày/tháng/năm";

export function workdaysPanel(start) {
  let calendar = start;
  let said = null;
  const inputs = Object.fromEntries(
    [["from", SHAPE], ["to", "Nếu nghỉ nhiều ngày"], ["title", "Ví dụ: Quốc khánh"]].map(([name, placeholder]) => [
      name,
      h("input", { id: `nghi-${name}`, type: "text", class: "input", autocomplete: "off", placeholder, "data-keep": "", inputmode: name === "title" ? null : "numeric", maxlength: "100" }),
    ]),
  );

  async function keep(next, text) {
    try {
      calendar = await api("workdays", { method: "PUT", json: next });
      said = notice("success", text);
    } catch (error) {
      said = notice("error", error.message);
    }
    view.refresh();
  }

  function flip(day, off) {
    keep({ ...calendar, weekly_off: off ? [...calendar.weekly_off, day] : calendar.weekly_off.filter((item) => item !== day) }, "Đã lưu ngày nghỉ hằng tuần.");
  }

  async function add(event) {
    event.preventDefault();
    const title = inputs.title.value.trim();
    const from = dayIn(inputs.from.value.trim());
    const to = inputs.to.value.trim() ? dayIn(inputs.to.value.trim()) : from;
    const days = from && to && withSpan(calendar.days, { from, to, title });
    if (!title || !days) {
      said = notice("error", !from || !to ? WRONG_DAY : !title ? NAMELESS : WRONG_SPAN);
      view.refresh();
      return;
    }
    await keep({ ...calendar, days }, `Đã thêm ${title}.`);
    Object.values(inputs).forEach((input) => (input.value = ""));
  }

  const view = live(() =>
    h(
      "div",
      {},
      h("p", { class: "lead" }, ABOUT),
      h("div", {}, said),
      h(
        "fieldset",
        { class: "week" },
        h("legend", { class: "field-label" }, "Nghỉ hằng tuần"),
        WEEK.map((name, index) =>
          h("label", { class: "choice", "data-key": `thu-${index}` }, h("input", { id: `thu-${index}`, type: "checkbox", checked: calendar.weekly_off.includes(index + 1), onchange: (event) => flip(index + 1, event.target.checked) }), h("span", {}, name)),
        ),
      ),
      h("h3", { class: "part" }, "Ngày nghỉ trong năm"),
      table(
        [["Tên"], ["Ngày"], [""]],
        spansOf(calendar.days).map((span) =>
          row(
            span.title,
            h("td", { class: "nowrap" }, span.from === span.to ? dayText(span.from) : `${dayText(span.from)} tới ${dayText(span.to)}`),
            h("td", { class: "end" }, h("button", { type: "button", class: "icon-button small", "aria-label": `Bỏ ${span.title}`, onclick: () => keep({ ...calendar, days: withoutSpan(calendar.days, span) }, `Đã bỏ ${span.title}.`) }, icon("trash"))),
          ),
        ),
        NONE,
      ),
      h(
        "form",
        { class: "day-off", novalidate: true, onsubmit: add },
        labeled("nghi-title", "Tên ngày nghỉ", inputs.title),
        labeled("nghi-from", "Từ ngày", inputs.from),
        labeled("nghi-to", "Tới hết ngày", inputs.to),
        h("button", { type: "submit", class: "button button-secondary" }, icon("plus"), "Thêm ngày nghỉ"),
      ),
    ),
  );
  return panel("Lịch làm việc", view.node);
}
