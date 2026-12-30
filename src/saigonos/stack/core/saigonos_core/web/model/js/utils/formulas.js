// SPDX-License-Identifier: Apache-2.0
import { dayText } from "../../../shared/js/utils/days.js";
import { moment } from "../../../shared/js/utils/format.js";
import { clockSeconds, DAY, dayAt, dayNumber, dayOf, HOUR, momentAt } from "./moments.js";

const DIGITS = 15;
const words = new Intl.Collator("vi");
const COMPARE = {
  "=": (order) => order === 0,
  "<>": (order) => order !== 0,
  "<": (order) => order < 0,
  "<=": (order) => order <= 0,
  ">": (order) => order > 0,
  ">=": (order) => order >= 0,
};
const KINDS = ["number", "text", "boolean"];
const LOGIC = new Set(["AND", "OR", "NOT", "EMPTY"]);

export const tidy = (value) => (Number.isFinite(value) ? Number(value.toPrecision(DIGITS)) : null);

export function rounded(value, decimals = 0) {
  if (value === null) {
    return null;
  }
  const size = Math.round(Number(`${tidy(Math.abs(value))}e${decimals}`));
  return Number(`${Math.sign(value) * size}e-${decimals}`);
}

function kindOf(node) {
  const literal = KINDS.find((kind) => kind in node);
  if (literal) {
    return literal;
  }
  if ("field" in node) {
    return node.kind;
  }
  if ("call" in node) {
    if (node.call === "IF") {
      return kindOf(node.args[1]);
    }
    return LOGIC.has(node.call) ? "boolean" : node.call === "CONCAT" ? "text" : "number";
  }
  if (node.op === "&") {
    return "text";
  }
  if (node.op in COMPARE) {
    return "boolean";
  }
  const first = kindOf(node.args[0]);
  const moving = node.args.length === 2 && (first === "date" || first === "datetime");
  return moving && kindOf(node.args[1]) === "number" ? first : "number";
}

export function ordered(kind, first, second) {
  if (first === null || second === null) {
    return null;
  }
  switch (kind) {
    case "text":
      return first === second ? 0 : words.compare(first, second) || 1;
    case "person":
      return first === second ? 0 : 1;
    case "datetime":
      return Date.parse(first) - Date.parse(second);
    case "time":
      return clockSeconds(first) - clockSeconds(second);
    case "date":
      return dayNumber(first) - dayNumber(second);
    default:
      return Number(first) - Number(second);
  }
}

function shownText(kind, value) {
  switch (kind) {
    case "date":
      return dayText(value);
    case "datetime":
      return moment(value).split("\u00a0").reverse().join(" ");
    case "time":
      return value.slice(0, 5);
    case "boolean":
      return value ? "Có" : "Không";
    default:
      return String(value);
  }
}

class Reader {
  constructor(valueOf) {
    this.valueOf = valueOf;
  }

  raw(node) {
    return "field" in node ? (this.valueOf(node.field) ?? null) : this.read(node);
  }

  text(node) {
    if (node.kind === "person") {
      return this.valueOf(`${node.field}_name`) ?? "";
    }
    const value = this.raw(node);
    if (value === null) {
      return "";
    }
    return node.titles ? (node.titles[value] ?? "") : shownText(kindOf(node), value);
  }

  read(node) {
    const literal = KINDS.find((kind) => kind in node);
    if (literal) {
      return node[literal];
    }
    if ("field" in node) {
      const blank = { number: 0, boolean: false }[node.kind] ?? null;
      return this.raw(node) ?? blank;
    }
    return "op" in node ? this.operation(node.op, node.args) : this.call(node.call, node.args);
  }

  operation(sign, args) {
    if (sign === "&") {
      return args.map((item) => this.text(item)).join("");
    }
    const [first, second] = args.map((item) => this.read(item));
    if (sign === "neg") {
      return first === null ? null : -first;
    }
    const [kind, other] = args.map(kindOf);
    if (sign in COMPARE) {
      const order = kind === "text" ? ordered(kind, first ?? "", second ?? "") : ordered(kind, first, second);
      return order !== null && COMPARE[sign](order);
    }
    if (first === null || second === null) {
      return null;
    }
    const step = sign === "-" ? -1 : 1;
    if (kind === "date") {
      return other === "date" ? dayNumber(first) - dayNumber(second) : dayAt(dayNumber(first) + step * rounded(second));
    }
    if (kind === "datetime") {
      return momentAt(Date.parse(first) + step * second * DAY);
    }
    const results = { "+": first + second, "-": first - second, "*": first * second, "/": second === 0 ? null : first / second };
    return results[sign] === null ? null : tidy(results[sign]);
  }

  call(name, args) {
    switch (name) {
      case "EMPTY":
        return this.raw(args[0]) === null;
      case "CONCAT":
        return args.map((item) => this.text(item)).join("");
      case "MIN":
      case "MAX": {
        const values = args.map((item) => this.raw(item)).filter((value) => value !== null);
        return values.length === 0 ? null : Math[name.toLowerCase()](...values);
      }
      case "IF":
        return this.read(this.read(args[0]) ? args[1] : args[2]);
      case "AND":
        return args.every((item) => this.read(item));
      case "OR":
        return args.some((item) => this.read(item));
      case "NOT":
        return !this.read(args[0]);
      default:
        return this.measure(name, args);
    }
  }

  measure(name, args) {
    const [first, second = 0] = args.map((item) => this.read(item));
    if (first === null || second === null) {
      return null;
    }
    const kind = kindOf(args[0]);
    const day = (value) => (kind === "datetime" ? dayOf(value) : value);
    switch (name) {
      case "ROUND":
        return rounded(first, second);
      case "ABS":
        return Math.abs(first);
      case "DAYS":
        return dayNumber(day(first)) - dayNumber(day(second));
      case "HOURS":
        return rounded(ordered(kind, first, second) / (kind === "time" ? 3600 : HOUR), 2);
      default:
        return Number(day(first).split("-")[["YEAR", "MONTH", "DAY"].indexOf(name)]);
    }
  }
}

export function formulaValue({ tree, given, result, decimals }, valueOf) {
  const value = new Reader(valueOf).read(tree);
  if (result === "text") {
    return value?.replace(/^ +| +$/g, "") || null;
  }
  if ((result === "number" || result === "boolean") && given.length > 0 && given.every((name) => (valueOf(name) ?? null) === null)) {
    return null;
  }
  return result === "number" && decimals !== undefined ? rounded(value, decimals) : value;
}
