// SPDX-License-Identifier: Apache-2.0
import { h, svg } from "../../../../shared/js/components/dom.js";
import { flowMap, NODE, wrapped } from "../../model/flowmap.js";

const SMALLEST = 0.8;
const NAMELESS = "Chưa đặt tên";

const pressed = (work) => (event) => (event.key === "Enter" || event.key === " ") && (event.preventDefault(), work());

export function flowPicture(flow, { openState, openAction, chosenState, chosenAction }) {
  const { nodes, edges, width, height } = flowMap(flow);
  const arrow = svg("marker", { id: "mui-ten", viewBox: "0 0 10 10", refX: "9", refY: "5", markerWidth: "7", markerHeight: "7", orient: "auto-start-reverse" }, svg("path", { d: "M0 0L10 5L0 10z", class: "map-tip" }));
  const picture = svg(
    "svg",
    { class: "map", viewBox: `0 0 ${width} ${height}`, style: `max-width: ${width}px; min-width: ${Math.round(width * SMALLEST)}px`, role: "group", "aria-label": "Hình vẽ các bước" },
    svg("defs", {}, arrow),
    edges.map((edge) => svg("path", { d: edge.path, class: edge.back ? "map-line back" : "map-line", "marker-end": "url(#mui-ten)" })),
    nodes.map(({ state, size, x, y }) => {
      const index = flow.states.indexOf(state);
      const text = wrapped(state.title || NAMELESS, size.title, 2);
      return svg(
        "g",
        { class: `map-state ${state.color ?? "gray"}${index === chosenState ? " chosen" : ""}`, role: "button", tabindex: "0", "aria-label": `Trạng thái ${state.title}`, onclick: () => openState(index), onkeydown: pressed(() => openState(index)) },
        svg("rect", { x, y, width: size.width, height: NODE.height, rx: "6" }),
        text.map((line, place) => svg("text", { x: x + size.width / 2, y: y + NODE.height / 2 + (place - (text.length - 1) / 2) * NODE.line + 5 }, line)),
      );
    }),
    edges.flatMap((edge) =>
      edge.labels.map(({ action, index, lines, x, y }) =>
        svg(
          "text",
          { y: y + 4, class: index === chosenAction ? "map-label chosen" : "map-label", role: "button", tabindex: "0", "aria-label": `Hành động ${action.title}`, onclick: () => openAction(index), onkeydown: pressed(() => openAction(index)) },
          lines.map((line, place) => svg("tspan", { x, dy: place === 0 ? 0 : NODE.line }, line)),
        ),
      ),
    ),
  );
  return h("div", { class: "map-box", "data-key": "hinh-ve" }, picture);
}
