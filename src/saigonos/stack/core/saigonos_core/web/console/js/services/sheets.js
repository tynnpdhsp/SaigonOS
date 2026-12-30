// SPDX-License-Identifier: Apache-2.0
import { api, call } from "../../../shared/js/services/api.js";
import { BASE } from "../../../shared/js/utils/site.js";
import { startingRows } from "../model/startrows.js";
import { modelOf } from "./drafts.js";

const LARGEST = 1024 * 1024;
const TOO_LARGE = "File có quá nhiều dữ liệu. Hãy chia thành nhiều phần nhỏ hơn.";

const pathOf = (draft, name) => `drafts/${draft}/files/${name}`;

async function gzipped(value) {
  const stream = new Blob([JSON.stringify(value)]).stream().pipeThrough(new CompressionStream("gzip"));
  const content = new Blob([await new Response(stream).arrayBuffer()]);
  if (content.size > LARGEST) {
    throw new Error(TOO_LARGE);
  }
  return content;
}

const keep = async (draft, name, value) => call(`${BASE}api/${pathOf(draft, name)}`, { method: "PUT", content: await gzipped(value) });

export async function keepSheet(draft, rows) {
  const id = `${Date.now().toString(36)}-${crypto.getRandomValues(new Uint32Array(1))[0].toString(36)}`;
  await keep(draft, `sheet/${id}`, rows.map(({ line, cells }) => [line, cells]));
  return id;
}

export async function rowsFromSheets(editor, signal, most = Infinity) {
  const sources = editor.manifest.entities.filter((entity) => entity.rows_from && !editor.published.entity(entity.name));
  if (sources.length === 0) {
    return [];
  }
  const { entities } = await modelOf(editor.id, signal);
  return Promise.all(
    sources.map(async ({ name, title, rows_from: from }) => {
      const sheet = await api(pathOf(editor.id, `sheet/${from.sheet}`), { signal });
      return { name, title, ...startingRows(entities.find((entity) => entity.name === name), from.columns, sheet.slice(0, most)) };
    }),
  );
}

export async function keepRows(editor, found) {
  await Promise.all(found.map(({ name, rows }) => keep(editor.id, `data/${name}`, rows)));
}
