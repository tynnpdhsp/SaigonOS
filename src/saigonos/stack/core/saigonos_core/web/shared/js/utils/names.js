// SPDX-License-Identifier: Apache-2.0
export function plain(text) {
  return text
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replaceAll("đ", "d");
}

export function slug(title, mark = "_") {
  return plain(title)
    .replace(/[^a-z0-9]+/g, mark)
    .replace(new RegExp(`^${mark}+|${mark}+$`, "g"), "");
}

function shortened(name, length, mark) {
  if (name.length <= length) {
    return name;
  }
  const at = name.lastIndexOf(mark, length);
  return name.slice(0, at > 0 ? at : length);
}

export function freeName(title, { taken = [], length, fallback, mark = "_" }) {
  const wanted = slug(title, mark);
  const base = shortened(/^[a-z]/.test(wanted) ? wanted : [fallback, wanted].filter(Boolean).join(mark), length, mark);
  const used = new Set(taken);
  let found = base;
  for (let number = 2; used.has(found); number += 1) {
    const tail = `${mark}${number}`;
    found = `${shortened(base, length - tail.length, mark)}${tail}`;
  }
  return found;
}

// Viết thường chữ đầu khi tên đứng giữa câu, giữ nguyên chữ viết tắt như CNTT
export const inner = (title) => (/^\p{Lu}\p{Ll}/u.test(title) ? title.charAt(0).toLowerCase() + title.slice(1) : title);
