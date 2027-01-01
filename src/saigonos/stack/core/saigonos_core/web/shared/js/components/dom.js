// SPDX-License-Identifier: Apache-2.0
const SVG = "http://www.w3.org/2000/svg";
const ICONS = {
  apps: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  users:
    '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.6 3-5.5 6.5-5.5s6.5 1.9 6.5 5.5"/><path d="M15.5 4.8a3.5 3.5 0 0 1 0 6.4"/><path d="M18 14.9c2.2.7 3.5 2.4 3.5 5.1"/>',
  system:
    '<rect x="3" y="4" width="18" height="7" rx="1"/><rect x="3" y="13" width="18" height="7" rx="1"/><line x1="7" y1="7.5" x2="7.01" y2="7.5"/><line x1="7" y1="16.5" x2="7.01" y2="16.5"/>',
  key: '<circle cx="7.5" cy="16.5" r="4"/><path d="M10.4 13.6 20 4"/><path d="M15.5 8.5l3 3"/><path d="M18 6l2.5 2.5"/>',
  account: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
  settings:
    '<path d="M10.50 4.96 L10.83 2.47 L13.17 2.47 L13.50 4.96 L15.92 5.96 L17.91 4.44 L19.56 6.09 L18.04 8.08 L19.04 10.50 L21.53 10.83 L21.53 13.17 L19.04 13.50 L18.04 15.92 L19.56 17.91 L17.91 19.56 L15.92 18.04 L13.50 19.04 L13.17 21.53 L10.83 21.53 L10.50 19.04 L8.08 18.04 L6.09 19.56 L4.44 17.91 L5.96 15.92 L4.96 13.50 L2.47 13.17 L2.47 10.83 L4.96 10.50 L5.96 8.08 L4.44 6.09 L6.09 4.44 L8.08 5.96 Z"/><circle cx="12" cy="12" r="3"/>',
  logout: '<path d="M14 4h5v16h-5"/><polyline points="10 8 6 12 10 16"/><line x1="6" y1="12" x2="15" y2="12"/>',
  plus: '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
  open: '<path d="M14 4h6v6"/><line x1="20" y1="4" x2="11" y2="13"/><path d="M18 14v6H4V6h6"/>',
  back: '<polyline points="15 6 9 12 15 18"/>',
  right: '<polyline points="9 6 15 12 9 18"/>',
  down: '<polyline points="6 9 12 15 18 9"/>',
  up: '<polyline points="6 15 12 9 18 15"/>',
  calendar:
    '<rect x="3" y="5" width="18" height="16" rx="1"/><line x1="3" y1="10" x2="21" y2="10"/><line x1="8" y1="3" x2="8" y2="7"/><line x1="16" y1="3" x2="16" y2="7"/>',
  bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2.5h-15Z"/><path d="M10 21a2 2 0 0 0 4 0"/>',
  inbox: '<path d="M3 13l3-8h12l3 8v6H3Z"/><path d="M3 13h5l1.5 3h5L16 13h5"/>',
  clock: '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15.5 14"/>',
  table:
    '<rect x="3" y="4" width="18" height="16" rx="1"/><line x1="3" y1="9.5" x2="21" y2="9.5"/><line x1="9" y1="9.5" x2="9" y2="20"/>',
  home: '<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 9.8V20h13V9.8"/><path d="M10 20v-6h4v6"/>',
  file: '<path d="M6 3h8l5 5v13H6Z"/><path d="M14 3v5h5"/><line x1="9" y1="13" x2="16" y2="13"/><line x1="9" y1="17" x2="14" y2="17"/>',
  folder: '<path d="M3 6h6l2 3h10v10.5H3Z"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="1"/><polyline points="3.5 6.5 12 13 20.5 6.5"/>',
  building:
    '<rect x="5" y="3" width="14" height="18" rx="1"/><path d="M10 21v-4h4v4"/><line x1="9" y1="7.5" x2="9.01" y2="7.5"/><line x1="15" y1="7.5" x2="15.01" y2="7.5"/><line x1="9" y1="12" x2="9.01" y2="12"/><line x1="15" y1="12" x2="15.01" y2="12"/>',
  box: '<path d="M12 3 20.5 7.5v9L12 21l-8.5-4.5v-9Z"/><polyline points="3.5 7.5 12 12 20.5 7.5"/><line x1="12" y1="12" x2="12" y2="21"/>',
  cart: '<path d="M2.5 4H5l2.5 11h10.5l2.5-8H6"/><circle cx="9" cy="19" r="1.5"/><circle cx="17" cy="19" r="1.5"/>',
  tool: '<path d="M14.5 6.5a4.5 4.5 0 0 1 5.8-1.3l-3 3 1.5 1.5 3-3a4.5 4.5 0 0 1-6.1 5.6L8 20a2.1 2.1 0 0 1-3-3l7.7-7.7a4.5 4.5 0 0 1 1.8-2.8Z"/>',
  money: '<rect x="2.5" y="6" width="19" height="12" rx="1"/><circle cx="12" cy="12" r="2.8"/><line x1="6" y1="12" x2="6.01" y2="12"/><line x1="18" y1="12" x2="18.01" y2="12"/>',
  chart: '<polyline points="4 4 4 20 20 20"/><line x1="8.5" y1="16" x2="8.5" y2="12"/><line x1="13" y1="16" x2="13" y2="7"/><line x1="17.5" y1="16" x2="17.5" y2="10"/>',
  check: '<rect x="3.5" y="3.5" width="17" height="17" rx="1"/><polyline points="8 12.5 11 15.5 16.5 9"/>',
  flag: '<line x1="5" y1="3" x2="5" y2="21"/><path d="M5 4h13l-3 4.5L18 13H5"/>',
  car: '<path d="M3 16v-4l2.5-6h13L21 12v4Z"/><line x1="3" y1="12" x2="21" y2="12"/><circle cx="7" cy="17.5" r="1.8"/><circle cx="17" cy="17.5" r="1.8"/>',
  book: '<path d="M12 6c-2-1.6-5-2-8.5-2v14.5c3.5 0 6.5.4 8.5 2 2-1.6 5-2 8.5-2V4c-3.5 0-6.5.4-8.5 2Z"/><line x1="12" y1="6" x2="12" y2="20.5"/>',
  grip: '<circle cx="9" cy="6" r="1"/><circle cx="15" cy="6" r="1"/><circle cx="9" cy="12" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="9" cy="18" r="1"/><circle cx="15" cy="18" r="1"/>',
  trash: '<polyline points="4 7 20 7"/><path d="M9 7V4h6v3"/><path d="M6 7l1 13h10l1-13"/><line x1="10" y1="11" x2="10" y2="16"/><line x1="14" y1="11" x2="14" y2="16"/>',
  undo: '<polyline points="8 5 4 9 8 13"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
  redo: '<polyline points="16 5 20 9 16 13"/><path d="M20 9H10a6 6 0 0 0 0 12h3"/>',
  close: '<line x1="6" y1="6" x2="18" y2="18"/><line x1="18" y1="6" x2="6" y2="18"/>',
  menu: '<line x1="4" y1="6" x2="20" y2="6"/><line x1="4" y1="12" x2="20" y2="12"/><line x1="4" y1="18" x2="20" y2="18"/>',
};

export const HANDLERS = Symbol("handlers");

function dressed(node, props, children) {
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) {
      continue;
    }
    if (key.startsWith("on")) {
      node[key] = value;
      node[HANDLERS] = [...(node[HANDLERS] ?? []), key];
    } else if (key === "style") {
      // Chính sách của trang chặn thuộc tính style viết thẳng, nhưng cho đặt qua CSSOM
      node.style.cssText = value;
    } else {
      node.setAttribute(key, value === true ? "" : value);
    }
  }
  node.append(...children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

export function h(tag, props = {}, ...children) {
  return dressed(document.createElement(tag), props, children);
}

export function svg(tag, props = {}, ...children) {
  return dressed(document.createElementNS(SVG, tag), props, children);
}

export function icon(name) {
  const node = document.createElementNS(SVG, "svg");
  node.setAttribute("viewBox", "0 0 24 24");
  node.setAttribute("aria-hidden", "true");
  node.innerHTML = ICONS[name];
  return node;
}
