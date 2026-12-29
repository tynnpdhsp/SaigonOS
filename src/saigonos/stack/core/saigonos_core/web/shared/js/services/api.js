// SPDX-License-Identifier: Apache-2.0
import { accessToken, login } from "./auth.js";

const UNREACHABLE = "Không kết nối được tới máy chủ. Hãy kiểm tra mạng rồi thử lại.";
const BUSY = "Máy chủ đang bận hoặc chưa sẵn sàng. Hãy thử lại sau ít giây.";

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function messageOf(status, text) {
  let data = null;
  try {
    data = JSON.parse(text);
  } catch {
    data = null;
  }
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

export async function call(path, { method = "GET", json, content, signal } = {}) {
  const headers = { Authorization: `Bearer ${await accessToken()}` };
  let body;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (content !== undefined) {
    headers["Content-Type"] = "application/octet-stream";
    body = content;
  }
  let reply;
  try {
    reply = await fetch(path, { method, headers, body, signal });
  } catch (error) {
    if (error.name === "AbortError") {
      throw error;
    }
    throw new ApiError(0, UNREACHABLE);
  }
  if (reply.status === 401) {
    await login();
  }
  const text = await reply.text();
  if (!reply.ok) {
    throw new ApiError(reply.status, messageOf(reply.status, text));
  }
  return text ? JSON.parse(text) : null;
}

export const api = (path, options) => call(`/console/api/${path}`, options);
