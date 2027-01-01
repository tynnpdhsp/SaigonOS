// SPDX-License-Identifier: Apache-2.0
import { appPage } from "../pages/app.js";
import { appsPage } from "../pages/apps.js";
import { draftPage } from "../pages/draft.js";
import { installPage } from "../pages/install.js";
import { jobPage } from "../pages/job.js";
import { keysPage } from "../pages/keys.js";
import { newPage } from "../pages/new.js";
import { newUserPage } from "../pages/newuser.js";
import { runsPage } from "../pages/runs.js";
import { systemPage } from "../pages/system.js";
import { userPage } from "../pages/user.js";
import { usersPage } from "../pages/users.js";

export const HOME = "ung-dung";
export const MENU = [
  { path: "ung-dung", label: "Ứng dụng", icon: "apps" },
  { path: "nguoi-dung", label: "Người dùng", icon: "users" },
  { path: "khoa", label: "Khóa và mật khẩu", icon: "key" },
  { path: "he-thong", label: "Hệ thống", icon: "system" },
];
const ROUTES = [
  { pattern: /^ung-dung$/, menu: "ung-dung", page: appsPage },
  { pattern: /^ung-dung\/([a-z0-9-]+)$/, menu: "ung-dung", page: appPage },
  { pattern: /^ung-dung\/([a-z0-9-]+)\/nhat-ky$/, menu: "ung-dung", page: runsPage },
  { pattern: /^cai-dat$/, menu: "ung-dung", page: installPage },
  { pattern: /^tao-ung-dung$/, menu: "ung-dung", page: newPage },
  { pattern: /^ban-nhap\/([0-9]+)(?:\/(thong-tin|du-lieu|vai-tro|quy-trinh|tu-dong|man-hinh|mau-in|xem-thu|phat-hanh))?$/, menu: "ung-dung", page: draftPage },
  { pattern: /^yeu-cau\/([0-9]+)$/, menu: "ung-dung", page: jobPage },
  { pattern: /^nguoi-dung$/, menu: "nguoi-dung", page: usersPage },
  { pattern: /^nguoi-dung\/tao$/, menu: "nguoi-dung", page: newUserPage },
  { pattern: /^nguoi-dung\/([A-Za-z0-9-]+)$/, menu: "nguoi-dung", page: userPage },
  { pattern: /^khoa$/, menu: "khoa", page: keysPage },
  { pattern: /^khoa\/([0-9]+)$/, menu: "khoa", page: jobPage },
  { pattern: /^he-thong$/, menu: "he-thong", page: systemPage },
];

export function find(path) {
  for (const route of ROUTES) {
    const match = route.pattern.exec(path);
    if (match) {
      return { ...route, params: match.slice(1) };
    }
  }
  return null;
}
