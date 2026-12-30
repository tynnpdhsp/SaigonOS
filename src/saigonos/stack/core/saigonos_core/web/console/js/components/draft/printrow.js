// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { moved } from "../../model/manifest.js";
import { ALIGNS, childrenOf, dropPrint, firstPrintBlock, kindOfBlock, PAPERS, PRINT_BLOCK_LIMIT, PRINT_KINDS, printable, printBlockText, retitlePrint, SIGN_LIMIT, tidyPrintBlock } from "../../model/prints.js";
import { said } from "../../model/problems.js";
import { dated } from "../../model/screens.js";
import { shownText } from "../../model/words.js";
import { check, chosenList, named, openedRow, small, typeChoices } from "./pieces.js";
import { whereInput } from "./viewrow.js";
import { wordsInput } from "./wordsinput.js";

const PRINTED_ON = { value: "", title: "Ngày in" };

export function printRow({ editor, at, index, opened, toggle, refresh, visit }) {
  const entity = editor.manifest.entities[at];
  const print = entity.prints[index];
  const { kinds } = editor;
  const published = editor.published.entity(entity.name);
  const operands = printable(editor.manifest, entity, kinds);
  const id = (...parts) => ["mau-in", index, ...parts].join("-");
  const places = ["entities", at, "prints", index];
  const problem = (...path) => {
    const found = editor.problemAt(...places, ...path);
    return found && said(found);
  };
  const under = (...path) => {
    const [found] = editor.problemsUnder(...places, ...path);
    return found && said(found);
  };
  const change = (edit, key = null) =>
    editor.change((manifest) => {
      const owner = manifest.entities[at];
      const target = owner.prints[index];
      edit(target, owner, manifest);
      if (target.when?.length === 0) {
        delete target.when;
      }
    }, key && `${at}-${id(key)}`);

  function blockInputs(block, place) {
    const part = (...parts) => id("khoi", place, ...parts);
    const put = (edit, key = null) =>
      change((target) => {
        edit(target.blocks[place]);
        tidyPrintBlock(target.blocks[place]);
      }, key && `${place}-${key}`);
    const wrong = (...path) => under("blocks", place, ...path);
    const words = (key, title, more = {}) =>
      wordsInput({ id: part(key), title, text: block[key], operands, problem: wrong(key), put: (text) => put((target) => (target[key] = text), key), leave: refresh, ...more });
    switch (block.kind) {
      case "head":
        return [
          words("agency", "Tên cơ quan ở bên trái", { hint: "Để trống thì phần đầu chỉ có Quốc hiệu và Tiêu ngữ ở giữa." }),
          block.agency ? [words("over", "Cơ quan chủ quản, ở dòng trên"), words("number", "Số văn bản", { hint: "Ví dụ: Số: [Số phiếu]." })] : null,
          labeled(part("place"), "Địa danh", textInput(part("place"), block.place, (typed) => put((target) => (target.place = typed), "place"), { maxlength: "200", placeholder: "Ví dụ: Hà Nội", onblur: refresh }), { problem: wrong("place") }),
          labeled(part("date"), "Ngày của văn bản", selectInput(part("date"), block.date ?? "", [PRINTED_ON, ...named(dated(entity, kinds))], (date) => put((target) => (target.date = date))), { problem: wrong("date"), hint: block.place || block.date ? null : "Chưa có địa danh và ngày thì phần đầu không in dòng ngày tháng." }),
        ];
      case "title":
        return [words("text", "Tên văn bản", { needed: true, hint: "Viết chữ in hoa." }), words("sub", "Trích yếu, ở dòng dưới")];
      case "text":
        return [
          words("text", "Nội dung", { rows: 5, needed: true, most: 2000, hint: "Mỗi dòng là một đoạn." }),
          labeled(part("align"), "Căn chữ", selectInput(part("align"), block.align ?? "justify", ALIGNS, (align) => put((target) => (target.align = align)))),
          h("div", { class: "field" }, h("span", { class: "field-label" }, "Kiểu chữ"), h("div", { class: "choices tight" }, check(part("bold"), "In đậm", block.bold, (checked) => put((target) => (target.bold = checked))), check(part("italic"), "In nghiêng", block.italic, (checked) => put((target) => (target.italic = checked))))),
        ];
      case "lines": {
        const children = childrenOf(editor.manifest, entity);
        const child = children.find((item) => item.name === block.table);
        const fields = (child?.fields ?? []).filter((field) => field.title && field.type !== "file");
        return [
          children.length > 1 ? labeled(part("table"), "Bảng con", selectInput(part("table"), block.table, children.map((item) => ({ value: item.name, title: item.title })), (table) => put((target) => {
            target.table = table;
            delete target.columns;
          })), { problem: wrong("table") }) : null,
          chosenList({ id: part("columns"), title: "Các cột", names: block.columns ?? fields.map((field) => field.name), options: named(fields), change: (edit) => put((target) => edit((target.columns = [...(target.columns ?? fields.map((field) => field.name))]))), add: "Thêm cột", hint: "Cột số thứ tự luôn ở đầu.", problem: wrong("columns") }),
        ];
      }
      case "steps":
        return h("p", { class: "field-hint field-wide" }, "Bảng gồm thời gian, người thực hiện, việc đã làm và ý kiến của từng bước.");
      default:
        return [
          h(
            "div",
            { class: "field field-wide", "data-key": part("receivers") },
            h("label", { class: "field-label", for: part("receivers") }, "Nơi nhận"),
            h("textarea", { id: part("receivers"), class: "input", rows: "2", placeholder: "Mỗi dòng một nơi nhận, ví dụ: Lưu: VT.", oninput: ({ target }) => put((item) => (item.receivers = target.value.split("\n").filter((line) => line.trim())), "receivers"), onblur: refresh }, (block.receivers ?? []).join("\n")),
            wrong("receivers") ? h("p", { class: "field-problem" }, wrong("receivers")) : null,
          ),
          h("div", { class: "field field-wide", "data-key": part("signs") }, h("span", { class: "field-label" }, "Những người ký, từ trái sang phải"), h("ol", { class: "signers" }, block.signs.map((sign, order) => signer(sign, order, block, place, put, wrong))), block.signs.length < SIGN_LIMIT ? button("Thêm người ký", () => put((target) => target.signs.push({ title: "", note: "(Ký, ghi rõ họ tên)" })), { kind: "secondary", symbol: "plus" }) : null),
        ];
    }
  }

  function signer(sign, order, block, place, put, wrong) {
    const box = (key) => id("khoi", place, "signs", order, key);
    const typed = (key) => (text) => put((target) => (target.signs[order][key] = text), `signs-${order}-${key}`);
    const known = ["owner", ...entity.fields.filter((field) => field.type === "person" && !field.many && field.title).map((field) => field.name)];
    const people = [{ value: "", title: "Để trống, ghi tay" }, ...known.map((name) => ({ value: `{${name}}`, title: operands.find((item) => item.name === name)?.title ?? name }))];
    const own = people.some((person) => person.value === (sign.name ?? ""));
    return h(
      "li",
      { "data-key": box("") },
      h(
        "div",
        { class: "fields" },
        labeled(box("title"), "Chức danh", textInput(box("title"), shownText(sign.title, operands), typed("title"), { maxlength: "200", placeholder: "Ví dụ: NGƯỜI ĐỀ NGHỊ", onblur: refresh }), { needed: true, problem: wrong("signs", order, "title") }),
        labeled(box("note"), "Dòng chữ dưới chức danh", textInput(box("note"), sign.note, typed("note"), { maxlength: "200", onblur: refresh }), { problem: wrong("signs", order, "note") }),
        labeled(box("name"), "Họ tên", selectInput(box("name"), sign.name ?? "", own ? people : [...people, { value: sign.name, title: shownText(sign.name, operands) }], typed("name")), { problem: wrong("signs", order, "name") }),
      ),
      small("close", `Bỏ người ký ${order + 1}`, () => put((target) => target.signs.splice(order, 1)), block.signs.length === 1),
    );
  }

  function blockItem(block, place) {
    const { title } = kindOfBlock(block.kind);
    const wrong = problem("blocks", place) ?? problem("blocks", place, "kind");
    return h(
      "li",
      { class: "doing", "data-key": id("khoi", place) },
      h(
        "div",
        { class: "doing-head" },
        h("strong", {}, title),
        h("button", { type: "button", class: "icon-button small", "aria-label": `Chuyển ${title} lên`, disabled: place === 0, onclick: () => change((target) => moved(target.blocks, place, place - 1)) }, icon("up")),
        h("button", { type: "button", class: "icon-button small", "aria-label": `Bỏ ${title}`, disabled: print.blocks.length === 1, onclick: () => change((target) => target.blocks.splice(place, 1)) }, icon("trash")),
      ),
      h("div", { class: "fields" }, blockInputs(block, place)),
      wrong ? h("p", { class: "field-problem" }, wrong) : null,
    );
  }

  function details() {
    const offered = PRINT_KINDS.filter((option) => !option.fits || option.fits(editor.manifest, entity));
    return h(
      "div",
      { class: "field-editor" },
      h(
        "div",
        { class: "fields" },
        labeled(id("ten"), "Tên mẫu in", textInput(id("ten"), print.title, (typed) => change((target, owner) => retitlePrint(owner, published, target, typed), "ten"), { maxlength: "100", placeholder: "Ví dụ: Phiếu xử lý", onblur: refresh }), { needed: true, problem: problem("title") ?? problem("name") }),
        labeled(id("kho"), "Khổ giấy", selectInput(id("kho"), print.paper ?? "portrait", PAPERS, (paper) => change((target) => (paper === "portrait" ? delete target.paper : (target.paper = paper))))),
        whereInput({ id: id("khi"), title: "Chỉ in được dòng", none: "Mọi dòng.", where: print.when, entity, kinds, change: (edit, key) => change((target) => edit((target.when ??= [])), key), under: (part, place) => under(part === "where" ? "when" : part, place), refresh }),
      ),
      h("h4", { class: "doing-title" }, "Nội dung, từ trên xuống"),
      h("ol", { class: "doings" }, print.blocks.map(blockItem)),
      print.blocks.length < PRINT_BLOCK_LIMIT ? typeChoices("Thêm phần:", offered, (kind) => change((target, owner, manifest) => target.blocks.push(firstPrintBlock(manifest, owner, kind)))) : null,
      h(
        "div",
        { class: "actions" },
        button("Xem thử mẫu in", () => visit({ table: entity.name, print: print.name }), { kind: "secondary" }),
        button("Xóa mẫu in", () => {
          editor.openedStep = null;
          change((target, owner) => dropPrint(owner, target));
        }, { kind: "danger-line", symbol: "trash" }),
      ),
    );
  }

  const shown = (text) => shownText(text, operands);
  const sentence = print.blocks.map((block) => [kindOfBlock(block.kind).title, printBlockText(block, shown)].filter(Boolean).join(": ")).slice(0, 3).join(". ");
  return openedRow({ key: `prints-${index}`, opened, title: print.title || "Mẫu in chưa có tên", sentence: `${sentence}${print.blocks.length > 3 ? `. Và ${print.blocks.length - 3} phần khác` : ""}.`, tags: print.when?.length ? ["Có điều kiện"] : [], wrong: Boolean(under()), toggle, details });
}
