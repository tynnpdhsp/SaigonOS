// SPDX-License-Identifier: Apache-2.0
import { moment } from "../../../shared/js/utils/format.js";
import { DAY, HOUR } from "./moments.js";

const NBSP = "\u00a0";

function length(milliseconds) {
  if (milliseconds >= DAY) {
    return `${Math.floor(milliseconds / DAY)}${NBSP}ngày`;
  }
  return milliseconds >= HOUR ? `${Math.floor(milliseconds / HOUR)}${NBSP}giờ` : `${Math.max(1, Math.floor(milliseconds / 60_000))}${NBSP}phút`;
}

export const isLate = (due, now = Date.now()) => due !== null && due !== undefined && Date.parse(due) < now;

export function dueText(due, now = Date.now()) {
  const left = Date.parse(due) - now;
  return left < 0 ? `Quá hạn ${length(-left)}` : `Còn ${length(left)}`;
}

export const dueLine = (due) => `Hạn xử lý ${moment(due)}, ${dueText(due).charAt(0).toLowerCase()}${dueText(due).slice(1)}.`;
