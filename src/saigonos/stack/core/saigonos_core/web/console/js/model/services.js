// SPDX-License-Identifier: Apache-2.0
import { freeName, slug } from "../../../shared/js/utils/names.js";
import { typeOf } from "./types.js";

export const AI_PATH = "/chat/completions";
export const AI_ANSWER = "choices.0.message.content";
export const AI_ADDRESS = "https://openrouter.ai/api/v1";
export const METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"];
export const SERVICE_LIMIT = 10;
export const RESULT_LIMIT = 10;
const PLACE = /\{[a-z_][a-z0-9_.]*\}/g;
const RECEIVING = new Set(["text", "long_text", "integer", "number", "boolean", "date", "datetime", "choice"]);

const servicesOf = (manifest) => manifest.services ?? [];
export const serviceOf = (manifest, name) => servicesOf(manifest).find((service) => service.name === name);
export const isAi = (service) => Boolean(service?.calls.some((call) => call.method === "POST" && call.path === AI_PATH));
export const hasBody = (method) => method !== "GET" && method !== "DELETE";
export const resultFields = (entity) => entity.fields.filter((field) => field.title && RECEIVING.has(typeOf(field)));
const globOf = (path) => (path ?? "").split("?")[0].replace(PLACE, "*");
const callsIn = (manifest) => manifest.entities.flatMap((entity) => (entity.automations ?? []).flatMap((item) => item.do.filter((doing) => doing.kind === "call")));

// Người dùng không phải khai lời gọi: danh sách calls tính từ các việc đang gọi service
export function tidyServices(manifest) {
  const used = callsIn(manifest);
  const kept = servicesOf(manifest).filter((service) => used.some((doing) => doing.service === service.name));
  for (const service of kept) {
    const pairs = used.filter((doing) => doing.service === service.name).map((doing) => [doing.method, globOf(doing.path)]);
    const calls = [...new Map(pairs.map(([method, path]) => [`${method} ${path}`, { method, path }])).values()];
    service.calls = calls.filter((call) => call.path.startsWith("/"));
  }
  if (kept.length > 0) {
    manifest.services = kept;
  } else {
    delete manifest.services;
  }
}

const keyOf = (app, name) => `${app}_${name}_key`.replaceAll("-", "_").toUpperCase();

export function addService(manifest, { name, url, header, prefix }) {
  const fresh = freeName(slug(name, "-"), { length: 31, fallback: "service", mark: "-", taken: servicesOf(manifest).map((service) => service.name) });
  const service = { name: fresh, url, key: keyOf(manifest.name, fresh), header, ...(prefix ? { prefix } : {}), calls: [] };
  manifest.services = [...servicesOf(manifest), service];
  return service;
}

// Ưu tiên trường chữ không bắt buộc, để câu trả lời không đè lên nội dung người dùng nhập
export function answerField(entity, used = []) {
  const free = resultFields(entity).filter((field) => !field.required && !used.includes(field.name));
  return (free.find((field) => typeOf(field) === "long_text") ?? free.find((field) => typeOf(field) === "text") ?? free[0])?.name ?? "";
}

export function askAi(entity) {
  const answer = answerField(entity);
  return {
    method: "POST",
    path: AI_PATH,
    json: { model: "", messages: [{ role: "user", content: "" }] },
    results: answer ? [{ field: answer, path: AI_ANSWER }] : [],
  };
}

export function useService(manifest, entity, doing, service) {
  const ai = isAi(service) || service.ai;
  for (const key of ["method", "path", "json", "results"]) {
    delete doing[key];
  }
  Object.assign(doing, { service: service.name }, ai ? askAi(entity) : { method: "GET", path: "/" });
  delete service.ai;
  tidyServices(manifest);
}

export function setMethod(doing, method) {
  doing.method = method;
  if (!hasBody(method)) {
    delete doing.json;
  }
}

export function readJson(text) {
  if (!text.trim()) {
    return { value: undefined };
  }
  try {
    const value = JSON.parse(text);
    return value !== null && typeof value === "object" ? { value } : { problem: "Nội dung phải là một đối tượng hoặc danh sách JSON." };
  } catch {
    return { problem: "Nội dung chưa đúng dạng JSON." };
  }
}

export function mapTexts(value, change) {
  if (typeof value === "string") {
    return change(value);
  }
  if (Array.isArray(value)) {
    return value.map((item) => mapTexts(item, change));
  }
  return value && typeof value === "object" ? Object.fromEntries(Object.entries(value).map(([key, item]) => [key, mapTexts(item, change)])) : value;
}

export function addressProblem(text) {
  let url;
  try {
    url = new URL(text);
  } catch {
    return "Hãy nhập địa chỉ bắt đầu bằng https://.";
  }
  if (!["https:", "http:"].includes(url.protocol)) {
    return "Địa chỉ bắt đầu bằng https:// hoặc http://.";
  }
  return url.search || url.hash || url.username ? "Địa chỉ không kèm dấu ?, dấu # hay tên đăng nhập." : null;
}

export const cleanAddress = (text) => text.trim().replace(/\/chat\/completions\/?$/, "").replace(/\/+$/, "");
