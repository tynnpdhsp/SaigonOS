// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { filePicker } from "../../../shared/js/components/filepicker.js";
import { size } from "../../../shared/js/utils/format.js";
import { fileUrl, uploadFile } from "../services/rows.js";

const KINDS = {
  pdf: "application/pdf",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  webp: "image/webp",
  txt: "text/plain",
  csv: "text/csv",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
};
const ACCEPTED = Object.keys(KINDS).map((name) => `.${name}`).join(",");
const NOT_ALLOWED = "Loại file này không dùng được. Hãy chọn PDF, ảnh, Word, Excel, CSV hoặc TXT.";
const MOST = 20;

export const isImage = ({ type }) => type.startsWith("image/");

function openFile(file, problem) {
  return async () => {
    problem.textContent = "";
    try {
      const link = h("a", { href: await fileUrl(file), download: file.name });
      link.click();
    } catch (error) {
      problem.textContent = error.message;
    }
  };
}

export function preview(file, kind = "thumb") {
  const image = h("img", { class: kind, alt: "", loading: "lazy" });
  fileUrl(file).then(
    (url) => (image.src = url),
    () => image.remove(),
  );
  return image;
}

function fileItem(file, remove = null) {
  const problem = h("span", { class: "field-problem", role: "alert" });
  return h(
    "li",
    { class: "file" },
    isImage(file) ? preview(file) : null,
    h("button", { type: "button", class: "text-button file-name", onclick: openFile(file, problem) }, file.name),
    h("span", { class: "muted" }, size(file.size)),
    remove ? h("button", { type: "button", class: "icon-button small", "aria-label": `Bỏ file ${file.name}`, onclick: remove }, icon("close")) : null,
    problem,
  );
}

export const fileList = (files) => h("ul", { class: "files" }, files.map((file) => fileItem(file)));

export function fileBox(field, id, value) {
  const most = field.many ? (field.most ?? MOST) : 1;
  let files = value ?? [];
  let sending = 0;
  const list = h("ul", { class: "files" });
  const problem = h("p", { class: "field-problem", role: "alert" });
  const { input, node: opener } = filePicker(id, "Chọn file", take, { accept: ACCEPTED, many: field.many });
  const waiting = h("p", { class: "muted", role: "status", hidden: true }, "Đang tải file lên…");
  const node = h("div", { class: "file-box" }, list, opener, waiting, problem);

  function draw() {
    list.replaceChildren(...files.map((file) => fileItem(file, () => drop(file))));
    opener.hidden = files.length + sending >= most;
    waiting.hidden = sending === 0;
  }

  function changed() {
    draw();
    node.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function drop(file) {
    files = files.filter((item) => item !== file);
    changed();
  }

  async function take(chosen) {
    const room = most - files.length - sending;
    const taken = chosen.slice(0, room);
    problem.textContent = chosen.length > room ? `Trường này nhận tối đa ${most} file nên chưa thêm ${chosen.length - room} file sau cùng.` : "";
    sending += taken.length;
    draw();
    for (const file of taken) {
      const type = KINDS[file.name.split(".").at(-1).toLowerCase()];
      try {
        if (!type) {
          throw new Error(NOT_ALLOWED);
        }
        files = [...files, await uploadFile({ name: file.name, type, size: file.size, content: file })];
      } catch (error) {
        problem.textContent = `${file.name}: ${error.message}`;
      } finally {
        sending -= 1;
        changed();
      }
    }
  }

  draw();
  return { input, node, busy: () => sending > 0, read: () => (files.length > 0 ? files : null) };
}
