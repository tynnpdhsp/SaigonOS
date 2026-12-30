// SPDX-License-Identifier: Apache-2.0
const NUMBER = /^-?\d+(?:[.,]\d+)?$/;

export const numberText = (value) => (value === undefined || value === null ? "" : String(value).replace(".", ","));

export function numberOf(typed) {
  const text = typed.trim();
  return NUMBER.test(text) ? Number(text.replace(",", ".")) : text === "" ? undefined : text;
}
