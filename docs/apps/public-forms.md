<!-- SPDX-License-Identifier: Apache-2.0 -->
# Biểu mẫu công khai

Biểu mẫu công khai nhận dữ liệu từ người chưa đăng nhập, ví dụ người dân gửi phản ánh hoặc phụ huynh đăng ký một buổi học. Người gửi chỉ thêm được dòng mới, chỉ điền được các trường đã chọn và không đọc được dữ liệu nào khác. Sau khi gửi, họ nhận một mã để tra cứu kết quả.

Mục `public` của [thực thể](entities.md) mở biểu mẫu. Quản trị viên cũng mở được biểu mẫu khi [tạo ứng dụng trên console](../admin/app-builder.md#biểu-mẫu-công-khai). Ví dụ sau thuộc thực thể `phan_anh` của ứng dụng `phan-anh`:

```json
"public": {
  "title": "Gửi phản ánh",
  "intro": "Mỗi phản ánh nên nói về một việc và ghi rõ địa điểm.",
  "fields": ["noi_dung", "linh_vuc", "hinh_anh", "ho_ten", "dien_thoai"],
  "thanks": "Cảm ơn bạn đã gửi phản ánh.",
  "results": ["state", "tra_loi"],
  "limit": 10
}
```

| Trường | Bắt buộc | Ý nghĩa |
|---|---|---|
| `title` | Có | Tên hiện ở đầu trang |
| `intro` | Không | Đoạn hướng dẫn dưới tên biểu mẫu, dài tối đa 1000 ký tự |
| `fields` | Có | Các trường người gửi điền, theo thứ tự trên biểu mẫu |
| `thanks` | Không | Câu hiện ra khi đã gửi xong |
| `results` | Không | Các trường xem được bằng mã tra cứu. Bỏ trống thì biểu mẫu không cấp mã |
| `limit` | Không | Số lần gửi tối đa trong 10 phút từ một địa chỉ mạng, từ 1 đến 1000. Mặc định là 10 |

![Trang gửi phản ánh](../assets/entities/public-form.png)

Khi lõi sinh giao diện của ứng dụng, trang gửi nằm ở `/apps/<ứng dụng>/gui/<thực thể>`, trang tra cứu nằm ở `/apps/<ứng dụng>/gui/<thực thể>/tra-cuu`. Ứng dụng có thư mục `ui` riêng dùng [API](#api) để tự làm hai trang này.

## Trường dùng được

- Biểu mẫu không nhận trường `reference` và `person`, vì hai kiểu này làm lộ danh sách của ứng dụng. Trường do hệ thống tính và trường có `editors` cũng không dùng được.
- Trường bắt buộc phải có trong biểu mẫu hoặc có `default`. Trường hiện theo điều kiện cần có cả trường được xét trong biểu mẫu.
- Trường có [`viewers`](entities.md#trường-chỉ-một-số-role-được-xem) dùng được, ví dụ số điện thoại chỉ cán bộ tiếp nhận xem được.
- Trang tra cứu hiện được mọi kiểu trừ `reference`, `person` và `file`, cùng các cột `state`, `state_at`, `due_at`, `created_at` và `updated_at`. Trường có `viewers` không hiện ở trang này.

Mọi [quy tắc](entity-logic.md#quy-tắc) của bảng áp dụng cho dữ liệu gửi từ biểu mẫu. Người gửi được báo khi một giá trị không được trùng đã có trong bảng.

## Xử lý dữ liệu nhận được

Dòng gửi từ biểu mẫu có `owner` trống và `owner_name` là Người gửi công khai. Vì không có người tạo, quyền giới hạn theo `own` và `unit` không áp dụng cho các dòng này. Ít nhất một role phải xem được mọi dòng, hoặc được xử lý dòng trong [quy trình](entity-workflow.md).

Khi thực thể có quy trình, dòng bắt đầu ở trạng thái đầu tiên và người xử lý nhận thông báo. Khi không có quy trình, dùng [việc tự động](automations.md) lúc thêm dòng để báo cho cán bộ.

## Chống gửi dồn dập

- Mỗi lần mở trang nhận một vé có hạn 2 giờ, dùng cho một lần gửi. Gửi lại cùng một vé không thêm dòng nữa và nhận lại đúng mã tra cứu cũ, nên mất mạng lúc đang gửi không tạo ra hai dòng.
- Trình duyệt phải tìm đáp số của một phép tính nhỏ trước khi gửi. Phép tính chạy trong lúc người gửi điền biểu mẫu và làm chậm chương trình gửi hàng loạt.
- Mỗi địa chỉ mạng gửi được tối đa `limit` lần trong 10 phút và gấp 10 lần số đó trong một ngày. Quá giới hạn thì lời gọi nhận mã 429. Cơ quan, trường học thường có nhiều người dùng chung một địa chỉ, nên đặt `limit` cao hơn cho những nơi này.
- Mỗi lần gửi đính kèm tối đa 5 file, mỗi file tối đa 10 MB. File được [quét mã độc](../admin/malware-scan.md) và chỉ người xem được dòng mới tải về được. File đã tải lên mà không gửi biểu mẫu bị xóa sau 3 giờ.

Cơ sở dữ liệu chỉ lưu mã băm của địa chỉ mạng để đếm số lần gửi và xóa mã băm này sau một ngày. Mã tra cứu có 12 ký tự ngẫu nhiên và cũng chỉ được lưu dưới dạng băm, nên hệ thống không cấp lại được mã đã mất.

## API

Các lời gọi sau nằm ở `/core/public/<ứng dụng>/<thực thể>` và không cần access token:

| Lời gọi | Tác dụng |
|---|---|
| `GET /core/public/{app}/{table}` | Trả về các trường của biểu mẫu, vé ở `ticket` và số bit ở `bits` |
| `PUT /core/public/{app}/{table}/files` | Tải một file lên. Tên và loại file nằm ở query `name` và `type`, vé và đáp số nằm ở header `X-SaigonOS-Ticket` và `X-SaigonOS-Answer` |
| `POST /core/public/{app}/{table}` | Gửi biểu mẫu, trả về mã tra cứu ở `code` |
| `POST /core/public/{app}/{table}/result` | Trả về các trường trong `results` của mã `code` |

Đáp số là một số để mã băm SHA-256 của chuỗi `<phần đầu của vé>.<đáp số>` bắt đầu bằng ít nhất `bits` bit 0. Phần đầu của vé là phần đứng trước dấu chấm đầu tiên. Ví dụ sau tìm đáp số rồi gửi biểu mẫu:

```js
const place = "/core/public/phan-anh/phan_anh";
const { ticket, bits } = await (await fetch(place)).json();
const [nonce] = ticket.split(".");

async function zeroBits(text) {
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
  const at = hash.findIndex((byte) => byte > 0);
  return at * 8 + Math.clz32(hash[at]) - 24;
}

let answer = 0;
while ((await zeroBits(`${nonce}.${answer}`)) < bits) {
  answer += 1;
}
const reply = await fetch(place, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ ticket, answer: String(answer), data: { noi_dung: "Rác ở đầu hẻm 12" } }),
});
const { code } = await reply.json();
```

Dữ liệu sai nhận mã 400 hoặc 409, kèm `code` và `message` như lỗi của [API dữ liệu](database.md). Vé sai hoặc chưa có đáp số đúng nhận mã 403, vé hết hạn nhận mã 410.
