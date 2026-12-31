// SPDX-License-Identifier: Apache-2.0
import { sha256 } from "../../../shared/js/utils/sha256.js";

const SLICE = 12;
const letters = new TextEncoder();
const pause = () => new Promise((resolve) => setTimeout(resolve));

export function zeroBits(digest) {
  const at = digest.findIndex((byte) => byte > 0);
  return at < 0 ? digest.length * 8 : at * 8 + Math.clz32(digest[at]) - 24;
}

// Tìm một số làm cho mã băm của phần đầu vé kèm số đó có đủ bit 0 ở đầu. Tính từng lát ngắn để trang vẫn gõ được
export async function solve(ticket, bits) {
  const [nonce] = ticket.split(".");
  let until = performance.now() + SLICE;
  for (let number = 0; ; number += 1) {
    if (zeroBits(sha256(letters.encode(`${nonce}.${number}`))) >= bits) {
      return String(number);
    }
    if (performance.now() > until) {
      await pause();
      until = performance.now() + SLICE;
    }
  }
}
