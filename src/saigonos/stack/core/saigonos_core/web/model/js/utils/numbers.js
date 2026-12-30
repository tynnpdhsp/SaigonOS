// SPDX-License-Identifier: Apache-2.0
const GROUPED = /^-?\d{1,3}(?:\.\d{3})+(?:,\d+)?$/;
const PLAIN = /^-?\d+(?:[.,]\d+)?$/;
const formatter = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 20 });

export const numberText = (value) => formatter.format(value);

export function numberIn(text) {
  const typed = text.replace(/\s/g, "");
  if (GROUPED.test(typed)) {
    return Number(typed.replaceAll(".", "").replace(",", "."));
  }
  return PLAIN.test(typed) ? Number(typed.replace(",", ".")) : null;
}
