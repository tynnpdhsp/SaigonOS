// SPDX-License-Identifier: Apache-2.0
import { ApiError, call } from "../../../shared/js/services/api.js";
import { size } from "../../../shared/js/utils/format.js";
import { attached, MOST_FILES } from "../utils/attached.js";
import { solve } from "../utils/puzzle.js";

const LARGEST = 10 * 1024 * 1024;
const OLD = 110 * 60 * 1000;
const RENEWED = new Set([403, 410]);
const OPEN = { signed: false };

// Dữ liệu của trang công khai. File nằm trong trình duyệt cho tới lúc gửi, mỗi vé dùng cho một lần gửi
export function publicSource(app, table) {
  const place = `/core/public/${app}/${table}`;
  const files = new Map();
  let pass = null;

  async function open() {
    const form = await call(place, OPEN);
    pass = { ticket: form.ticket, answer: solve(form.ticket, form.bits), at: Date.now() };
    return form;
  }

  // Vé chỉ nhận đủ số file của một lần gửi, nên người gửi đổi file sau khi bị báo lỗi thì cần vé mới
  const full = (chosen) => new Set([...chosen, ...[...files.keys()].filter((id) => files.get(id).ticket === pass.ticket)]).size > MOST_FILES;

  async function ready(chosen) {
    if (!pass || Date.now() - pass.at > OLD || full(chosen)) {
      await open();
    }
    return { ticket: pass.ticket, answer: await pass.answer };
  }

  async function put(file, { ticket, answer }) {
    const kept = files.get(file.id);
    if (kept.ticket !== ticket) {
      const query = new URLSearchParams({ name: file.name, type: file.type });
      const headers = { "X-SaigonOS-Ticket": ticket, "X-SaigonOS-Answer": answer };
      const { id } = await call(`${place}/files?${query}`, { ...OPEN, method: "PUT", content: kept.content, headers });
      Object.assign(kept, { ticket, sent: id });
    }
    return { id: kept.sent };
  }

  async function sendOnce(entity, values, told) {
    const chosen = entity.fields.filter((field) => field.type === "file" && values[field.name]);
    const ids = attached(entity, values).map((file) => file.id);
    const now = await ready(ids);
    const data = { ...values };
    let done = 0;
    for (const field of chosen) {
      data[field.name] = [];
      for (const file of values[field.name]) {
        done += 1;
        told(`Đang gửi file ${done} trong ${ids.length}…`);
        data[field.name].push(await put(file, now));
      }
    }
    told("Đang gửi…");
    const { code } = await call(place, { ...OPEN, method: "POST", json: { ...now, data } });
    pass = null;
    return code;
  }

  return {
    open,

    async uploadFile({ name, type, size: length, content }) {
      if (length > LARGEST) {
        throw new Error(`File vượt quá ${size(LARGEST)}.`);
      }
      const id = String(files.size + 1);
      files.set(id, { content, url: URL.createObjectURL(content) });
      return { id, name, type, size: length };
    },

    fileUrl: async ({ id }) => files.get(id).url,

    // Vé hết hạn lúc trang mở lâu thì xin vé mới rồi gửi lại một lần
    async send(entity, values, told) {
      try {
        return await sendOnce(entity, values, told);
      } catch (error) {
        if (!(error instanceof ApiError) || !RENEWED.has(error.status)) {
          throw error;
        }
        pass = null;
        return sendOnce(entity, values, told);
      }
    },

    result: (code) => call(`${place}/result`, { ...OPEN, method: "POST", json: { code } }),
  };
}
