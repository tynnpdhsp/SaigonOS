// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { appPath, callText, channelState, historyRows, securityText } from "../../src/saigonos/stack/core/saigonos_core/web/console/js/model/keys.js";

const call = (status, outcome = "completed") => callText({ last_call_at: "2027-01-02T03:30:00Z", last_status: status, last_outcome: outcome });

test("đường dẫn của khóa gồm ứng dụng và tên khóa", () => {
  assert.equal(appPath({ app: "kpi", key: "KPI_AI_KEY" }), "apps/kpi/KPI_AI_KEY");
});

test("lần gọi gần nhất cho biết khóa có dùng được không", () => {
  assert.deepEqual(callText({ last_call_at: null }), { text: "Chưa gọi lần nào", ok: null });
  assert.equal(call(200).text, "Thành công");
  assert.deepEqual(call(502), { text: "Không gọi được hoặc khóa bị từ chối", ok: false });
  assert.equal(call(429).text, "Service trả về mã 429");
  assert.deepEqual(call(null, "failed"), { text: "Không có trả lời", ok: false });
  assert.equal(call(200, "disconnected").ok, false);
});

test("lịch sử chỉ cho dùng lại bản còn giá trị và không phải bản đang dùng", () => {
  const rows = historyRows([
    { version: 3, usable: true, current: true, action: "reuse", changed_name: "Trần Quản Trị" },
    { version: 2, usable: false, current: false, action: "set", changed_name: null },
    { version: 1, usable: true, current: false, action: null, changed_name: "Lệnh saigonos" },
  ]);

  assert.deepEqual(rows.map((row) => row.state), ["Đang dùng", "Đã xóa", null]);
  assert.deepEqual(rows.map((row) => row.reusable), [false, false, true]);
  assert.deepEqual(rows.map((row) => row.who), ["Trần Quản Trị", "Hệ thống", "Lệnh saigonos"]);
  assert.deepEqual(rows.map((row) => row.how), ["Dùng lại bản cũ", "Nhập trên console", "Không rõ"]);
});

test("trạng thái của kênh gửi phân biệt chưa cấu hình và cấu hình sai", () => {
  assert.equal(channelState({ ready: true, problem: null }).text, "Đang bật");
  assert.equal(channelState({ ready: false, problem: "thiếu mã nhóm" }).text, "Cấu hình sai");
  assert.equal(channelState({ ready: false, problem: null }).text, "Chưa cấu hình");
  assert.equal(securityText("tls"), "TLS, cổng 465");
});
