// SPDX-License-Identifier: Apache-2.0
const ACTIONS = { install: "Cài đặt", remove: "Gỡ", check: "Lập kế hoạch", rotate: "Đổi mật khẩu" };
const STATES = {
  waiting: ["Đang chờ", "gold"],
  running: ["Đang thực hiện", "blue"],
  done: ["Thành công", "green"],
  failed: ["Không thành công", "red"],
};

export const actionOf = (job) => ACTIONS[job.action];
export const stateOf = (job) => STATES[job.status];
export const finished = (job) => job.status === "done" || job.status === "failed";
