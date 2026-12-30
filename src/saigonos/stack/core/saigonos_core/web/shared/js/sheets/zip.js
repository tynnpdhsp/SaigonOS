// SPDX-License-Identifier: Apache-2.0
const LOCAL = 0x04034b50;
const CENTRAL = 0x02014b50;
const END = 0x06054b50;
const END_SIZE = 22;
const LONGEST_COMMENT = 65_535;
const DEFLATED = 8;
const UTF8 = 0x0800;
const DAY_1980 = 0x0021;
const LARGEST = 100 * 1024 * 1024;

export class SheetError extends Error {}

const TABLE = Uint32Array.from({ length: 256 }, (_, index) => {
  let value = index;
  for (let bit = 0; bit < 8; bit += 1) {
    value = value & 1 ? (value >>> 1) ^ 0xedb88320 : value >>> 1;
  }
  return value >>> 0;
});

function checksum(bytes) {
  let value = 0xffffffff;
  for (const byte of bytes) {
    value = TABLE[(value ^ byte) & 0xff] ^ (value >>> 8);
  }
  return (value ^ 0xffffffff) >>> 0;
}

async function through(bytes, stream, most = Infinity) {
  const reader = new Blob([bytes]).stream().pipeThrough(stream).getReader();
  const parts = [];
  let size = 0;
  for (let part = await reader.read(); !part.done; part = await reader.read()) {
    parts.push(part.value);
    size += part.value.length;
    if (size > most) {
      await reader.cancel();
      throw new SheetError("File quá lớn sau khi giải nén.");
    }
  }
  return new Uint8Array(await new Blob(parts).arrayBuffer());
}

export async function unzip(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let at = bytes.length - END_SIZE;
  while (at >= 0 && at >= bytes.length - END_SIZE - LONGEST_COMMENT && view.getUint32(at, true) !== END) {
    at -= 1;
  }
  if (at < 0 || view.getUint32(at, true) !== END) {
    throw new SheetError("File không đúng định dạng Excel.");
  }
  const count = view.getUint16(at + 10, true);
  let place = view.getUint32(at + 16, true);
  const found = new Map();
  for (let index = 0; index < count && view.getUint32(place, true) === CENTRAL; index += 1) {
    const [method, size] = [view.getUint16(place + 10, true), view.getUint32(place + 20, true)];
    const [name, extra, comment] = [28, 30, 32].map((offset) => view.getUint16(place + offset, true));
    const start = view.getUint32(place + 42, true);
    found.set(new TextDecoder().decode(bytes.subarray(place + 46, place + 46 + name)), { method, size, start });
    place += 46 + name + extra + comment;
  }
  return async (name) => {
    const entry = found.get(name);
    if (!entry || view.getUint32(entry.start, true) !== LOCAL) {
      return null;
    }
    const data = entry.start + 30 + view.getUint16(entry.start + 26, true) + view.getUint16(entry.start + 28, true);
    const packed = bytes.subarray(data, data + entry.size);
    const plain = entry.method === DEFLATED ? await through(packed, new DecompressionStream("deflate-raw"), LARGEST) : packed;
    return new TextDecoder().decode(plain);
  };
}

function header(signature, fields) {
  const view = new DataView(new ArrayBuffer(4 + fields.reduce((sum, [size]) => sum + size, 0)));
  view.setUint32(0, signature, true);
  let at = 4;
  for (const [size, value] of fields) {
    view[size === 2 ? "setUint16" : "setUint32"](at, value, true);
    at += size;
  }
  return new Uint8Array(view.buffer);
}

export async function zip(files) {
  const parts = [];
  const central = [];
  let offset = 0;
  for (const [name, text] of Object.entries(files)) {
    const [title, plain] = [name, text].map((item) => new TextEncoder().encode(item));
    const packed = await through(plain, new CompressionStream("deflate-raw"));
    const common = [[2, 20], [2, UTF8], [2, DEFLATED], [2, 0], [2, DAY_1980], [4, checksum(plain)], [4, packed.length], [4, plain.length], [2, title.length], [2, 0]];
    parts.push(header(LOCAL, common), title, packed);
    central.push(header(CENTRAL, [[2, 20], ...common, [2, 0], [2, 0], [2, 0], [4, 0], [4, offset]]), title);
    offset += 30 + title.length + packed.length;
  }
  const size = central.reduce((sum, part) => sum + part.length, 0);
  const count = Object.keys(files).length;
  return new Blob([...parts, ...central, header(END, [[2, 0], [2, 0], [2, count], [2, count], [4, size], [4, offset], [2, 0]])]);
}
