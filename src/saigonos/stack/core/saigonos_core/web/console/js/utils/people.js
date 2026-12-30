// SPDX-License-Identifier: Apache-2.0
import { slug } from "../../../shared/js/utils/names.js";

const LOGIN = /^[a-z0-9][a-z0-9._@-]{1,}$/;
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const LETTERS = ["ABCDEFGHJKLMNPQRSTUVWXYZ", "abcdefghijkmnpqrstuvwxyz", "23456789", "abcdefghijkmnpqrstuvwxyz"];
const BLOCKS = 3;

export const unitOf = (person) => person.attributes?.unit?.[0] ?? "";

export function namesOf(text) {
  const words = text.trim().split(/\s+/).filter(Boolean);
  return { lastName: words.slice(0, -1).join(" "), firstName: words.at(-1) ?? "" };
}

export function loginFrom(text) {
  const words = slug(text, " ").split(" ").filter(Boolean);
  const last = words.pop() ?? "";
  return last + words.map((word) => word[0]).join("");
}

export function newPassword() {
  const numbers = crypto.getRandomValues(new Uint32Array(BLOCKS * LETTERS.length));
  const letters = [...numbers].map((number, at) => LETTERS[at % LETTERS.length][number % LETTERS[at % LETTERS.length].length]).join("");
  return letters.match(/.{4}/g).join("-");
}

export function wrongIn({ name, username, email }) {
  const { lastName } = namesOf(name);
  return {
    name: lastName ? null : "Hãy nhập cả họ và tên.",
    username: LOGIN.test(username) ? null : "Tên đăng nhập gồm chữ thường không dấu, chữ số và các dấu . _ -, dài ít nhất 2 ký tự.",
    email: email === "" || EMAIL.test(email) ? null : "Hãy nhập đúng địa chỉ email.",
  };
}
