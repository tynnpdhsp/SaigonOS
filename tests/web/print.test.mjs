// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { DESCRIBED, WEB } from "./env.mjs";

const { inWords } = await import(`${WEB}model/js/utils/words.js`);
const { documentOf, filled } = await import(`${WEB}model/js/print/fill.js`);
const { documentXml, writeDocx } = await import(`${WEB}model/js/print/docx.js`);
const { unzip } = await import(`${WEB}shared/js/sheets/zip.js`);
const { tokens } = await import(`${WEB}shared/js/sheets/xml.js`);
const { Model } = await import(`${WEB}model/js/utils/model.js`);

test("numbers are read as Vietnamese is spoken", () => {
  const said = {
    0: "Không",
    5: "Năm",
    10: "Mười",
    15: "Mười lăm",
    21: "Hai mươi mốt",
    24: "Hai mươi tư",
    55: "Năm mươi lăm",
    101: "Một trăm linh một",
    110: "Một trăm mười",
    1000: "Một nghìn",
    1001: "Một nghìn không trăm linh một",
    1005000: "Một triệu không trăm linh năm nghìn",
    12345678: "Mười hai triệu ba trăm bốn mươi lăm nghìn sáu trăm bảy mươi tám",
    1000000000: "Một tỷ",
    2000000015: "Hai tỷ không trăm mười lăm",
    1500000000000: "Một nghìn năm trăm tỷ",
  };
  assert.deepEqual(Object.fromEntries(Object.keys(said).map((value) => [value, inWords(Number(value))])), said);
  assert.equal(inWords(2.5, "ngày"), "Hai phẩy năm ngày");
  assert.equal(inWords(-3), "Âm ba");
  assert.equal(inWords(12, "%"), "Mười hai phần trăm");
  assert.equal(inWords(1250000, "đồng"), "Một triệu hai trăm năm mươi nghìn đồng");
});

const model = new Model(DESCRIBED.records, { sub: "ha", realm_access: { roles: ["so-ho-so.van-thu"] } });
const entity = model.entity("ho_so");
const ROW = {
  id: 7,
  ten: 'Đơn "A" & <B>',
  loai: "don",
  nhan: ["gap", "mat"],
  so_tien: 1200000,
  han: "2027-01-05",
  den_luc: "2026-12-30T08:30:00+07:00",
  xong: true,
  nguoi: "dat",
  nguoi_name: "Lê Quốc Đạt",
  noi: 1,
  noiRow: { id: 1, ten: "Sở Nội vụ" },
  owner: "ha",
  owner_name: "Phạm Thu Hà",
  owner_unit: "Văn phòng",
};

test("each place takes the value of the row as people read it", () => {
  const read = (text) => filled(model, entity, ROW, text).replaceAll("\u00a0", " ");
  assert.equal(read("{loai}, {nhan}, {han}, {den_luc}, {xong}"), "Đơn, Gấp, Mật, 05/01/2027, 08:30 30/12/2026, Có");
  assert.equal(read("{nguoi} và {owner} ({owner_unit}), gửi {noi.ten}, số {id}"), "Lê Quốc Đạt và Phạm Thu Hà (Văn phòng), gửi Sở Nội vụ, số 7");
  assert.equal(read("{so_tien} ({so_tien:chu})"), "1.200.000 đồng (Một triệu hai trăm nghìn đồng)");
  assert.equal(read("ngày {den_luc:ngay}"), "ngày 30/12/2026");
  assert.equal(filled(model, entity, { ...ROW, noi: null, noiRow: null, so_tien: null }, "{noi.ten} {so_tien:chu}"), "………… …………");
});

const block = (kind, more) => ({ kind, receivers: [], signs: [], columns: [], ...more });
const PRINT = {
  title: "Phiếu",
  paper: "portrait",
  blocks: [
    block("head", { over: "UBND tỉnh X", agency: "Sở Nội vụ", number: "Số: {id}", place: "Hà Nội", date: "han" }),
    block("title", { text: "PHIẾU TRÌNH", sub: "Về {ten}" }),
    block("text", { text: "Dòng một\nDòng hai", bold: true }),
    block("steps", {}),
    block("signs", { receivers: ["Như trên;", "Lưu: VT."], signs: [{ title: "NGƯỜI LẬP", name: "{owner}" }] }),
  ],
};
const STEPS = [{ at: "2026-12-30T08:30:00+07:00", actor: null, on_behalf: null, title: "Tự nhắc", to_title: null, note: null }];

test("the document has the official date, the steps and the signers", () => {
  const { blocks } = documentOf(model, entity, ROW, PRINT, { lines: {}, steps: STEPS });
  assert.equal(blocks[0].date, "Hà Nội, ngày 05 tháng 01 năm 2027");
  assert.deepEqual([blocks[1].sub, blocks[2].lines], ['Về Đơn "A" & <B>', ["Dòng một", "Dòng hai"]]);
  assert.deepEqual(blocks[3].rows, [["08:30 30/12/2026", "Hệ thống", "Tự nhắc", ""]]);
  assert.deepEqual(blocks[4].signs, [{ title: "NGƯỜI LẬP", note: "", name: "Phạm Thu Hà" }]);
  const plain = documentOf(model, entity, ROW, { ...PRINT, blocks: [block("head", {})] }, { lines: {}, steps: [] });
  assert.deepEqual([plain.blocks[0].agency, plain.blocks[0].date], ["", ""]);
});

function balanced(xml) {
  const open = [];
  for (const { open: start, close } of tokens(xml)) {
    if (start) {
      open.push(start);
    } else if (close) {
      assert.equal(open.pop(), close);
    }
  }
  return open.length === 0;
}

test("the Word file is a well formed package with every text escaped", async () => {
  const content = documentOf(model, entity, ROW, PRINT, { lines: {}, steps: STEPS });
  const xml = documentXml(content);
  assert.ok(balanced(xml));
  assert.ok(xml.includes("Về Đơn &quot;A&quot; &amp; &lt;B&gt;"));
  assert.ok(xml.includes('<w:pgSz w:w="11906" w:h="16838"/>'));
  assert.ok(documentXml({ ...content, landscape: true }).includes('<w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>'));
  const file = await writeDocx(content);
  const read = await unzip(new Uint8Array(await file.arrayBuffer()));
  assert.equal(await read("word/document.xml"), xml);
  for (const name of ["[Content_Types].xml", "_rels/.rels", "word/_rels/document.xml.rels", "word/styles.xml"]) {
    assert.ok(balanced(await read(name)), name);
  }
});
