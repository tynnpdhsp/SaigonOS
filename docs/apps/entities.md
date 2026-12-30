<!-- SPDX-License-Identifier: Apache-2.0 -->
# Sinh ứng dụng từ mô hình dữ liệu

Mục `entities` của bản khai báo mô tả dữ liệu của ứng dụng: các bảng, các trường và quyền của từng role. Khi cài đặt, lõi tạo bảng, chính sách Row-Level Security (RLS), API và audit log theo mô tả này. Khi ứng dụng không có thư mục `ui`, lõi phục vụ sẵn các màn hình danh sách, chi tiết, thêm, sửa và xóa. Do đó, một ứng dụng quản lý danh mục chỉ cần một file `saigonos-app.json`. File này được viết tay như ở trang này, hoặc do console soạn khi [tạo ứng dụng trên console](../admin/app-builder.md).

Thư mục [`examples/thiet-bi`](https://github.com/tynnpdhsp/SaigonOS/tree/main/examples/thiet-bi) là một ứng dụng như vậy. Ứng dụng quản lý phòng, thiết bị và phiếu báo hỏng. Lệnh sau cài đặt ứng dụng, được chạy trong thư mục `SaigonOS` đã tạo bằng `git clone`:

```bash
saigonos apply examples/thiet-bi
```

Sau đó, gán role `thiet-bi.quan-ly` hoặc `thiet-bi.nhan-vien` cho người dùng ở [console quản trị](../admin/console.md#gán-role-cho-người-dùng) rồi mở `/apps/thiet-bi/`.

![Danh sách thiết bị sinh từ mô hình](../assets/entities/list.png)

## Khai báo thực thể

Mỗi thực thể là một bảng trong schema của ứng dụng. Ví dụ sau khai báo phòng và phiếu báo hỏng:

```json
"entities": [
  {
    "name": "phong",
    "title": "Phòng",
    "fields": [
      { "name": "ma", "title": "Mã phòng", "required": true, "unique": true, "max_length": 20 },
      { "name": "ten", "title": "Tên phòng", "required": true },
      { "name": "tang", "title": "Tầng", "type": "integer", "min": 0, "max": 100 }
    ],
    "label": "ten",
    "access": [
      { "roles": ["thiet-bi.quan-ly"], "allow": ["read", "create", "update", "delete"] },
      { "roles": ["thiet-bi.nhan-vien"], "allow": ["read"] }
    ]
  },
  {
    "name": "bao_hong",
    "title": "Phiếu báo hỏng",
    "fields": [
      { "name": "tom_tat", "title": "Tóm tắt", "required": true },
      { "name": "phong", "title": "Phòng", "type": "reference", "entity": "phong", "required": true }
    ],
    "access": [
      { "roles": ["thiet-bi.quan-ly"], "allow": ["read", "update"] },
      { "roles": ["thiet-bi.nhan-vien"], "allow": ["create", "update"], "own": true }
    ]
  }
]
```

| Trường | Bắt buộc | Ý nghĩa |
|---|---|---|
| `name` | Có | Tên bảng, gồm chữ thường không dấu, chữ số và dấu gạch dưới, dài tối đa 28 ký tự |
| `title` | Có | Tên hiện trên menu và màn hình |
| `label` | Không | Trường dùng làm tên của mỗi dòng, ví dụ khi thực thể khác trỏ tới dòng đó. Trường này có kiểu `text` hoặc `long_text`. Mặc định là trường `text` đầu tiên |
| `fields` | Có | Các trường của thực thể, tối đa 60 trường |
| `access` | Có | Quyền của các role, như ở mục [Quyền](#quyền) |

Một ứng dụng có tối đa 40 thực thể.

## Kiểu của trường

| Kiểu | Giá trị | Tùy chọn riêng |
|---|---|---|
| `text` | Một dòng chữ. Đây là kiểu mặc định | `max_length`, mặc định 200 |
| `long_text` | Đoạn văn bản nhiều dòng | `max_length`, mặc định 5000 |
| `integer` | Số nguyên | `min`, `max` |
| `number` | Số có phần thập phân | `min`, `max` |
| `boolean` | Có hoặc không | |
| `date` | Ngày | |
| `datetime` | Ngày và giờ | |
| `choice` | Một trong các lựa chọn khai ở `choices` | `choices`, bắt buộc |
| `reference` | Một dòng của thực thể khác, hoặc của chính thực thể đó | `entity`, bắt buộc |

Mỗi trường có tên cột `name` dài tối đa 26 ký tự, tên hiển thị `title` và các tùy chọn chung sau:

- `required`: trường phải có giá trị.
- `unique`: hai dòng không được có cùng giá trị. Tùy chọn này không dùng được với `long_text` và `boolean`. Trường `text` có tùy chọn này dài tối đa 500 ký tự.
- `default`: giá trị mặc định, không dùng được với `reference`. Ngày viết theo dạng `2026-12-30`, ngày giờ viết kèm múi giờ như `2026-12-30T08:00:00+07:00`.
- `hint`: câu hướng dẫn hiện dưới ô nhập.

Mỗi lựa chọn của kiểu `choice` có giá trị lưu `value`, chữ hiển thị `title` và màu của nhãn `color`. Màu là `gray`, `blue`, `green`, `gold` hoặc `red`, mặc định là `gray`. Ví dụ:

```json
{
  "name": "tinh_trang",
  "title": "Tình trạng",
  "type": "choice",
  "required": true,
  "default": "tot",
  "choices": [
    { "value": "tot", "title": "Tốt", "color": "green" },
    { "value": "hong", "title": "Hỏng", "color": "red" },
    { "value": "thanh_ly", "title": "Đã thanh lý" }
  ]
}
```

Các quy tắc trên được cơ sở dữ liệu kiểm tra, nên lời gọi API trực tiếp cũng phải tuân theo.

## Quyền

Mỗi phần tử của `access` cấp các quyền trong `allow` cho các role trong `roles`:

- `read` là xem, `create` là thêm, `update` là sửa, `delete` là xóa. Quyền `update` và `delete` gồm cả quyền `read`.
- Khi `own` là `true`, quyền chỉ áp dụng cho các dòng do chính người đó tạo.
- Một role có thể nằm trong nhiều phần tử. Người dùng có tổng các quyền đó.
- Role không được khai báo thì không thấy dòng nào. Trong ví dụ trên, nhân viên gửi phiếu báo hỏng và chỉ thấy phiếu của mình, còn quản lý thấy mọi phiếu.

Lõi chuyển các quyền này thành chính sách RLS và lệnh `GRANT` cho role `<schema>_user`. Màn hình chỉ hiện các nút mà người dùng có quyền.

## Màn hình

Menu có một mục cho mỗi thực thể mà người dùng được xem hoặc được thêm. Các màn hình gồm:

- Danh sách: 20 dòng mỗi trang, hiện trường `label` và tối đa 5 trường khác theo thứ tự khai báo. Bấm vào tên cột để sắp xếp. Danh sách lọc được theo 3 trường `choice` hoặc `boolean` đầu tiên và tìm được trong các trường `text`, gõ có dấu hay không dấu đều được.
- Chi tiết: mọi trường của dòng, người tạo, thời điểm tạo và sửa, cùng các dòng của thực thể khác đang trỏ tới dòng này.
- Thêm và sửa: mỗi trường có ô nhập theo kiểu của trường. Ô của trường `reference` tìm dòng theo các trường `text` và hiện kèm trường `unique` của dòng, ví dụ mã thiết bị. Khi hai người cùng sửa một dòng, người lưu sau nhận thông báo và phải mở lại trang.

![Chi tiết một phòng cùng các thiết bị trong phòng](../assets/entities/detail.png)

Để tự viết giao diện, thêm thư mục `ui` như ở trang [Giao diện](ui.md). Khi đó, lõi chỉ tạo bảng và API.

## Cột có sẵn và API

Lõi tạo sẵn các cột sau trong mỗi bảng. Trường của thực thể không được trùng các tên này, và cũng không được trùng tham số của API là `select`, `order`, `limit`, `offset`, `columns`, `on_conflict`, `and`, `or` và `not`.

| Cột | Ý nghĩa |
|---|---|
| `id` | Khóa chính, số tăng dần |
| `owner`, `owner_name` | Mã và họ tên của người tạo |
| `created_at`, `updated_at` | Thời điểm tạo và thời điểm sửa gần nhất |
| `search_text` | Nội dung các trường `text`, đã bỏ dấu và đổi thành chữ thường, dùng để tìm kiếm |

API của ứng dụng dùng các bảng này như ở trang [Dữ liệu và API](database.md). Ví dụ, lời gọi sau tìm thiết bị theo tên và lấy kèm tên phòng:

```js
const query = new URLSearchParams({
  select: "id,ma,ten,vi_tri:phong!thiet_bi_phong_ref(ten)",
  search_text: "ilike.*may in*",
  order: "ten",
});
const reply = await fetch(`/apps/thiet-bi/api/thiet_bi?${query}`, { headers });
```

Khóa ngoại của trường `reference` có tên `<thực thể>_<trường>_ref`. Lời gọi cần ghi rõ các cột trong `select`, vì `select=*` bị từ chối khi bảng có trường đã ẩn.

## Thay đổi mô hình

Sửa `entities`, tăng `version` rồi cài đặt lại. Lõi so mô hình mới với mô hình đang dùng và chỉ thay đổi phần khác nhau. Tùy chọn `--check` in trước những thay đổi này mà không cài đặt. Ví dụ, phiên bản mới thêm trường số lượng và bỏ trường ghi chú:

```text
Kế hoạch cài đặt:
- Đổi từ phiên bản 0.1.0 sang 0.2.0.
- Thêm trường Số lượng (so_luong) vào bảng Thiết bị.
- Bỏ trường Ghi chú (ghi_chu) khỏi bảng Thiết bị, dữ liệu đã nhập được giữ lại.
```

| Thay đổi | Kết quả |
|---|---|
| Thêm thực thể hoặc trường | Bảng hoặc cột được tạo. Trường bắt buộc thêm vào thực thể đã có phải khai `default`, để các dòng cũ có giá trị |
| Bỏ thực thể hoặc trường | Bảng hoặc cột bị ẩn khỏi API và màn hình, dữ liệu được giữ lại. Khai báo lại thì dữ liệu cũ hiện lại |
| Đổi `title`, `hint`, `label` hoặc màu của lựa chọn | Màn hình dùng giá trị mới |
| Đổi `required`, `unique`, `max_length`, `min`, `max` hoặc các giá trị của `choices` | Quy tắc của bảng được đổi. Khi dữ liệu đang có không đạt quy tắc mới, lệnh cài đặt dừng và không thay đổi gì |
| Đổi kiểu | Chỉ đổi được `text` sang `long_text` và `integer` sang `number`. Với kiểu khác, hãy thêm một trường mới |
| Đổi `name` | Được coi là bỏ trường cũ và thêm trường mới. Để đổi chữ trên màn hình, sửa `title` |

Mọi thay đổi của mô hình nằm trong một transaction. Mỗi lần đổi mô hình được ghi vào [audit log](../admin/audit-log.md).

## Dùng cùng file SQL

Ứng dụng có `entities` vẫn dùng được các phần khác của bản khai báo. Các file trong thư mục `database` chạy sau khi mô hình đã được áp dụng, nên thêm được trigger, hàm và view cho các bảng của mô hình. File SQL không nên sửa cột, quy tắc và quyền do lõi tạo, vì lõi không biết các thay đổi này. View cần ghi rõ tên cột thay cho `SELECT *`. Lõi tạo lại cột `search_text` khi các trường `text` thay đổi, và việc này bị PostgreSQL từ chối khi có view đang dùng cột đó.
