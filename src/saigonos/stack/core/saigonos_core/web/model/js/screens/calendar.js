// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { button, link } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel, tag } from "../../../shared/js/components/panel.js";
import { dayText } from "../../../shared/js/utils/days.js";
import { explained } from "../../../shared/js/utils/errors.js";
import { fromLocal, toLocal } from "../../../shared/js/utils/format.js";
import { paired } from "../../../shared/js/utils/names.js";
import { filterBar } from "../components/filterbar.js";
import { listRows, patchRow } from "../services/rows.js";
import { pathFor } from "../utils/asked.js";
import { daysOf, daysShown, placed, shifted } from "../utils/calendar.js";
import { titleOn } from "../utils/cells.js";
import { choicesIn } from "../utils/groups.js";
import { dayAt, dayNumber, today } from "../utils/moments.js";
import { span } from "../utils/periods.js";
import { shown } from "../utils/values.js";

const MOST = 500;
const PER_DAY = 4;
const WEEK = "tuan";
const WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"];
const TOO_MANY = "Khoảng này có quá nhiều dòng nên lịch chỉ hiện 500 dòng đầu. Hãy thêm bộ lọc.";

const shortDay = (day) => dayText(day).slice(0, 5);

function limitsIn(entity, { date, until }, first, next) {
  const start = (day) => (entity.kindAt(date) === "datetime" ? fromLocal(`${day}T00:00`) : day);
  const inside = [
    [date, "gte", start(first)],
    [date, "lt", start(next)],
  ];
  if (!until) {
    return [inside];
  }
  return [
    [[date, "lt", start(next)], [until, "gte", start(first)]],
    [...inside, [until, "null", null]],
  ];
}

export async function calendarScreen(context) {
  const { model, entity, screen, asked, words, filters, open, go, signal } = context;
  const week = asked.span === WEEK;
  const day = asked.day ?? today();
  const days = daysShown(day, week);
  const [first, next] = [days[0], dayAt(dayNumber(days.at(-1)) + 1)];
  const color = screen.by && entity.shown(screen.by.field);
  const timed = entity.kindAt(screen.date) === "datetime";
  const extra = screen.columns.map((name) => entity.shown(name));
  const said = h("div", { class: "board-said" });
  const area = h("div", { class: week ? "calendar calendar-week" : "calendar", role: "grid", "aria-label": screen.title });
  let held = null;

  const movable = (row) => entity.can("update", row) && [screen.date, screen.until].filter(Boolean).every((name) => entity.fields.some((field) => field.name === name && entity.edits(field) && !["formula", "rollup"].includes(field.type)));

  async function move(row, to) {
    const { row: moving, from } = row;
    const change = dayNumber(to) - dayNumber(from);
    if (change === 0) {
      return;
    }
    said.replaceChildren();
    try {
      await patchRow(entity, moving, shifted(moving, screen, change));
      await load();
    } catch (error) {
      said.replaceChildren(notice("error", explained(error, model, entity).text));
    }
  }

  function item({ row, first: starts }, on) {
    const choice = color?.choices.find((other) => other.value === row[color.name]);
    const time = timed && starts ? toLocal(row[screen.date]).slice(11, 16) : null;
    const lines = week ? extra.map((field) => shown(model, field, row)).filter((value) => value !== null) : [];
    const title = titleOn(model, entity, screen, row);
    const node = link(entity.pathOf(row), [time ? h("span", { class: "event-time" }, time) : null, week ? paired(title) : title, lines.map((value) => h("span", { class: "event-line" }, value))], `calendar-event event-${choice?.color ?? "gray"}`);
    const [from, to] = daysOf(row, screen);
    node.title = [title, choice?.title, from === to ? null : `${dayText(from)} đến ${dayText(to)}`].filter(Boolean).join(", ");
    if (movable(row)) {
      node.draggable = true;
      node.addEventListener("dragstart", (event) => {
        held = { row, from: on };
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", entity.nameOf(row));
      });
      node.addEventListener("dragend", () => (held = null));
    } else {
      node.draggable = false;
    }
    return node;
  }

  function cellOf(on, items) {
    const kept = week ? items : items.slice(0, items.length > PER_DAY ? PER_DAY - 1 : PER_DAY);
    const outside = !week && on.slice(0, 7) !== day.slice(0, 7);
    const adding = entity.can("create") && entity.fields.some((field) => field.name === screen.date);
    const node = h(
      "div",
      {
        class: ["calendar-day", outside ? "outside" : "", on === today() ? "today-cell" : "", items.length > 0 ? "busy" : ""].filter(Boolean).join(" "),
        role: "gridcell",
        ondragover: (event) => {
          if (held) {
            event.preventDefault();
            node.classList.add("over");
          }
        },
        ondragleave: (event) => node.contains(event.relatedTarget) || node.classList.remove("over"),
        ondrop: (event) => {
          event.preventDefault();
          node.classList.remove("over");
          const row = held;
          held = null;
          move(row, on);
        },
      },
      h(
        "div",
        { class: "calendar-date" },
        h("span", { class: "calendar-weekday" }, `${WEEKDAYS[(dayNumber(on) + 3) % 7]} `),
        h("span", { class: "calendar-number" }, week ? shortDay(on) : String(Number(on.slice(8)))),
        week ? null : h("span", { class: "calendar-short" }, shortDay(on)),
        adding ? h("button", { type: "button", class: "icon-button small calendar-add", "aria-label": `Thêm vào ngày ${dayText(on)}`, onclick: () => go(`${entity.path("them")}?${screen.date}=${on}`) }, icon("plus")) : null,
      ),
      kept.map((entry) => item(entry, on)),
      items.length > kept.length ? h("button", { type: "button", class: "text-button calendar-more", onclick: () => open({ day: on, span: WEEK }) }, `Còn ${items.length - kept.length} dòng`) : null,
    );
    return node;
  }

  async function load() {
    const parts = await Promise.all(limitsIn(entity, screen, first, next).map((limits) => listRows(model, entity, { words, filters: [...filters, ...limits], sort: [screen.date], size: MOST }, signal)));
    const rows = parts.flatMap((part) => part.rows).toSorted((one, two) => (one[screen.date] < two[screen.date] ? -1 : 1));
    const cells = placed(rows, screen, days);
    area.replaceChildren(...WEEKDAYS.map((title) => h("div", { class: "calendar-title", role: "columnheader" }, title)), ...[...cells].map(([on, items]) => cellOf(on, items)));
    if (parts.some((part) => part.total > MOST)) {
      said.replaceChildren(notice("warning", TOO_MANY));
    }
  }

  const step = (shift) => open({ day: span(week ? "week" : "month", day, shift)[0] });
  const [bar] = await Promise.all([filterBar(context), load()]);
  const title = week ? `${shortDay(first)} đến ${dayText(days.at(-1))}` : `Tháng ${Number(day.slice(5, 7))}/${day.slice(0, 4)}`;
  const view = (to, text) => {
    const node = link(pathFor(entity, { ...asked, page: 1, span: to }), text, "segment");
    if (asked.span === to || (to === null && !week)) {
      node.setAttribute("aria-current", "true");
    }
    return node;
  };
  const steps = h(
    "span",
    { class: "calendar-steps" },
    h("button", { type: "button", class: "icon-button", "aria-label": week ? "Tuần trước" : "Tháng trước", onclick: () => step(-1) }, icon("back")),
    h("button", { type: "button", class: "icon-button", "aria-label": week ? "Tuần sau" : "Tháng sau", onclick: () => step(1) }, icon("right")),
    h("span", { class: "calendar-name" }, title),
  );
  bar.tools.prepend(h("div", { class: "segments", role: "group", "aria-label": "Kiểu lịch" }, view(null, "Tháng"), view(WEEK, "Tuần")), button("Hôm nay", () => open({ day: null }), { kind: "secondary" }));
  const legend = color ? h("p", { class: "calendar-legend" }, choicesIn(entity, screen).map((choice) => tag(choice.title, choice.color ?? "gray"))) : null;
  return { tools: [], content: [panel(steps, [bar.chips, said, area, legend], { tools: bar.tools, flush: true })] };
}
