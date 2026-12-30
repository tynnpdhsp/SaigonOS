// SPDX-License-Identifier: Apache-2.0
import { ask, confirm } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { labeled } from "../../../shared/js/components/labeled.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel, tag } from "../../../shared/js/components/panel.js";
import { row, table } from "../../../shared/js/components/table.js";
import { dayIn, dayText } from "../../../shared/js/utils/days.js";
import { picker } from "../components/picker.js";
import { addDelegation, colleagues, delegationsOf, endDelegation } from "../services/rows.js";
import { today } from "../utils/moments.js";

const ABOUT = "Khi vắng mặt, bạn chọn người xử lý thay trong một khoảng ngày. Người đó thấy các việc đang chờ bạn và xử lý thay. Quá trình xử lý ghi rõ ai làm thay ai.";
const NONE = "Bạn chưa ủy quyền cho ai.";
const WRONG_DAY = "Hãy nhập ngày theo dạng 31/12/2026.";
const people = { open: true, find: (typed, signal) => colleagues(typed, signal), titleOf: (person) => person.full_name, noteOf: (person) => person.unit, nameOf: (person) => person.full_name };

const dayInput = (id, value) => h("input", { id, class: "input", type: "text", inputmode: "numeric", autocomplete: "off", placeholder: "ngày/tháng/năm", value });
const spanOf = (item) => `${dayText(item.from_day)} tới ${dayText(item.to_day)}`;
const stateOf = (item) => (item.active ? tag("Đang áp dụng", "green") : tag("Chưa tới ngày", "gray"));

function newDialog() {
  const receiver = picker(people, "nguoi-thay", null);
  const from = dayInput("tu-ngay", dayText(today()));
  const to = dayInput("den-ngay", "");
  const note = h("input", { id: "ghi-chu", class: "input", type: "text", maxlength: "500", autocomplete: "off" });
  return ask({
    title: "Ủy quyền xử lý",
    body: h(
      "div",
      { class: "fields" },
      labeled("nguoi-thay", "Người xử lý thay", receiver.node, { needed: true, wide: true }),
      labeled("tu-ngay", "Từ ngày", from, { needed: true }),
      labeled("den-ngay", "Tới hết ngày", to, { needed: true }),
      labeled("ghi-chu", "Ghi chú", note, { wide: true }),
    ),
    action: "Ủy quyền",
    async work(done) {
      const days = [from, to].map((input) => dayIn(input.value.trim()));
      if (receiver.read() === null) {
        return "Hãy chọn người xử lý thay.";
      }
      if (days.includes(null)) {
        return WRONG_DAY;
      }
      await addDelegation({ receiver: receiver.read(), from_day: days[0], to_day: days[1], note: note.value.trim() || null });
      done(receiver.linked().full_name);
      return null;
    },
  });
}

export async function delegationsPage({ signal, go }) {
  const found = await delegationsOf(signal);
  const given = found.filter((item) => item.given);
  const received = found.filter((item) => !item.given);
  const problem = h("div");

  async function add() {
    const made = await newDialog();
    if (made) {
      go("uy-quyen", `Đã ủy quyền cho ${made.value}.`);
    }
  }

  async function end(item) {
    if (await confirm({ title: `Kết thúc ủy quyền cho ${item.receiver_name}?`, text: "Người này không còn xử lý thay bạn kể từ bây giờ.", action: "Kết thúc", cancel: "Không" })) {
      await endDelegation(item.id).then(
        () => go("uy-quyen", `Đã kết thúc ủy quyền cho ${item.receiver_name}.`),
        (error) => problem.replaceChildren(notice("error", error.message)),
      );
    }
  }

  const mine = given.map((item) => row(item.receiver_name ?? "Không rõ", spanOf(item), stateOf(item), item.note ?? "", button("Kết thúc", () => end(item), { kind: "secondary" })));
  const others = received.map((item) => row(item.giver_name ?? "Không rõ", spanOf(item), stateOf(item), item.note ?? ""));
  return {
    title: "Ủy quyền xử lý",
    back: ["cho-xu-ly", "Chờ tôi xử lý"],
    tools: [button("Ủy quyền cho người khác", add, { symbol: "plus" })],
    content: [
      problem,
      panel("Bạn ủy quyền", [h("p", { class: "lead" }, ABOUT), table([["Người xử lý thay"], ["Khoảng ngày"], ["Tình trạng"], ["Ghi chú"], [""]], mine, NONE)]),
      others.length > 0 ? panel("Bạn được ủy quyền", table([["Người ủy quyền"], ["Khoảng ngày"], ["Tình trạng"], ["Ghi chú"]], others, NONE), { flush: true }) : null,
    ].filter(Boolean),
  };
}
