// SPDX-License-Identifier: Apache-2.0
const DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"];
const GROUPS = ["", "nghìn", "triệu"];
const BILLION = 1_000_000_000;
const MOST = 1_000_000_000_000_000;

function unitWord(unit, tens) {
  if (unit === 1 && tens > 1) {
    return "mốt";
  }
  if (unit === 5 && tens > 0) {
    return "lăm";
  }
  return unit === 4 && tens > 1 ? "tư" : DIGITS[unit];
}

function threeDigits(value, full) {
  const [hundreds, tens, unit] = [Math.floor(value / 100), Math.floor((value % 100) / 10), value % 10];
  const words = hundreds > 0 || full ? [DIGITS[hundreds], "trăm"] : [];
  if (tens === 0) {
    return unit > 0 ? [...words, ...(words.length > 0 ? ["linh"] : []), DIGITS[unit]] : words;
  }
  return [...words, ...(tens === 1 ? ["mười"] : [DIGITS[tens], "mươi"]), ...(unit > 0 ? [unitWord(unit, tens)] : [])];
}

function whole(value) {
  if (value >= BILLION) {
    const rest = value % BILLION;
    return [...whole(Math.floor(value / BILLION)), "tỷ", ...(rest > 0 ? below(rest, true) : [])];
  }
  return value === 0 ? [DIGITS[0]] : below(value, false);
}

function below(value, full) {
  const words = [];
  for (let place = GROUPS.length - 1; place >= 0; place -= 1) {
    const group = Math.floor(value / 1000 ** place) % 1000;
    if (group > 0) {
      words.push(...threeDigits(group, full || words.length > 0), ...(GROUPS[place] ? [GROUPS[place]] : []));
    }
  }
  return words;
}

// Số viết bằng chữ, ví dụ một triệu hai trăm nghìn đồng
export function inWords(value, unit = "") {
  if (!Number.isFinite(value) || Math.abs(value) >= MOST) {
    return String(value);
  }
  const [integer, digits = ""] = String(Math.abs(value)).split(".");
  const words = [...(value < 0 ? ["âm"] : []), ...whole(Number(integer)), ...(digits ? ["phẩy", ...[...digits].map((digit) => DIGITS[Number(digit)])] : [])];
  const text = [...words, unit === "%" ? "phần trăm" : unit].filter(Boolean).join(" ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
