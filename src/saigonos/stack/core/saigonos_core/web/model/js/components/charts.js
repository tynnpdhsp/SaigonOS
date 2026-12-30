// SPDX-License-Identifier: Apache-2.0
import { h, svg } from "../../../shared/js/components/dom.js";
import { table } from "../../../shared/js/components/table.js";
import { numberText } from "../../../shared/js/utils/numbers.js";
import { compact, everyLabel, ticksFor } from "../utils/scales.js";

const HEIGHT = 260;
const FOOT = 28;
const TOP = 14;
const THICK = 24;
const GAP = 2;
const RADIUS = 4;
const RING = 180;
const SIDE = 8;
const CHARACTER = 7.2;

const colorOf = ({ slot }) => (slot === null ? "var(--chart-rest)" : `var(--chart-${slot + 1})`);
const swatch = (part, only) => h("span", { class: "swatch", style: `background: ${only ? "var(--primary)" : colorOf(part)}` });
const totalAt = ({ series }, index) => series.reduce((sum, { values }) => sum + (values[index] ?? 0), 0);

function legend(data) {
  return data.split ? h("ul", { class: "legend" }, data.series.map((part) => h("li", {}, swatch(part), part.title))) : null;
}

// Vẽ lại khi khung đổi cỡ, để chữ luôn giữ nguyên cỡ
function fitted(draw) {
  const node = h("div", { class: "chart-plot" });
  const tip = h("div", { class: "chart-tip", hidden: true });
  let last = 0;
  new ResizeObserver(([{ contentRect }]) => {
    const width = Math.floor(contentRect.width);
    if (width > 0 && width !== last) {
      last = width;
      node.replaceChildren(draw(width, tip), tip);
    }
  }).observe(node);
  return node;
}

function showTip(tip, data, index, x, width, text) {
  const shown = data.series.map((part) => [part, part.values[index]]).filter(([, value]) => value !== null);
  tip.replaceChildren(
    h("p", {}, data.categories[index].title),
    h("ul", {}, shown.map(([part, value]) => h("li", {}, data.split ? h("span", { class: "tip-key", style: `background: ${colorOf(part)}` }) : null, h("strong", {}, text(value)), data.split ? ` ${part.title}` : null))),
  );
  if (shown.length === 0) {
    tip.append(h("p", { class: "muted" }, "Chưa có số liệu"));
  }
  tip.hidden = false;
  tip.style.cssText = x > width / 2 ? `right: ${width - x + 12}px; left: auto` : `left: ${x + 12}px`;
}

// Khung có trục, dùng chung cho biểu đồ cột và biểu đồ đường theo thời gian
function framed(data, { text, go, guided = false }, marks) {
  return fitted((width, tip) => {
    const stacked = data.added && data.split;
    const values = stacked ? data.categories.map((_, index) => totalAt(data, index)) : data.series.flatMap((part) => part.values.filter((value) => value !== null));
    const ticks = ticksFor(values);
    const left = Math.max(...ticks.map((tick) => compact(tick).length)) * CHARACTER + 10;
    const band = (width - left - SIDE) / data.categories.length;
    const y = (value) => TOP + ((ticks.at(-1) - value) / (ticks.at(-1) - ticks[0])) * (HEIGHT - TOP - FOOT);
    const x = (index) => left + band * (index + 0.5);
    const every = everyLabel(data.categories.map(({ short }) => short), band);
    const guide = svg("line", { class: "chart-guide", y1: String(TOP), y2: String(HEIGHT - FOOT), visibility: "hidden" });
    const hits = data.categories.map((category, index) => {
      const enter = () => {
        guide.setAttribute("x1", String(x(index)));
        guide.setAttribute("x2", String(x(index)));
        guide.setAttribute("visibility", "visible");
        showTip(tip, data, index, x(index), width, text);
      };
      const leave = () => {
        guide.setAttribute("visibility", "hidden");
        tip.hidden = true;
      };
      const path = data.path(category);
      const said = data.series.filter((part) => part.values[index] !== null).map((part) => [part.title, text(part.values[index])].filter(Boolean).join(" "));
      return svg("rect", {
        class: "chart-hit",
        x: String(left + band * index),
        y: String(TOP),
        width: String(band),
        height: String(HEIGHT - TOP),
        tabindex: "0",
        role: "link",
        "aria-label": `${category.title}: ${said.join(", ") || "chưa có số liệu"}`,
        onpointerenter: enter,
        onfocus: enter,
        onpointerleave: leave,
        onblur: leave,
        onclick: () => path && go(path),
        onkeydown: (event) => event.key === "Enter" && path && go(path),
      });
    });
    return svg(
      "svg",
      { class: "chart", width: String(width), height: String(HEIGHT), viewBox: `0 0 ${width} ${HEIGHT}` },
      ticks.map((tick) => [
        svg("line", { class: tick === 0 ? "chart-base" : "chart-grid", x1: String(left), x2: String(width - SIDE), y1: String(y(tick)), y2: String(y(tick)) }),
        svg("text", { class: "chart-text", x: String(left - 8), y: String(y(tick) + 4), "text-anchor": "end" }, compact(tick)),
      ]),
      data.categories.map(({ short }, index) => ((data.categories.length - 1 - index) % every === 0 ? svg("text", { class: "chart-text", x: String(x(index)), y: String(HEIGHT - 8), "text-anchor": "middle" }, short) : null)),
      guided ? guide : null,
      marks({ x, y, band, stacked }),
      hits,
    );
  });
}

function column(x, y1, y2, thick, color, rounded) {
  const [top, bottom] = [Math.min(y1, y2), Math.max(y1, y2)];
  const radius = rounded ? Math.min(RADIUS, (bottom - top) / 2, thick / 2) : 0;
  const d = `M${x} ${bottom}V${top + radius}Q${x} ${top} ${x + radius} ${top}H${x + thick - radius}Q${x + thick} ${top} ${x + thick} ${top + radius}V${bottom}Z`;
  return svg("path", { d, style: `fill: ${color}; stroke: none` });
}

function columns(data, options) {
  return framed(data, options, ({ x, y, band, stacked }) => {
    const across = stacked ? 1 : data.series.length;
    const thick = Math.max(2, Math.min(THICK, (band * 0.7 - GAP * (across - 1)) / across));
    const start = (thick * across + GAP * (across - 1)) / 2;
    return data.categories.map((_, index) => {
      let sum = 0;
      return data.series.map((part, place) => {
        const value = part.values[index];
        if (!value) {
          return null;
        }
        const color = data.split ? colorOf(part) : "var(--primary)";
        if (!stacked) {
          return column(x(index) - start + place * (thick + GAP), y(0), y(value), thick, color, true);
        }
        const from = sum;
        sum += value;
        const last = data.series.slice(place + 1).every((other) => !other.values[index]);
        const lower = y(from) - (from > 0 ? GAP : 0);
        return lower - y(sum) < 1 ? null : column(x(index) - start, lower, y(sum), thick, color, last);
      });
    });
  });
}

function lines(data, options) {
  const flat = { ...data, added: false };
  return framed(flat, { ...options, guided: true }, ({ x, y }) =>
    data.series.map((part) => {
      const color = data.split ? colorOf(part) : "var(--primary)";
      const points = part.values.map((value, index) => (value === null ? (data.added ? [x(index), y(0)] : null) : [x(index), y(value)]));
      const path = points.map((point, index) => (point ? `${points[index - 1] ? "L" : "M"}${point[0]} ${point[1]}` : "")).join("");
      const last = points.findLast(Boolean);
      return [svg("path", { class: "chart-line", d: path, style: `stroke: ${color}` }), points.length === 1 || points.length <= 12 ? points.filter(Boolean).map(([left, top]) => svg("circle", { class: "chart-dot", cx: String(left), cy: String(top), r: "4", style: `fill: ${color}` })) : svg("circle", { class: "chart-dot", cx: String(last[0]), cy: String(last[1]), r: "4", style: `fill: ${color}` })];
    }),
  );
}

// Tên của nhóm thường dài nên cột nằm ngang, đọc được ngay cả trên điện thoại
function bars(data, { text, go }) {
  const most = Math.max(1, ...data.categories.map((_, index) => Math.abs(data.added ? totalAt(data, index) : Math.max(...data.series.map((part) => part.values[index] ?? 0)))));
  const wide = (value) => `width: ${Math.max(0.5, (Math.abs(value) / most) * 100)}%`;
  const row = (category, index) => {
    const parts = data.series.filter((part) => part.values[index]);
    const said = parts.map((part) => [part.title, text(part.values[index])].filter(Boolean).join(": ")).join(", ");
    const path = data.path(category);
    const bar = data.added
      ? h("span", { class: "bar", style: wide(totalAt(data, index)) }, parts.map((part) => h("span", { style: `flex-grow: ${part.values[index]}; background: ${data.split ? colorOf(part) : "var(--primary)"}` })))
      : parts.map((part) => h("span", { class: "bar", style: wide(part.values[index]) }, h("span", { style: `flex-grow: 1; background: ${data.split ? colorOf(part) : "var(--primary)"}` })));
    const figure = data.added ? text(totalAt(data, index)) : parts.map((part) => text(part.values[index])).join(" / ");
    return h(
      "li",
      {},
      h(path ? "button" : "div", { type: path ? "button" : null, class: "bar-row", title: data.split ? `${category.title}: ${said}` : null, onclick: path ? () => go(path) : null }, h("span", { class: "bar-name" }, category.title), h("span", { class: "bar-track" }, bar), h("span", { class: "bar-value" }, figure)),
    );
  };
  return h("ol", { class: "bars" }, data.categories.map(row));
}

const point = (angle, radius) => `${RING / 2 + radius * Math.sin(angle)} ${RING / 2 - radius * Math.cos(angle)}`;

function slice(from, to, color) {
  const [outer, inside] = [RING / 2 - 2, RING / 2 - 34];
  const end = to - from >= Math.PI * 2 ? from + Math.PI * 2 - 0.0001 : to;
  const large = end - from > Math.PI ? 1 : 0;
  return svg("path", { class: "chart-slice", d: `M${point(from, outer)}A${outer} ${outer} 0 ${large} 1 ${point(end, outer)}L${point(end, inside)}A${inside} ${inside} 0 ${large} 0 ${point(from, inside)}Z`, style: `fill: ${color}` });
}

function pie(data, { text, go }) {
  const values = data.categories.map((_, index) => Math.max(0, totalAt(data, index)));
  const sum = values.reduce((total, value) => total + value, 0);
  const parts = data.categories.map((category, index) => ({ slot: category.rest || category.key === null ? null : index, title: category.title }));
  let angle = 0;
  const slices = values.map((value, index) => {
    const from = angle;
    angle += sum > 0 ? (value / sum) * Math.PI * 2 : 0;
    return value > 0 ? slice(from, angle, colorOf(parts[index])) : null;
  });
  const share = (value) => `${numberText(Math.round((value / (sum || 1)) * 1000) / 10)}%`;
  const row = (category, index) => {
    const path = data.path(category);
    return h("li", {}, swatch(parts[index]), path ? h("button", { type: "button", class: "text-button", onclick: () => go(path) }, category.title) : h("span", {}, category.title), h("strong", {}, text(values[index])), h("span", { class: "muted" }, share(values[index])));
  };
  return h("div", { class: "pie" }, svg("svg", { width: String(RING), height: String(RING), viewBox: `0 0 ${RING} ${RING}`, "aria-hidden": "true" }, slices), h("ul", { class: "pie-list" }, data.categories.map(row)));
}

export function figureTable(data, corner, text) {
  const cell = (value) => h("td", { class: "number figure" }, value === null ? "" : text(value));
  const lines = data.categories.map((category, index) => h("tr", {}, h("th", { scope: "row" }, category.title), data.series.map((part) => cell(part.values[index]))));
  const node = table([[corner], ...data.series.map((part) => [part.title ?? "Giá trị", "figure"])], lines, "Chưa có số liệu.");
  node.querySelector("table").className = "report";
  return node;
}

export function chartOf(kind, data, options) {
  if (kind === "pie") {
    return pie(data, options);
  }
  const plot = kind === "line" ? lines(data, options) : data.timed ? columns(data, options) : bars(data, options);
  return h("div", {}, legend(data), plot);
}
