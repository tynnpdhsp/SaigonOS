// SPDX-License-Identifier: Apache-2.0
const GROUPED = /^-?\d{1,3}(?:\.\d{3})+(?:,\d+)?$/;
const PLAIN = /^-?\d+(?:[.,]\d+)?$/;
const NBSP = "\u00a0";
const formatter = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 20 });

export const numberText = (value, plain = false) => (plain ? String(value).replace(".", ",") : formatter.format(value));

export function measured(value, unit, plain = false) {
  const text = numberText(value, plain);
  return unit ? `${text}${unit === "%" ? "" : NBSP}${unit}` : text;
}

export function numberIn(text) {
  const typed = text.replace(/\s/g, "");
  if (GROUPED.test(typed)) {
    return Number(typed.replaceAll(".", "").replace(",", "."));
  }
  return PLAIN.test(typed) ? Number(typed.replace(",", ".")) : null;
}

export function decimalsOf(value) {
  const [, digits = "", power = "0"] = /^-?\d+(?:\.(\d+))?(?:e([+-]\d+))?$/.exec(String(value)) ?? [];
  return Math.max(0, digits.length - Number(power));
}
