<!-- SPDX-License-Identifier: Apache-2.0 -->
# Công thức, bảng con và quy tắc

Trang này mô tả phần nghiệp vụ khai được trong `entities`: công thức, mã tự tăng, bảng con và các quy tắc mà mỗi dòng phải đạt. Lõi sinh trigger và ràng buộc trong cơ sở dữ liệu từ các khai báo này, nên lời gọi API trực tiếp cũng không ghi được dữ liệu sai. Cách khai bảng, trường và quyền ở trang [Sinh ứng dụng từ mô hình dữ liệu](entities.md).

Các ví dụ dùng một ứng dụng đề nghị mua sắm. Mỗi đề nghị có nhiều dòng hàng, mỗi dòng hàng chọn một mặt hàng.

## Công thức

Trường kiểu `formula` là kết quả của một công thức viết như trong Excel, dùng tên của các trường:

```json
{ "name": "thanh_tien", "title": "Thành tiền", "type": "formula", "formula": "so_luong * don_gia", "unit": "đồng", "decimals": 0 }
```

- Phép tính: `+`, `-`, `*`, `/` và dấu ngoặc. Dấu `&` ghép chữ.
- So sánh: `=`, `<>`, `<`, `<=`, `>`, `>=`.
- Số viết với dấu chấm thập phân, ví dụ `0.1`. Chữ nằm trong dấu `"`. Khi so sánh với một lựa chọn, dùng `title` hoặc `value` của lựa chọn đó.
- Ngày cộng hoặc trừ một số là ngày sau hoặc trước đó số ngày này. Hai ngày trừ nhau là số ngày.
- `phong.suc_chua` là trường `suc_chua` của dòng mà trường liên kết `phong` đang trỏ tới.
- Trường `person` cho ra họ tên của người đó. `owner` là người tạo dòng.

| Hàm | Kết quả |
|---|---|
| `IF(điều kiện, a, b)` | `a` khi điều kiện đúng, ngược lại là `b` |
| `AND(…)`, `OR(…)`, `NOT(a)` | Nối hoặc đảo các điều kiện |
| `EMPTY(trường)` | Đúng khi trường để trống |
| `ROUND(a, n)` | Làm tròn tới `n` chữ số thập phân. Bỏ `n` thì làm tròn tới số nguyên |
| `ABS(a)`, `MIN(…)`, `MAX(…)` | Giá trị tuyệt đối, nhỏ nhất, lớn nhất |
| `DAYS(sau, trước)` | Số ngày giữa hai ngày |
| `HOURS(sau, trước)` | Số giờ giữa hai thời điểm |
| `YEAR(ngày)`, `MONTH(ngày)`, `DAY(ngày)` | Năm, tháng, ngày |
| `CONCAT(…)` | Ghép các giá trị thành chữ |

Kiểu của kết quả theo công thức: số, chữ, ngày, ngày giờ, giờ hoặc có hay không. Kết quả là số có 2 chữ số thập phân, trừ khi khai `decimals`. Số để trống được tính là 0. Khi mọi trường trong công thức để trống thì kết quả cũng để trống, và phép chia cho 0 cho kết quả trống.

Kết quả được lưu vào cột của bảng, nên lọc và sắp xếp được theo kết quả. Giá trị lấy từ dòng liên kết được giữ như lúc lưu: sửa đơn giá của một mặt hàng không làm đổi các đề nghị cũ. Công thức được tính lại khi một trường mà nó dùng thay đổi.

## Số liệu từ bảng khác

Trường kiểu `rollup` đếm hoặc tính trên các dòng của một thực thể khác đang trỏ tới dòng này:

```json
{ "name": "tong_tien", "title": "Tổng tiền", "type": "rollup", "rollup": { "table": "dong_hang", "take": "sum", "field": "thanh_tien" } }
```

| Trường của `rollup` | Ý nghĩa |
|---|---|
| `table` | Thực thể có các dòng cần tính |
| `link` | Trường `reference` của thực thể đó trỏ về thực thể này. Bỏ qua khi đó là bảng con hoặc khi dùng `match` |
| `match` | Các [cặp trường có cùng giá trị](#số-liệu-theo-người), dùng khi hai thực thể không liên kết với nhau |
| `take` | `count` là đếm, `sum` là cộng, `avg` là trung bình, `min` là nhỏ nhất, `max` là lớn nhất |
| `field` | Trường được tính, không dùng với `count` |
| `where` | Các [điều kiện](#điều-kiện) để chọn dòng được tính |

Số liệu được tính lại trong cùng transaction với lần sửa. Khi nhiều người cùng sửa, các lần ghi lần lượt chạy nên tổng luôn đúng. Số liệu tính trên mọi dòng, kể cả các dòng mà người xem không có quyền xem.

### Số liệu theo người

Khi hai thực thể không trỏ tới nhau, `match` ghép các dòng có cùng giá trị. Ví dụ sau tính số ngày đã nghỉ của từng người trong từng năm, từ các đơn nghỉ đã được đồng ý:

```json
{
  "name": "da_nghi",
  "title": "Đã nghỉ",
  "type": "rollup",
  "unit": "ngày",
  "rollup": {
    "table": "don_nghi",
    "match": [{ "field": "nguoi", "to": "owner" }, { "field": "nam", "to": "nam" }],
    "take": "sum",
    "field": "so_ngay_nghi",
    "where": [{ "field": "ket_qua", "value": "dong_y" }]
  }
}
```

Trong mỗi cặp, `field` là trường của thực thể này và `to` là trường của thực thể được tính. Hai trường phải cùng loại. Với trường `person`, `owner` là người tạo dòng. Mỗi số liệu có tối đa 3 cặp.

## Mã tự tăng

Trường kiểu `code` nhận mã khi dòng được tạo, theo mẫu ở `pattern`:

```json
{ "name": "so", "title": "Số", "type": "code", "pattern": "DN-{year}-{number:4}" }
```

`{number:4}` là số thứ tự có ít nhất 4 chữ số, `{year}` là năm và `{month}` là tháng tạo dòng. Mẫu có `{year}` thì số thứ tự đếm lại từ 1 mỗi năm, có thêm `{month}` thì đếm lại mỗi tháng. Mẫu `{number:2:year}` cũng đếm lại từ 1 mỗi năm nhưng mã không ghi năm, ví dụ số văn bản của một cơ quan, nên hai năm khác nhau có thể có cùng một mã. Các số liên tiếp nhau, vì lần tạo bị lỗi không lấy mất số. Mã không đổi khi sửa dòng.

Ở thực thể có [quy trình](entity-workflow.md), `at` là trạng thái mà dòng được cấp mã. Ví dụ, `"at": "da_ky"` chỉ cấp số văn bản khi đã ký.

## Bảng con

Thực thể có `part_of` là bảng con. Các dòng của bảng con được nhập ngay trong form của dòng cha và lưu cùng lúc với dòng cha:

```json
{
  "name": "dong_hang",
  "title": "Dòng hàng",
  "part_of": "de_nghi",
  "fields": [
    { "name": "mat_hang", "title": "Mặt hàng", "type": "reference", "entity": "mat_hang", "required": true },
    { "name": "so_luong", "title": "Số lượng", "type": "integer", "required": true, "min": 1, "default": 1 },
    { "name": "don_gia", "title": "Đơn giá", "type": "formula", "formula": "mat_hang.don_gia" },
    { "name": "thanh_tien", "title": "Thành tiền", "type": "formula", "formula": "so_luong * don_gia" }
  ]
}
```

- Bảng con không khai `access`. Ai xem được dòng cha thì xem được các dòng con, ai sửa được dòng cha thì thêm, sửa và xóa được các dòng con.
- Role thêm được dòng cha phải có cả quyền `read`.
- Xóa dòng cha thì xóa các dòng con. Bảng con không có bảng con khác và không có mục riêng trên menu.
- `part_of` không đổi được sau khi cài đặt.

![Form của đề nghị có các dòng hàng và tổng tiền](../assets/entities/lines.png)

Với mỗi thực thể có bảng con, API có thêm hàm `save_<thực thể>` để lưu dòng cha cùng các dòng con trong một transaction:

```js
await fetch("/apps/mua-sam/api/rpc/save_de_nghi", {
  method: "POST",
  headers,
  body: JSON.stringify({
    id: 12,
    seen: "2026-12-30T08:15:00.123456+07:00",
    data: { noi_dung: "Văn phòng phẩm quý I" },
    lines: { dong_hang: [{ id: 40, mat_hang: 3, so_luong: 10 }, { mat_hang: 5, so_luong: 2 }] },
  }),
});
```

Hàm trả về mã của dòng cha. Khi thêm mới, `id` và `seen` là `null`. Khi sửa, `seen` là `updated_at` đã đọc. Nếu dòng cha đã đổi từ lúc đó, API trả về 409 và không lưu gì. Dòng con có `id` được sửa, dòng không có `id` được thêm, dòng cũ không có trong danh sách bị xóa. Mỗi dòng con cần ghi đủ các trường, vì trường không ghi được coi là để trống.

## Điều kiện

Các mục `check`, `when`, `where` và `show_when` là danh sách điều kiện. Dòng phải đạt mọi điều kiện trong danh sách.

| Trường của điều kiện | Ý nghĩa |
|---|---|
| `field` | Trường cần xét, hoặc trường của dòng liên kết như `phong.suc_chua` |
| `op` | `=`, `!=`, `<`, `<=`, `>`, `>=`, `filled` là có giá trị, `empty` là để trống. Mặc định là `=` |
| `value` | Giá trị để so sánh. Với ngày, `today` là ngày hiện tại. Với ngày giờ, `now` là thời điểm hiện tại. Với `person`, `me` là người đang thao tác |
| `other` | Trường khác để so sánh, dùng thay cho `value` |

Với `multi_choice`, `=` là có chọn và `!=` là không chọn giá trị đó.

Với `state`, `choice` và `multi_choice`, `value` nhận cả một danh sách. Khi đó, `=` là một trong các giá trị và `!=` là không giá trị nào trong danh sách. Ví dụ, `{ "field": "state", "value": ["cho_phong", "cho_giam_doc"] }` lấy các đơn đang chờ duyệt.

## Quy tắc

Mỗi quy tắc trong `rules` có tên `name`, loại `kind` và câu báo lỗi `message`. Câu này hiện cho người nhập khi dòng không đạt.

```json
"rules": [
  {
    "name": "du_cho",
    "kind": "check",
    "message": "Số người vượt quá sức chứa của phòng.",
    "check": [{ "field": "so_nguoi", "op": "<=", "other": "phong.suc_chua" }]
  },
  {
    "name": "trung_gio",
    "kind": "no_overlap",
    "message": "Phòng đã có người đặt trong khoảng giờ này.",
    "fields": ["phong"],
    "start": "bat_dau",
    "end": "ket_thuc",
    "when": [{ "field": "da_huy", "value": false }]
  }
]
```

| Loại | Dòng phải đạt | Cần khai |
|---|---|---|
| `check` | Mọi điều kiện trong `check` | `check` |
| `unique` | Không có dòng khác trùng giá trị ở mọi trường trong `fields` | `fields` |
| `no_overlap` | Không có dòng khác cùng `fields` mà trùng khoảng từ `start` đến `end` | `fields`, `start`, `end` |

- `when` giới hạn các dòng phải xét. Ví dụ trên bỏ qua các lượt đặt đã hủy.
- `owner` dùng được trong `fields`, để một người không có hai đơn trùng ngày, và trong điều kiện, để người duyệt phải khác người làm đơn.
- Quy tắc `check` được xét khi thêm dòng và khi một trường trong quy tắc thay đổi. Nhờ đó, dòng cũ có ngày đã qua vẫn sửa được các trường khác.
- Quy tắc dùng số liệu `rollup` được xét sau khi mọi dòng con đã lưu. Quy tắc `so_dong >= 1` ở dòng cha buộc phải có ít nhất một dòng con.
- Để không xuất quá tồn kho, đặt quy tắc `con_lai >= 0` ở mặt hàng, với `con_lai` là công thức tính từ `rollup`. Khi nhiều người cùng xuất, chỉ những lần còn đủ hàng được lưu.
- Với `no_overlap`, hai khoảng ngày giờ nối tiếp nhau không bị coi là trùng. Với ngày, ngày cuối của khoảng này và ngày đầu của khoảng kia không được là cùng một ngày.

Mỗi thực thể có tối đa 20 quy tắc, mỗi danh sách có tối đa 10 điều kiện.

## Trường hiện theo điều kiện

Trường có `show_when` chỉ hiện trên form khi dòng đạt các điều kiện đó:

```json
{ "name": "ly_do", "title": "Lý do từ chối", "type": "long_text", "required": true, "show_when": [{ "field": "trang_thai", "value": "tu_choi" }] }
```

Khi không hiện, trường để trống và không bắt buộc. Điều kiện chỉ xét được các trường đứng trước trường này trên form.
