// SPDX-License-Identifier: Apache-2.0
import { freeName } from "../../../shared/js/utils/names.js";
import { operandsOf } from "./formula.js";
import { FLOWING, MADE } from "./screens.js";
import { isComputed, kindOf, typeOf } from "./types.js";

const NAME = { length: 26, fallback: "mau_in" };
const SIGN_NOTE = "(Ký, ghi rõ họ tên)";

export const PRINT_LIMIT = 10;
export const PRINT_BLOCK_LIMIT = 40;
export const SIGN_LIMIT = 4;
export const PAPERS = [
  { value: "portrait", title: "A4 dọc" },
  { value: "landscape", title: "A4 ngang" },
];
export const ALIGNS = [
  { value: "justify", title: "Đều hai bên" },
  { value: "left", title: "Trái" },
  { value: "center", title: "Giữa" },
  { value: "right", title: "Phải" },
];
export const PRINT_KINDS = [
  { kind: "head", title: "Phần đầu", about: "Tên cơ quan, Quốc hiệu, Tiêu ngữ, địa danh và ngày" },
  { kind: "title", title: "Tên văn bản", about: "Chữ in hoa ở giữa, có thể kèm trích yếu" },
  { kind: "text", title: "Đoạn chữ", about: "Chèn được giá trị của các trường" },
  { kind: "lines", title: "Bảng dòng con", about: "Ví dụ các mặt hàng của đề nghị", fits: (manifest, entity) => childrenOf(manifest, entity).length > 0 },
  { kind: "steps", title: "Quá trình xử lý", about: "Ai đã duyệt, lúc nào, ý kiến gì", fits: (_, entity) => Boolean(entity.workflow) },
  { kind: "signs", title: "Chữ ký", about: "Tối đa 4 người ký, có thể kèm Nơi nhận" },
];
export const PRINT_STARTS = [
  { kind: "form", title: "Phiếu có sẵn các trường", about: "Phần đầu, tên phiếu, mọi trường của bảng và chữ ký. Sửa lại cho vừa ý." },
  { kind: "letter", title: "Đơn", about: "Quốc hiệu, tên đơn, kính gửi, nội dung và chữ ký người làm đơn." },
  { kind: "blank", title: "Trang trắng", about: "Chỉ có tên văn bản, tự thêm từng khối." },
];

export const childrenOf = (manifest, entity) => manifest.entities.filter((item) => item.part_of === entity.name && item.title);
export const kindOfBlock = (kind) => PRINT_KINDS.find((item) => item.kind === kind);

// Các giá trị chèn được vào văn bản, số viết được bằng chữ và ngày giờ bỏ được giờ
export function printable(manifest, entity, kinds) {
  const made = [...MADE, ...(entity.workflow ? FLOWING : [])].map((field) => ({ name: field.name, title: field.title, field, entity }));
  return [...operandsOf(manifest, entity), ...made].flatMap((item) => {
    const kind = kindOf(item.entity, item.field, kinds);
    return [
      item,
      ...(kind === "number" && !item.field.plain ? [{ ...item, name: `${item.name}:chu`, title: `${item.title}, bằng chữ`, extra: true }] : []),
      ...(kind === "datetime" ? [{ ...item, name: `${item.name}:ngay`, title: `${item.title}, chỉ ngày`, extra: true }] : []),
    ];
  });
}

const upper = (title) => title.toLocaleUpperCase("vi");
const signer = (title, name) => ({ title, note: SIGN_NOTE, ...(name ? { name } : {}) });
const codeIn = (entity) => entity.fields.find((field) => typeOf(field) === "code");
const wordsOf = (entity) => entity.fields.filter((field) => field.title && !["file", "code"].includes(typeOf(field)) && !(isComputed(field) && typeOf(field) === "rollup" && field.rollup.take === "count"));

function formBlocks(manifest, entity) {
  const code = codeIn(entity);
  return [
    { kind: "head", agency: "{owner_unit}", ...(code ? { number: `Số: {${code.name}}` } : {}), date: "created_at" },
    { kind: "title", text: `PHIẾU ${upper(entity.title)}` },
    { kind: "text", text: ["Người lập: {owner}", ...wordsOf(entity).map((field) => `${field.title}: {${field.name}}`)].join("\n"), align: "left" },
    ...childrenOf(manifest, entity).map((child) => ({ kind: "lines", table: child.name })),
    { kind: "signs", signs: [signer("NGƯỜI LẬP", "{owner}"), signer("NGƯỜI PHÊ DUYỆT")] },
  ];
}

function letterBlocks(_, entity) {
  const body = wordsOf(entity).filter((field) => !isComputed(field)).map((field) => `${field.title}: {${field.name}}`);
  return [
    { kind: "head", date: "created_at" },
    { kind: "title", text: `ĐƠN ${upper(entity.title.replace(/^đơn\s+/iu, ""))}` },
    { kind: "text", text: "Kính gửi: Trưởng {owner_unit}", align: "center" },
    { kind: "text", text: ["Tôi tên là {owner}, đang công tác tại {owner_unit}.", ...body, "Tôi xin chân thành cảm ơn."].join("\n") },
    { kind: "signs", signs: [signer("NGƯỜI DUYỆT"), signer("NGƯỜI LÀM ĐƠN", "{owner}")] },
  ];
}

const START_BLOCKS = { form: formBlocks, letter: letterBlocks, blank: (_, entity) => [{ kind: "title", text: upper(entity.title) }] };
const START_TITLES = { form: "Phiếu", letter: "Đơn", blank: "Mẫu in" };

const namesOf = (prints, except) => prints.filter((print) => print !== except).map((print) => print.name);
const takenNames = (entity, live, except) => [...namesOf(entity.prints ?? [], except), ...namesOf(live?.prints ?? [])];

export function addPrint(manifest, entity, live, start) {
  const used = new Set((entity.prints ?? []).map((print) => print.title));
  let title = `${START_TITLES[start]} ${entity.title.toLocaleLowerCase("vi")}`.replace(/^(\S+) \1\b/iu, "$1");
  for (let number = 2, first = title; used.has(title); number += 1) {
    title = `${first} ${number}`;
  }
  const print = { name: freeName(title, { ...NAME, taken: takenNames(entity, live) }), title, blocks: START_BLOCKS[start](manifest, entity) };
  entity.prints = [...(entity.prints ?? []), print];
  return print;
}

export function retitlePrint(entity, live, print, title) {
  print.title = title;
  if (!live?.prints?.some((item) => item.name === print.name)) {
    print.name = freeName(title, { ...NAME, taken: takenNames(entity, live, print) });
  }
}

export function dropPrint(entity, print) {
  entity.prints = entity.prints.filter((item) => item !== print);
  if (entity.prints.length === 0) {
    delete entity.prints;
  }
}

export function firstPrintBlock(manifest, entity, kind) {
  switch (kind) {
    case "head":
      return { kind, agency: "{owner_unit}" };
    case "title":
    case "text":
      return { kind, text: "" };
    case "lines":
      return { kind, table: childrenOf(manifest, entity)[0].name };
    case "signs":
      return { kind, signs: [signer("NGƯỜI LẬP", "{owner}")] };
    default:
      return { kind };
  }
}

export function tidyPrintBlock(block) {
  for (const key of ["sub", "over", "agency", "number", "place", "date", "bold", "italic"].filter((name) => !block[name])) {
    delete block[key];
  }
  for (const key of ["columns", "receivers"].filter((name) => block[name]?.length === 0)) {
    delete block[key];
  }
  if (block.align === "justify") {
    delete block.align;
  }
  if (block.kind === "head" && !block.agency) {
    delete block.over;
    delete block.number;
  }
  for (const sign of block.signs ?? []) {
    for (const key of ["note", "name"].filter((name) => !sign[name])) {
      delete sign[key];
    }
  }
}

export function printBlockText(block, shown) {
  const [first = ""] = (block.text ?? "").split("\n");
  switch (block.kind) {
    case "head":
      return block.agency ? shown(block.agency) : "Quốc hiệu, Tiêu ngữ";
    case "signs":
      return block.signs.map((sign) => sign.title).filter(Boolean).join(", ");
    case "title":
    case "text":
      return shown(first);
    default:
      return "";
  }
}
