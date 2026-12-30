// SPDX-License-Identifier: Apache-2.0
import { go, open } from "../../../shared/js/app/router.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { drawAccount } from "../../../shared/js/layout/account.js";
import { countInMenu, drawFrame, drawMenu } from "../../../shared/js/layout/frame.js";
import { call } from "../../../shared/js/services/api.js";
import { login, logout, signIn } from "../../../shared/js/services/auth.js";
import { BASE } from "../../../shared/js/utils/site.js";
import { drawBell } from "../components/bell.js";
import { telegramDialog } from "../components/telegram.js";
import { countWaiting } from "../pages/waiting.js";
import { follow } from "../services/live.js";
import { Model } from "../utils/model.js";
import { routesOf, WAITING } from "./routes.js";

const NO_RIGHTS = "Tài khoản này chưa được cấp quyền dùng ứng dụng. Hãy liên hệ quản trị viên.";
const main = document.getElementById("main");

async function start() {
  drawFrame();
  let model;
  try {
    const claims = await signIn();
    model = new Model(await call(`${BASE}model.json`), claims);
    const more = model.tells ? [{ icon: "bell", label: "Thông báo qua Telegram", open: telegramDialog }] : [];
    drawAccount(claims, claims.preferred_username ?? "", logout, more);
  } catch (error) {
    main.replaceChildren(notice("error", error.message), button("Đăng nhập lại", login));
    return;
  }
  const { items, find, home } = routesOf(model);
  if (items.length === 0) {
    main.replaceChildren(notice("warning", NO_RIGHTS), button("Đăng xuất", logout, { kind: "secondary" }));
    return;
  }
  const count = () => model.flows().length > 0 && countWaiting(model).then((total) => countInMenu(WAITING, total));
  if (model.tells) {
    const refresh = drawBell(go);
    follow(() => {
      refresh();
      count();
    });
  }
  await open({
    name: model.title,
    home: home ?? items[0].path,
    find,
    menu(current) {
      drawMenu(null, items, current);
      count();
    },
  });
}

start();
