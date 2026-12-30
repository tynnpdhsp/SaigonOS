// SPDX-License-Identifier: Apache-2.0
// Từ năm cột trở lên thì ô và khoảng cách hẹp lại để cả hình nằm trong khung
const WIDE = { width: 136, across: 96, title: 16, label: 15 };
const NARROW = { width: 120, across: 74, title: 14, label: 8 };
const FEW = 4;
const HEIGHT = 52;
const DOWN = 96;
const EDGE = 8;
const TOP = 72;
const LINE = 18;
const LETTER = 7.4;
const NAMELESS = "Nút chưa có chữ";
const SPOTS = [0.5, 0.42, 0.58, 0.34, 0.66, 0.27, 0.73, 0.2, 0.8];

export const NODE = { height: HEIGHT, line: LINE };

function columnsOf({ states, actions }) {
  const forward = actions.filter((action) => !action.side);
  const found = new Map();
  function place(name, depth, passed) {
    if (passed.includes(name) || (found.get(name) ?? -1) >= depth) {
      return;
    }
    found.set(name, depth);
    forward.filter((action) => action.from.includes(name)).forEach((action) => place(action.to, depth + 1, [...passed, name]));
  }
  place(states[0].name, 0, []);
  for (const { name } of states.filter((state) => !found.has(state.name))) {
    const before = actions.filter((action) => action.to === name).flatMap((action) => action.from).filter((from) => found.has(from));
    found.set(name, before.length > 0 ? found.get(before[0]) + 1 : 0);
  }
  return found;
}

// Đường chính đi qua nhiều trạng thái nhất, để các bước duyệt nằm trên cùng một hàng
function mainLine({ states, actions }, columns) {
  const names = [states[0].name];
  for (let next = states[0]; next; ) {
    const ahead = actions.filter((action) => !action.side && action.style !== "danger" && action.from.includes(names.at(-1)) && !names.includes(action.to));
    const near = columns.get(names.at(-1)) + 1;
    next = ahead.find((action) => columns.get(action.to) === near) ?? ahead[0];
    if (next) {
      names.push(next.to);
    }
  }
  return names;
}

function nodesOf(flow) {
  const columns = columnsOf(flow);
  const main = mainLine(flow, columns);
  const used = new Map();
  const nodes = new Map();
  const size = Math.max(...columns.values()) < FEW ? WIDE : NARROW;
  const ordered = [...flow.states].sort((first, second) => main.includes(second.name) - main.includes(first.name));
  for (const state of ordered) {
    const column = columns.get(state.name);
    const taken = used.get(column) ?? new Set();
    let row = main.includes(state.name) ? 0 : 1;
    while (taken.has(row)) {
      row += 1;
    }
    used.set(column, taken.add(row));
    nodes.set(state.name, { state, column, row, size, x: EDGE + column * (size.width + size.across), y: TOP + row * (HEIGHT + DOWN) });
  }
  return nodes;
}

const along = (at, [first, second, third, last]) => (1 - at) ** 3 * first + 3 * (1 - at) ** 2 * at * second + 3 * (1 - at) * at ** 2 * third + at ** 3 * last;

const curve = (...points) => {
  const [[x1, y1], [x2, y2], [x3, y3], [x4, y4]] = points;
  return { path: `M${x1} ${y1}C${x2} ${y2} ${x3} ${y3} ${x4} ${y4}`, spot: (at) => [0, 1].map((side) => along(at, points.map((point) => point[side]))) };
};

const overlap = (first, second) => Math.max(0, Math.min(first.right, second.right) - Math.max(first.left, second.left)) * Math.max(0, Math.min(first.bottom, second.bottom) - Math.max(first.top, second.top));

export function wrapped(title, longest = WIDE.label, most = 3) {
  const found = [""];
  for (const word of title.split(" ")) {
    const line = [found.at(-1), word].filter(Boolean).join(" ");
    if (line.length <= longest || found.at(-1) === "") {
      found[found.length - 1] = line;
    } else {
      found.push(word);
    }
  }
  return found.length > most ? [...found.slice(0, most - 1), `${found[most - 1]}…`] : found;
}

// Đặt chữ của nút ở chỗ trống nhất trên đường, để không đè lên ô trạng thái và chữ khác
function placed(edges, nodes) {
  const [{ size }] = nodes;
  const taken = nodes.map(({ x, y }) => ({ left: x - 4, right: x + size.width + 4, top: y - 2, bottom: y + HEIGHT + 2 }));
  return edges.map(({ spot, items, ...edge }) => {
    const texts = items.map(({ action }) => wrapped(action.title || NAMELESS, size.label));
    const width = Math.max(...texts.flat().map((line) => line.length)) * LETTER;
    const height = texts.flat().length * LINE;
    const options = SPOTS.map((at) => {
      const [x, y] = spot(at);
      const box = { left: x - width / 2, right: x + width / 2, top: y - height / 2, bottom: y + height / 2 };
      return { x, y, box, cost: taken.reduce((sum, other) => sum + overlap(box, other), 0) };
    });
    const best = options.reduce((found, option) => (option.cost < found.cost ? option : found));
    taken.push(best.box);
    const before = (place) => texts.slice(0, place).flat().length;
    return { ...edge, labels: items.map((item, place) => ({ ...item, lines: texts[place], x: best.x, y: best.box.top + (before(place) + 0.5) * LINE })) };
  });
}

function route(from, to) {
  const { width } = from.size;
  const far = Math.abs(to.column - from.column);
  if (from === to) {
    const x = from.x + width;
    return curve([x - 56, from.y], [x - 56, from.y - 44], [x - 16, from.y - 44], [x - 16, from.y]);
  }
  if (to.column > from.column) {
    if (from.row === to.row && far > 1) {
      const [start, end, high] = [from.x + width * 0.62, to.x + width * 0.38, from.y - 26 - 14 * far];
      return curve([start, from.y], [start, high], [end, high], [end, to.y]);
    }
    if (from.row !== to.row && far > 1) {
      const [start, end] = [from.x + width * 0.72, to.y + HEIGHT / 2];
      return curve([start, from.y + (to.row > from.row ? HEIGHT : 0)], [start, end], [to.x - 60, end], [to.x, end]);
    }
    const [one, two] = [from.y + HEIGHT / 2, to.y + HEIGHT / 2];
    return curve([from.x + width, one], [from.x + width + 54, one], [to.x - 54, two], [to.x, two]);
  }
  if (to.column === from.column) {
    const [upper, lower] = to.row > from.row ? [from.y + HEIGHT, to.y] : [from.y, to.y + HEIGHT];
    const x = from.x + width * (to.row > from.row ? 0.4 : 0.6);
    return curve([x, upper], [x, (upper + lower) / 2], [x, (upper + lower) / 2], [x, lower]);
  }
  if (from.row === to.row) {
    const [start, end, low] = [from.x + width * 0.3, to.x + width * (far > 1 ? 0.4 : 0.7), from.y + HEIGHT + 26 + 30 * Math.min(far, 3)];
    return curve([start, from.y + HEIGHT], [start, low], [end, low], [end, to.y + HEIGHT]);
  }
  const start = from.x + width * 0.3;
  const [leave, reach] = from.row > to.row ? [from.y, to.y + HEIGHT] : [from.y + HEIGHT, to.y];
  return curve([start, leave], [start, (leave + reach) / 2], [to.x + width * 0.5, (leave + reach) / 2], [to.x + width * 0.5, reach]);
}

export function flowMap(flow) {
  const nodes = nodesOf(flow);
  const pairs = new Map();
  flow.actions.forEach((action, index) => {
    for (const name of action.from.filter((item) => nodes.has(item) && nodes.has(action.to))) {
      const key = `${name}>${action.to}`;
      pairs.set(key, [...(pairs.get(key) ?? []), { action, index }]);
    }
  });
  const all = [...nodes.values()];
  const lines = [...pairs].map(([key, items]) => ({ key, items, back: items.every(({ action }) => action.side), ...route(...key.split(">").map((name) => nodes.get(name))) }));
  const edges = placed(lines, all);
  const lowest = Math.max(...all.map((node) => node.y + HEIGHT), ...edges.flatMap((edge) => edge.labels.map((label) => label.y + label.lines.length * LINE)));
  return { nodes: all, edges, width: Math.max(...all.map((node) => node.x)) + all[0].size.width + EDGE, height: lowest + EDGE };
}
