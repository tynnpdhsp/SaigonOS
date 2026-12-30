<!-- SPDX-License-Identifier: Apache-2.0 -->
# Màn hình, trang chủ và mẫu in

Khi ứng dụng không có thư mục `ui`, lõi phục vụ các màn hình sinh từ [`entities`](entities.md). Mặc định, mỗi thực thể có một danh sách và một trang chi tiết. Trang này trình bày cách khai thêm bảng Kanban, lịch, lưới ảnh, báo cáo, trang chủ có biểu đồ, menu, màu và mẫu in. Quản trị viên soạn được các phần này ở mục Màn hình và mục Mẫu in khi [tạo ứng dụng trên console](../admin/app-builder.md#màn-hình).

## Màn hình của thực thể

Mục `views` của thực thể khai các màn hình. Ví dụ sau thuộc bảng Đơn nghỉ:

```json
"views": [
  {
    "name": "cho_duyet",
    "title": "Chờ duyệt",
    "columns": ["owner", "loai", "tu_ngay", "so_ngay", "due_at"],
    "where": [{ "field": "state", "value": "cho_duyet" }],
    "sort": [{ "field": "tu_ngay" }],
    "totals": ["so_ngay"]
  },
  { "name": "lich", "title": "Lịch nghỉ", "kind": "calendar", "date": "tu_ngay", "until": "den_ngay", "by": { "field": "state" } },
  {
    "name": "theo_thang",
    "title": "Số ngày nghỉ theo tháng",
    "kind": "report",
    "roles": ["nghi-phep.nhan-su"],
    "by": { "field": "owner_unit" },
    "split": { "field": "tu_ngay", "each": "month" },
    "take": "sum",
    "field": "so_ngay"
  }
]
```

| `kind` | Màn hình | Cần khai | Có thể thêm |
|---|---|---|---|
| `list` | Danh sách. Đây là kiểu mặc định | | `columns`, `sort`, `by`, `totals`, `edit` |
| `board` | Bảng Kanban, mỗi cột là một giá trị | `by` | `label`, `columns`, `sort` |
| `calendar` | Lịch theo tháng và theo tuần | `date` | `until`, `by`, `label`, `columns` |
| `gallery` | Lưới ảnh | `image` | `label`, `columns`, `sort` |
| `report` | Bảng tổng hợp hai chiều | `by` | `split`, `take`, `field`, `date` |

Mọi kiểu đều có `name`, `title` và ba phần chung sau:

- `where`: chỉ hiện các dòng đạt mọi [điều kiện](entity-logic.md#điều-kiện) này. Mỗi điều kiện so sánh một trường của thực thể với một giá trị.
- `roles`: các role thấy màn hình. Bỏ trống thì ai xem được thực thể đều thấy. Phần này chỉ quyết định menu và các thẻ, còn quyền xem dữ liệu vẫn theo [`access`](entities.md#quyền).
- `columns`: các trường hiện kèm tên của dòng, theo thứ tự. Danh sách không khai thì có 5 trường đầu tiên.

Bảng Kanban, lịch và lưới ảnh nhận thêm `label` là trường hiện thay cho tên của dòng, ví dụ `owner` để lịch nghỉ hiện tên người nghỉ.

Ngoài các trường của thực thể, màn hình dùng được `owner` là người tạo, `owner_unit` là đơn vị của người tạo, `created_at` là lúc tạo và `updated_at` là lúc sửa. Thực thể có quy trình có thêm `state` là trạng thái và `due_at` là hạn xử lý.

Một thực thể có tối đa 20 màn hình. Bảng con không có màn hình riêng.

### Khoảng thời gian

Trong `where` của màn hình và trang chủ, điều kiện trên trường ngày nhận thêm các khoảng tính theo ngày mở trang:

| Giá trị | Khoảng |
|---|---|
| `today` | Hôm nay |
| `this_week`, `last_week`, `next_week` | Tuần này, tuần trước, tuần sau. Tuần bắt đầu từ thứ Hai |
| `this_month`, `last_month`, `next_month` | Tháng này, tháng trước, tháng sau |
| `this_quarter`, `last_quarter` | Quý này, quý trước |
| `this_year`, `last_year` | Năm nay, năm trước |

Ví dụ, `{ "field": "han", "value": "this_week" }` lấy các dòng có hạn trong tuần này. Các dòng đã quá hạn viết là `{ "field": "han", "op": "<", "value": "today" }`, các dòng do người xem tạo viết là `{ "field": "owner", "value": "me" }`.

### Danh sách

- `sort` gồm tối đa 3 trường. Thêm `"down": true` để xếp từ lớn tới nhỏ. Mặc định, dòng mới nhất ở trên.
- `by` gom các dòng thành nhóm, mỗi nhóm có số dòng. Với trường ngày, thêm `each` là `day`, `week`, `month`, `quarter` hoặc `year`.
- `totals` là các trường số có dòng tổng ở cuối danh sách và ở mỗi nhóm. Tổng tính trên mọi dòng đang lọc, không chỉ trang đang mở.
- Khi `edit` là `true`, người có quyền sửa được sửa ngay trong bảng. Mỗi ô được lưu riêng sau khi nhập.

Người dùng tự chọn được cột, cách sắp xếp và bộ lọc. Các lựa chọn này được lưu theo tài khoản và không ảnh hưởng tới người khác. Chọn nhiều dòng thì xuất Excel, xóa hoặc thực hiện một hành động của quy trình cho mọi dòng đã chọn. Mỗi dòng được xử lý riêng, dòng nào không được thì màn hình ghi rõ lý do.

### Bảng Kanban và lịch

Các cột của bảng Kanban lấy từ `state` hoặc một trường `choice`. Kéo thẻ sang cột khác là đổi giá trị của trường. Với `state`, kéo thẻ là thực hiện hành động của [quy trình](entity-workflow.md) đi tới trạng thái đó, nên người không được bấm hành động thì không kéo được.

Trên lịch, dòng nằm ở ngày ghi trong `date`, hoặc kéo dài tới ngày ghi trong `until`. Kéo dòng sang ngày khác là đổi cả hai trường này. Trường `by` quyết định màu của dòng, theo màu của trạng thái hoặc của lựa chọn.

### Báo cáo

Báo cáo tính một số liệu theo hai chiều: `by` là các dòng, `split` là các cột. Cách tính `take` là `count`, `sum`, `avg`, `min` hoặc `max`. Các cách khác `count` cần `field` là một trường số. Người xem chọn được khoảng thời gian, tính theo trường `date`, mặc định là `created_at`. Bấm vào một số để mở danh sách các dòng tạo ra số đó. Báo cáo xuất được ra Excel.

## Trang chi tiết

Mặc định, mọi phần của trang chi tiết nằm trên một trang. Mục `tabs` chia trang thành các thẻ và đổi thứ tự các phần:

```json
"tabs": [
  { "title": "Nội dung", "parts": ["fields", "lines"] },
  { "title": "Trao đổi", "parts": ["comments"] },
  { "title": "Quá trình", "parts": ["steps", "history"] }
]
```

Các phần gồm `fields` là các trường, `lines` là các bảng con, `links` là dòng của thực thể khác trỏ tới dòng này, `comments` là trao đổi, `steps` là quá trình xử lý và `history` là lịch sử thay đổi. Phần không nằm trong thẻ nào thì không hiện. Khi chỉ có một thẻ, trang không có thanh thẻ và các phần theo thứ tự đã khai.

## Trang chủ

Mục `home` của bản khai báo gồm các khối hiện trên trang đầu tiên của ứng dụng, tối đa 20 khối:

```json
"home": [
  { "kind": "text", "text": "Đơn nghỉ gửi trước ít nhất ba ngày làm việc." },
  { "kind": "number", "title": "Đơn chờ duyệt", "table": "don_nghi", "view": "cho_duyet", "where": [{ "field": "state", "value": "cho_duyet" }] },
  { "kind": "number", "title": "Số ngày nghỉ", "table": "don_nghi", "take": "sum", "field": "so_ngay", "date": "tu_ngay", "period": "this_month" },
  { "kind": "chart", "title": "Ngày nghỉ theo đơn vị", "table": "don_nghi", "take": "sum", "field": "so_ngay", "by": { "field": "owner_unit" }, "chart": "bar" },
  { "kind": "list", "title": "Đơn mới", "table": "don_nghi", "view": "cho_duyet", "rows": 5 }
]
```

| `kind` | Nội dung | Cần khai | Có thể thêm |
|---|---|---|---|
| `text` | Đoạn chữ, ví dụ lời hướng dẫn | `text` | `title` |
| `number` | Một số liệu | `title`, `table` | `take`, `field`, `where`, `date`, `period`, `view` |
| `chart` | Biểu đồ | `title`, `table`, `by` | `take`, `field`, `where`, `split`, `chart`, `view` |
| `list` | Danh sách ngắn | `title`, `table` | `view`, `where`, `rows` |

- Khối `number` có `period` thì chỉ tính trong khoảng đó và so với khoảng liền trước. Khoảng này là `today`, `this_week`, `this_month`, `this_quarter` hoặc `this_year`, tính theo trường `date`.
- Khối `chart` có `chart` là `bar` cho biểu đồ cột, `line` cho biểu đồ đường hoặc `pie` cho biểu đồ tròn. Khi khai `split`, mỗi giá trị của trường này có một màu.
- Khối `list` lấy cột, bộ lọc và cách sắp xếp của màn hình ghi ở `view`.
- Bấm vào khối thì mở màn hình ghi ở `view`.
- `roles` giới hạn role thấy khối. Người không xem được thực thể thì không thấy khối của thực thể đó.

Mọi số liệu được cơ sở dữ liệu tính bằng quyền của người xem. Nhân viên chỉ xem được đơn của mình thì số liệu cũng chỉ gồm đơn của người đó.

## Menu, màu và logo

Không khai `menu` thì menu gồm trang chủ, các trang của quy trình và mọi thực thể. Mục `menu` đổi tên, biểu tượng, thứ tự và nhóm:

```json
"menu": [
  { "show": "home" },
  { "show": "waiting" },
  { "table": "don_nghi", "title": "Đơn nghỉ", "icon": "file", "group": "Nghỉ phép" },
  { "table": "don_nghi", "view": "lich", "icon": "calendar" },
  { "show": "watch", "group": "Quản lý" }
],
"color": "teal",
"logo": "logo.png"
```

- Mỗi mục mở một trang có sẵn ở `show`, hoặc một thực thể ở `table` với màn hình ghi ở `view`. Trang có sẵn gồm `home` là trang chủ, `waiting` là Chờ tôi xử lý và `watch` là Theo dõi xử lý.
- `group` đặt tên cho một nhóm mới, bắt đầu từ mục đó.
- `icon` là một trong các biểu tượng `table`, `home`, `inbox`, `clock`, `calendar`, `file`, `folder`, `mail`, `users`, `building`, `box`, `cart`, `tool`, `money`, `chart`, `check`, `flag`, `car` và `book`.
- Thực thể không có trên menu vẫn mở được từ các liên kết trong trang chi tiết.
- `color` là `green`, `teal`, `blue`, `brown`, `red` hoặc `gray`. Chữ trắng trên các màu này đều đạt độ tương phản 4,5:1.
- `logo` là file `.png`, `.jpg`, `.webp` hoặc `.svg` trong thư mục ứng dụng, tối đa 200 KB.

## Mẫu in

Mục `prints` của thực thể khai các mẫu in. Trang chi tiết có nút In cho mỗi mẫu, in ra giấy A4, lưu thành PDF từ trình duyệt hoặc tải về file Word. Ví dụ:

```json
"prints": [
  {
    "name": "don_xin_nghi",
    "title": "Đơn xin nghỉ",
    "when": [{ "field": "state", "value": "dong_y" }],
    "blocks": [
      { "kind": "head", "place": "Hà Nội" },
      { "kind": "title", "text": "ĐƠN XIN NGHỈ PHÉP" },
      { "kind": "text", "text": "Kính gửi: {nguoi_duyet}", "align": "center" },
      { "kind": "text", "text": "Tôi là {owner}, đơn vị {owner_unit}, xin nghỉ từ ngày {tu_ngay} tới hết ngày {den_ngay}. Lý do: {ly_do}" },
      { "kind": "signs", "signs": [
        { "title": "NGƯỜI DUYỆT", "name": "{nguoi_duyet}" },
        { "title": "NGƯỜI LÀM ĐƠN", "name": "{owner}" }
      ] }
    ]
  }
]
```

| `kind` | Khối | Khai |
|---|---|---|
| `head` | Quốc hiệu, Tiêu ngữ, địa danh và ngày. Khi có `agency`, bên trái có tên cơ quan và số văn bản | `over`, `agency`, `number`, `place`, `date` |
| `title` | Tên văn bản và trích yếu | `text`, `sub` |
| `text` | Đoạn chữ, mỗi dòng là một đoạn | `text`, `align`, `bold`, `italic` |
| `lines` | Bảng các dòng con | `table`, `columns` |
| `steps` | Bảng quá trình xử lý | |
| `signs` | Phần chữ ký, có thể kèm mục Nơi nhận | `signs`, `receivers` |

- Tên trường trong ngoặc nhọn được thay bằng giá trị của dòng. Trường của dòng đang liên kết viết như `{phong.ten}`. Thêm `:chu` để viết số bằng chữ, ví dụ `{tong_tien:chu}`. Thêm `:ngay` để bỏ giờ của trường ngày giờ, ví dụ `{created_at:ngay}`.
- Ở khối `head`, `date` là trường ngày của văn bản. Bỏ trống thì lấy ngày in.
- Khối `signs` có tối đa 4 người ký. Mỗi người có chức danh `title`, dòng chữ nhỏ `note` và họ tên `name`.
- `when` giới hạn các dòng dùng được mẫu, ví dụ chỉ đơn đã duyệt.
- `paper` là `portrait` cho khổ dọc hoặc `landscape` cho khổ ngang.

Phông chữ, cỡ chữ, lề và phần đầu theo Phụ lục I của [Nghị định 30/2020/NĐ-CP](https://datafiles.chinhphu.vn/cpp/files/vbpq/2020/03/30.signed.pdf).

## API

Mỗi thực thể có hàm `figures_<thực thể>` để tính số liệu theo nhóm. Hàm chạy bằng quyền của người gọi, nên chỉ tính các dòng và cột mà người đó đọc được. Ví dụ, lời gọi sau đếm đơn và cộng số ngày theo từng tháng:

```js
const ask = {
  where: [{ field: "state", op: "eq", value: "dong_y" }],
  by: [{ field: "tu_ngay", each: "month" }],
  take: [{ take: "count" }, { take: "sum", field: "so_ngay" }],
};
const reply = await fetch("/apps/nghi-phep/api/rpc/figures_don_nghi", {
  method: "POST",
  headers: { ...headers, "Content-Type": "application/json" },
  body: JSON.stringify({ ask }),
});
```

Kết quả là một mảng, mỗi phần tử gồm giá trị của các nhóm rồi tới các số liệu, ví dụ `["2026-12-01", 4, 9.5]`. Phép so sánh `op` là `eq`, `neq`, `lt`, `lte`, `gt`, `gte`, `in`, `null` hoặc `set`.

Service `core` có `/core/screens` để đọc và `/core/screens/<thực thể>.<màn hình>` để lưu cột, cách sắp xếp và bộ lọc riêng của người gọi.
