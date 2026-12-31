// SPDX-License-Identifier: Apache-2.0
import { ask } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { labeled } from "../../../shared/js/components/labeled.js";
import { explained } from "../../../shared/js/utils/errors.js";
import { act, colleagues, pass } from "../services/rows.js";
import { STATE } from "../utils/flow.js";
import { control } from "./fields.js";
import { picker } from "./picker.js";
import { chosenIn } from "./rowform.js";

const NOTE = "y-kien";
const RECEIVER = "nguoi-nhan";
const WRONG = "Có ô chưa đúng. Hãy xem lời nhắc dưới từng ô.";
const CHOOSE = "Hãy chọn người nhận.";
const BLIND = "Bạn không xem được giá trị đang có. Để trống thì giữ nguyên.";

function noteBox(needed) {
  const input = h("textarea", { id: NOTE, class: "input", rows: "3", maxlength: "2000", spellcheck: "false" });
  return { input, node: labeled(NOTE, "Ý kiến", input, { needed, wide: true, hint: needed ? null : "Không bắt buộc." }) };
}

// Ý kiến và các trường của hành động, hỏi một lần cho một hoặc nhiều dòng
function answerForm(entity, row, action) {
  const inputs = [...action.fields, ...action.optional].map((name) => {
    const found = entity.any(name);
    const seen = entity.sees(found);
    const field = { ...found, required: seen && action.fields.includes(name) };
    return control(entity, field, row?.[name] ?? null, { linked: row && seen ? chosenIn(entity, field, row) : null, prefix: "hanh-dong", note: seen ? null : BLIND });
  });
  const note = action.note === "none" ? null : noteBox(action.note === "required");
  const body = [inputs.length > 0 ? h("div", { class: "fields" }, inputs.map((input) => input.node)) : null, note?.node ?? null];

  function read() {
    const found = inputs.map((input) => [input, input.read()]);
    const wrong = found.find(([, { ok }]) => !ok);
    if (wrong) {
      wrong[0].focus();
      return null;
    }
    const given = found.filter(([{ field }, { value }]) => value !== null || entity.sees(field));
    const data = Object.fromEntries(given.map(([input, { value }]) => [input.field.name, value]));
    return { note: note?.input.value.trim() || null, data: inputs.length > 0 ? data : null };
  }
  return { body, inputs, read };
}

export function bulkActionDialog(entity, rows, action, work) {
  const form = answerForm(entity, null, action);
  return ask({
    title: `${action.title}: ${rows.length} dòng`,
    text: "Mỗi dòng được xử lý riêng. Dòng nào không được thì giữ nguyên.",
    body: form.body,
    action: action.title,
    danger: action.style === "danger",
    async work(done) {
      const answer = form.read();
      if (!answer) {
        return WRONG;
      }
      done(await work(answer));
      return null;
    },
  });
}

export function actionDialog(model, entity, row, action, person = null) {
  const { body, inputs, read } = answerForm(entity, row, action);

  async function work(done) {
    const answer = read();
    if (!answer) {
      return WRONG;
    }
    try {
      done(await act(entity, row, action.name, { ...answer, person }));
    } catch (error) {
      const { field, text } = explained(error, model, entity);
      const input = field && inputs.find((item) => item.field.name === field.name);
      input?.fail(text);
      return input ? WRONG : text;
    }
    return null;
  }

  return ask({
    title: `${action.title}: ${entity.mention(row)}`,
    body,
    action: action.title,
    danger: action.style === "danger",
    work,
  });
}

export function passDialog(entity, row) {
  const people = picker({ open: true, find: (typed, signal) => colleagues(typed, signal), titleOf: (person) => person.full_name, noteOf: (person) => person.unit, nameOf: (person) => person.full_name }, RECEIVER, null);
  const note = noteBox(false);
  return ask({
    title: `Chuyển người xử lý: ${entity.mention(row)}`,
    text: "Người nhận xử lý thay bạn ở bước này. Quá trình xử lý ghi rõ ai chuyển cho ai.",
    body: [labeled(RECEIVER, "Người nhận", people.node, { needed: true, wide: true }), note.node],
    action: "Chuyển",
    async work(done) {
      if (people.read() === null) {
        return CHOOSE;
      }
      await pass(entity, row, people.read(), note.input.value.trim() || null);
      done(people.linked().full_name);
      return null;
    },
  });
}

export function saidAfter(entity, action, { state, moved }) {
  return moved ? `Đã chọn ${action.title}. Trạng thái hiện tại là ${entity.flow.state(state)?.title ?? state}.` : `Đã ghi nhận ${action.title} của bạn. Còn chờ người khác cùng xử lý.`;
}

export const stateOf = (entity, row) => entity.flow?.state(row[STATE]) ?? null;
