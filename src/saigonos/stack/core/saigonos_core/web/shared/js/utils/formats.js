// SPDX-License-Identifier: Apache-2.0
import { numberText } from "./numbers.js";

export const FORMATS = {
  email: /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/,
  phone: /^\+?[0-9][0-9 .()-]{5,18}[0-9]$/,
  url: /^https?:\/\/\S+$/,
};
const PROBLEMS = {
  email: "Hãy nhập địa chỉ email, ví dụ ten@example.com.",
  phone: "Hãy nhập số điện thoại, ví dụ 0900 000 001.",
  url: "Hãy nhập đường dẫn bắt đầu bằng https://.",
};

export function tooManyDecimals(decimals) {
  return decimals === 0 ? "Hãy nhập một số không có phần thập phân." : `Phần thập phân có tối đa ${numberText(decimals)} chữ số.`;
}

export const formatProblem = (format) => PROBLEMS[format];
