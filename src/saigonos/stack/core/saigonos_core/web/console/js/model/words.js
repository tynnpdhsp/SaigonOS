// SPDX-License-Identifier: Apache-2.0
const PLACE = /\{([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)?)(:chu|:ngay)?\}/g;
const SHOWN_PLACE = /\[([^\]]+)\]/g;

const plain = (title) => title.trim().toLowerCase();

// Trên màn hình soạn, tên trường viết bằng tiếng Việt trong ngoặc vuông
export function shownText(text, operands) {
  return (text ?? "").replace(PLACE, (whole, name, how = "") => {
    const found = operands.find((item) => item.name === `${name}${how}`);
    return found ? `[${found.title}]` : whole;
  });
}

export function storedText(text, operands) {
  return text.replace(SHOWN_PLACE, (whole, title) => {
    const found = operands.find((item) => plain(item.title) === plain(title));
    return found ? `{${found.name}}` : whole;
  });
}

export const mapPlaces = (text, change) => text.replace(PLACE, (_, name, how = "") => `{${change(name)}${how}}`);
