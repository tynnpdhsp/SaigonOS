// SPDX-License-Identifier: Apache-2.0
import { Model } from "../utils/model.js";
import { logOf } from "../utils/turns.js";
import { memorySource } from "./memory.js";

const SENDER = "Người gửi công khai";
const LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
const NO_RESULT = "Không tìm thấy kết quả của mã này. Hãy kiểm tra lại mã.";

const newCode = () => Array.from(crypto.getRandomValues(new Uint8Array(12)), (byte, at) => (at > 0 && at % 4 === 0 ? "-" : "") + LETTERS[byte % 32]).join("");
const read = (code) => code.toUpperCase().replace(/[-\s]/g, "").replace(/O/g, "0").replace(/[IL]/g, "1");

// Biểu mẫu công khai của phần xem thử, ghi vào cùng dữ liệu mẫu với các vai trò
export function memoryForm(data, form, tables, changed, crowd) {
  const model = new Model(data, { sub: null, preferred_username: SENDER, realm_access: { roles: [] } });
  const source = memorySource(model, tables, changed, crowd);
  const receipts = () => (logOf(tables).receipts ??= []);
  return {
    uploadFile: source.uploadFile,
    fileUrl: source.fileUrl,

    async send(_, values) {
      await source.createRow(model.entity(form.name), values);
      if (form.results.length === 0) {
        return null;
      }
      const code = newCode();
      receipts().push({ code: read(code), table: form.name, row: tables[form.name].at(-1).id });
      changed(tables);
      return code;
    },

    async result(code) {
      const kept = receipts().find((item) => item.table === form.name && item.code === read(code));
      const row = kept && tables[form.name].find((item) => item.id === kept.row);
      if (!row) {
        throw new Error(NO_RESULT);
      }
      return Object.fromEntries(["created_at", ...form.results.map((field) => field.name)].map((name) => [name, row[name] ?? null]));
    },
  };
}
