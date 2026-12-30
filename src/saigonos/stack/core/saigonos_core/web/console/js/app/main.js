// SPDX-License-Identifier: Apache-2.0
import { open } from "../../../shared/js/app/router.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { drawAccount } from "../../../shared/js/layout/account.js";
import { drawFrame, drawMenu } from "../../../shared/js/layout/frame.js";
import { login, logout, signIn } from "../../../shared/js/services/auth.js";
import { find, HOME, MENU } from "./routes.js";

const NEW_OTP = "Mã OTP của tài khoản vừa được thiết lập. Hãy đăng nhập lại bằng mật khẩu và mã OTP để dùng console.";
const main = document.getElementById("main");

async function start() {
  drawFrame();
  try {
    const claims = await signIn();
    drawAccount(claims, "Quản trị viên", logout);
    if (!claims.amr?.includes("otp")) {
      main.replaceChildren(notice("info", NEW_OTP), button("Đăng nhập lại", login));
      return;
    }
  } catch (error) {
    main.replaceChildren(notice("error", error.message), button("Đăng nhập lại", login));
    return;
  }
  await open({ name: "SaigonOS", home: HOME, find, menu: (current) => drawMenu("Quản trị", MENU, current) });
}

start();
