// SPDX-License-Identifier: Apache-2.0
export function plain(text) {
  return text
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replaceAll("đ", "d");
}

export function pattern(word) {
  return `*${plain(word).replace(/[\\%_]/g, "\\$&")}*`;
}
