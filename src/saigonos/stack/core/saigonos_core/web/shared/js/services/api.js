// SPDX-License-Identifier: Apache-2.0
import { BASE } from "../utils/site.js";
import { accessToken, login } from "./auth.js";

const UNREACHABLE = "Không kết nối được tới máy chủ. Hãy kiểm tra mạng rồi thử lại.";
const BUSY = "Máy chủ đang bận hoặc chưa sẵn sàng. Hãy thử lại sau ít giây.";

export class ApiError extends Error {
  constructor(status, message, data = null) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

function parsed(text) {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

function messageOf(status, text, data) {
  const found = data?.detail ?? data?.message ?? data?.errorMessage ?? data?.error_msg;
  if (typeof found === "string") {
    return /[.!?]$/.test(found) ? found : `${found}.`;
  }
  if (status === 403 && text && text.length < 300 && !text.startsWith("<")) {
    return text;
  }
  if (status === 502 || status === 503 || status === 504) {
    return BUSY;
  }
  return `Máy chủ trả lời lỗi ${status}.`;
}

// Trang công khai gọi API với signed là false, vì người gửi không đăng nhập
async function reply(path, { method = "GET", json, content, headers = {}, signal, signed = true } = {}) {
  const sent = { ...headers, ...(signed ? { Authorization: `Bearer ${await accessToken()}` } : {}) };
  let body;
  if (json !== undefined) {
    sent["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (content !== undefined) {
    sent["Content-Type"] = "application/octet-stream";
    body = content;
  }
  let found;
  try {
    found = await fetch(path, { method, headers: sent, body, signal });
  } catch (error) {
    if (error.name === "AbortError") {
      throw error;
    }
    throw new ApiError(0, UNREACHABLE);
  }
  if (signed && found.status === 401) {
    await login();
  }
  if (!found.ok) {
    const text = await found.text();
    const data = parsed(text);
    throw new ApiError(found.status, messageOf(found.status, text, data), data);
  }
  return found;
}

export async function send(path, options) {
  const found = await reply(path, options);
  const text = await found.text();
  return { reply: found, data: text ? JSON.parse(text) : null };
}

export const blobAt = async (path, options) => (await reply(path, options)).blob();

export async function download(path) {
  const found = await reply(path);
  const [, name] = /filename="([^"]+)"/.exec(found.headers.get("Content-Disposition") ?? "") ?? [];
  const url = URL.createObjectURL(await found.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name ?? "";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const call = async (path, options) => (await send(path, options)).data;

export const api = (path, options) => call(`${BASE}api/${path}`, options);
