// SPDX-License-Identifier: Apache-2.0
import { api, blobAt, download } from "../../../shared/js/services/api.js";
import { BASE } from "../../../shared/js/utils/site.js";
import { Editor } from "../model/editor.js";

const NEARBY = 1000;
let current = null;
let leftAt = 0;

export const listDrafts = (signal) => api("drafts", { signal });
export const listTemplates = (signal) => api("templates", { signal });
export const listVersions = (app, signal) => api(`apps/${app}/versions`, { signal });
export const modelOf = (id, signal) => api(`drafts/${id}/model`, { signal });
export const dropDraft = (id) => api(`drafts/${id}`, { method: "DELETE" });
export const packDraft = async (id) => (await api(`drafts/${id}/package`, { method: "POST" })).id;

export const exportApp = (app) => download(`${BASE}api/apps/${app}/package`);
export const exportDraft = (id) => download(`${BASE}api/drafts/${id}/package`);

export const logoOf = (id, name, signal) => blobAt(`${BASE}api/drafts/${id}/logo/${name}`, { signal });
export const keepLogo = async (id, content) => (await api(`drafts/${id}/logo`, { method: "PUT", content })).logo;

const save = (id, change) => api(`drafts/${id}`, { method: "PUT", json: change });

export async function startDraft(wanted) {
  return (await api("drafts", { method: "POST", json: wanted })).id;
}

export async function renameDraft(id, name) {
  await api(`drafts/${id}/name`, { method: "POST", json: { name } });
  current = null;
}

export function forget() {
  current = null;
}

export async function editorOf(id, signal) {
  const kept = current?.id === Number(id) && (current.state !== "saved" || Date.now() - leftAt < NEARBY);
  if (!kept) {
    current = new Editor(await api(`drafts/${id}`, { signal }), save);
  }
  const editor = current;
  signal.addEventListener("abort", () => {
    leftAt = Date.now();
    if (editor.state === "waiting") {
      editor.flush();
    }
  });
  return editor;
}

window.addEventListener("beforeunload", (event) => {
  if (current && (current.state === "waiting" || current.state === "saving")) {
    current.flush();
    event.preventDefault();
  }
});
