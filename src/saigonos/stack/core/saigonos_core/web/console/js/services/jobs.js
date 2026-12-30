// SPDX-License-Identifier: Apache-2.0
import { finished } from "../utils/jobs.js";
import { api, ApiError } from "../../../shared/js/services/api.js";

const POLL = 1000;

function pause(signal) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, POLL);
    signal?.addEventListener("abort", () => {
      clearTimeout(timer);
      reject(new DOMException("Đã rời trang", "AbortError"));
    });
  });
}

export async function upload(file, onProgress, signal) {
  const { id, part_size } = await api("packages", { method: "POST", json: { name: file.name, size: file.size }, signal });
  for (let at = 0, part = 0; at < file.size; at += part_size, part += 1) {
    await api(`packages/${id}/parts/${part}`, { method: "PUT", content: file.slice(at, at + part_size), signal });
    onProgress(Math.min(1, (at + part_size) / file.size));
  }
  return id;
}

export async function request(job, signal) {
  return (await api("jobs", { method: "POST", json: job, signal })).id;
}

export async function follow(id, onChange, signal) {
  for (;;) {
    try {
      const job = await api(`jobs/${id}`, { signal });
      onChange(job);
      if (finished(job)) {
        return job;
      }
    } catch (error) {
      if (!(error instanceof ApiError) || (error.status !== 0 && error.status < 500)) {
        throw error;
      }
    }
    await pause(signal);
  }
}
