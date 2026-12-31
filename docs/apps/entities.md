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
| `label` | Không | Trường dùng làm tên của mỗi dòng, ví dụ khi thực thể khác trỏ tới dòng đó. Trường này có kiểu `text`, `long_text`, `code` hoặc `formula` cho ra chữ. Mặc định là trường `text` đầu tiên |
| `fields` | Có | Các trường của thực thể, tối đa 60 trường |
| `access` | Có | Quyền của các role, như ở mục [Quyền](#quyền). Bảng con không khai mục này |
| `part_of` | Không | Tên thực thể cha, khi thực thể này là [bảng con](entity-logic.md#bảng-con) |
| `rules` | Không | Các [quy tắc](entity-logic.md#quy-tắc) mà mỗi dòng phải đạt |
| `workflow` | Không | [Quy trình duyệt](entity-workflow.md) của mỗi dòng: các trạng thái, các hành động và người được bấm |
| `comments` | Không | Khi là `true`, trang chi tiết có phần [Trao đổi](entity-workflow.md#trao-đổi) |
| `automations` | Không | Các [việc tự động](automations.md) chạy khi dữ liệu thay đổi hoặc tới giờ |
| `views` | Không | Các [màn hình](entity-screens.md#màn-hình-của-thực-thể): danh sách, bảng Kanban, lịch, lưới ảnh, báo cáo |
| `tabs` | Không | Các [thẻ của trang chi tiết](entity-screens.md#trang-chi-tiết) |
| `prints` | Không | Các [mẫu in](entity-screens.md#mẫu-in) ra giấy A4 hoặc file Word |
| `public` | Không | [Biểu mẫu công khai](public-forms.md) để người chưa đăng nhập gửi dữ liệu |

Một ứng dụng có tối đa 40 thực thể.

## Kiểu của trường

| Kiểu | Giá trị | Tùy chọn riêng |
|---|---|---|
| `text` | Một dòng chữ. Đây là kiểu mặc định | `max_length`, mặc định 200, và `format` |
| `long_text` | Đoạn văn bản nhiều dòng | `max_length`, mặc định 5000 |
| `integer` | Số nguyên | `min`, `max`, `unit`, `plain` |
| `number` | Số có phần thập phân | `min`, `max`, `unit`, `decimals` |
| `boolean` | Có hoặc không | |
| `date` | Ngày | |
| `datetime` | Ngày và giờ | |
| `time` | Giờ trong ngày | |
| `choice` | Một trong các lựa chọn khai ở `choices` | `choices`, bắt buộc |
| `multi_choice` | Một hoặc nhiều lựa chọn khai ở `choices` | `choices`, bắt buộc |
| `reference` | Một hoặc [nhiều dòng](#liên-kết-nhiều-dòng) của thực thể khác, hoặc của chính thực thể đó | `entity`, bắt buộc, và `many` |
| `person` | Một hoặc nhiều [người dùng của ứng dụng](#người-và-file) | `role`, `many` |
| `file` | [File đính kèm](#người-và-file) | `many` |
| `code` | [Mã tự tăng](entity-logic.md#mã-tự-tăng), ví dụ `DN-2026-0001` | `pattern`, bắt buộc, và `at` |
| `formula` | Kết quả của một [công thức](entity-logic.md#công-thức) | `formula`, bắt buộc, `unit`, `decimals`, `plain` |
| `rollup` | Số liệu [tính từ các dòng của thực thể khác](entity-logic.md#số-liệu-từ-bảng-khác) | `rollup`, bắt buộc, `unit`, `decimals`, `plain` |

Mỗi trường có tên cột `name` dài tối đa 26 ký tự, tên hiển thị `title` và các tùy chọn sau:

- `required`: trường phải có giá trị.
- `unique`: hai dòng không được có cùng giá trị. Tùy chọn này không dùng được với `long_text`, `boolean`, `multi_choice`, `file` và các trường có `many`. Trường `text` có tùy chọn này dài tối đa 500 ký tự.
- `default`: giá trị mặc định, không dùng được với `reference`, `multi_choice` và `file`. Ngày viết theo dạng `2026-12-30`, ngày giờ viết kèm múi giờ như `2026-12-30T08:00:00+07:00`. Giá trị `today` là ngày nhập, `now` là thời điểm nhập. Với `person`, giá trị `me` là người nhập.
- `format`: dạng của trường `text`, là `email`, `phone` hoặc `url`.
- `unit`: đơn vị hiện sau số, ví dụ `đồng` hoặc `%`.
- `decimals`: số chữ số thập phân.
- `plain`: hiện số liền, không tách hàng nghìn, dùng cho năm hoặc mã số.
- `hint`: câu hướng dẫn hiện dưới ô nhập.
- `group`: tên của một nhóm mới trên form, bắt đầu từ trường này.
- `wide`: ô nhập rộng cả dòng của form.
- `show_when`: trường [chỉ hiện khi đạt điều kiện](entity-logic.md#trường-hiện-theo-điều-kiện).
- `editors`: các role được nhập và sửa trường này, ví dụ chỉ trưởng phòng đổi được trường Kết quả. Người sửa được dòng nhưng không có role này thấy giá trị mà không sửa được.
- `viewers`: [các role được xem trường này](#trường-chỉ-một-số-role-được-xem), ví dụ lương hoặc số căn cước.

Ba kiểu `code`, `formula` và `rollup` do cơ sở dữ liệu tính. Người dùng không nhập được, và lời gọi API ghi vào các trường này bị từ chối.

Mỗi lựa chọn của kiểu `choice` và `multi_choice` có giá trị lưu `value`, chữ hiển thị `title` và màu của nhãn `color`. Màu là `gray`, `blue`, `green`, `gold` hoặc `red`, mặc định là `gray`. Ví dụ:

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

## Liên kết nhiều dòng

Trường `reference` trỏ tới một dòng. Khi `many` là `true`, trường nhận tối đa 50 dòng, ví dụ các thiết bị của một lần kiểm kê:

```json
{ "name": "cac_thiet_bi", "title": "Các thiết bị", "type": "reference", "entity": "thiet_bi", "many": true }
```

- API đọc và ghi trường này dưới dạng mảng các id, ví dụ `[3, 7]`. Lõi giữ thứ tự và bỏ các id trùng. Mảng trống được lưu thành `null`.
- Mỗi id phải là một dòng có thật. Dòng đang được trỏ tới thì không xóa được.
- Bộ lọc `cac_thiet_bi=cs.{3}` lấy các dòng đang trỏ tới thiết bị 3. Tên của các thiết bị được chọn lấy bằng một lời gọi riêng, ví dụ `thiet_bi?id=in.(3,7)&select=id,ten`.
- `rollup` đếm và cộng được qua trường này. Công thức và điều kiện không đọc được trường của các dòng được chọn.
- Trường đang trỏ tới một dòng đổi sang nhiều dòng được khi cài đặt lại, dữ liệu cũ được giữ nguyên. Chiều ngược lại thì không.

## Người và file

Trường `person` lưu mã của một người dùng trong Keycloak. Người chọn được là người có ít nhất một role của ứng dụng. Khi khai `role`, chỉ người có role đó được chọn. Khi `many` là `true`, trường nhận nhiều người, ví dụ các thành viên của hội đồng:

```json
{ "name": "nguoi_duyet", "title": "Người duyệt", "type": "person", "required": true, "role": "nghi-phep.truong-phong" }
```

Lõi lưu kèm họ tên lúc chọn trong cột `<trường>_name`. Khi người dùng bị khóa tài khoản, các dòng cũ vẫn giữ họ tên này. Danh sách người, đơn vị và role được lõi đồng bộ từ Keycloak mỗi phút, gồm cả role gán qua nhóm. Ứng dụng chỉ đọc được họ tên và đơn vị của người có role của ứng dụng.

Trường `file` nhận một file, hoặc tối đa 20 file khi `many` là `true`. File được tải lên qua [API file của lõi](files.md) rồi ghi vào trường dưới dạng mảng các mã file:

```json
{ "giay_to": [{ "id": "0199c0de-0000-7000-8000-000000000001" }] }
```

- Người dùng chỉ đính kèm được file do chính mình tải lên.
- Ai xem được dòng thì tải được file của dòng, trừ file ở trường [giới hạn người xem](#trường-chỉ-một-số-role-được-xem). Người không xem được thì không tải được, kể cả khi biết mã file.
- Bỏ file khỏi trường thì file bị xóa. Xóa dòng thì file được giữ cho tới khi dòng [bị xóa hẳn](#xóa-và-khôi-phục).

## Quyền

Mỗi phần tử của `access` cấp các quyền trong `allow` cho các role trong `roles`:

- `read` là xem, `create` là thêm, `update` là sửa, `delete` là xóa. Quyền `update` và `delete` gồm cả quyền `read`.
- Khi `own` là `true`, quyền chỉ áp dụng cho các dòng do chính người đó tạo.
- Khi `unit` là `true`, quyền chỉ áp dụng cho các dòng do người cùng đơn vị tạo. Đơn vị của mỗi người được đặt ở [console](../admin/console.md#quản-lý-người-dùng). Người chưa có đơn vị không có quyền này.
- Khi khai `person`, quyền chỉ áp dụng cho các dòng ghi chính người đó ở trường `person` này, ví dụ người được giao xử lý.
- Mỗi phần tử dùng một trong ba giới hạn trên.
- Một role có thể nằm trong nhiều phần tử. Người dùng có tổng các quyền đó.
- Role không được khai báo thì không thấy dòng nào, trừ các dòng đang chờ người đó xử lý theo [quy trình](entity-workflow.md#quyền-trên-dòng-có-quy-trình). Trong ví dụ trên, nhân viên gửi phiếu báo hỏng và chỉ thấy phiếu của mình, còn quản lý thấy mọi phiếu.

Lõi chuyển các quyền này thành chính sách RLS và lệnh `GRANT` cho role `<schema>_user`. Màn hình chỉ hiện các nút mà người dùng có quyền.

### Trường chỉ một số role được xem

Các quyền ở trên áp dụng cho cả dòng. Khi chỉ một trường cần giữ kín, khai các role được xem trường đó ở `viewers`:

```json
{ "name": "gia_mua", "title": "Giá mua", "type": "number", "unit": "đồng", "viewers": ["thiet-bi.quan-ly"] }
```

Người không có role này nhận giá trị trống ở danh sách, trang chi tiết, lịch sử, số liệu, file Excel và mọi lời gọi API. Màn hình, khối trang chủ và mẫu in cần tới trường này không hiện với họ. Việc giữ kín do cơ sở dữ liệu thực hiện.

- Người không được xem vẫn nhập được trường này lúc thêm dòng, sau đó không xem và không sửa được. Để họ không nhập được cả lúc thêm, khai thêm `editors`.
- API đọc bảng có trường như vậy qua view `<thực thể>_view`, ví dụ `thiet_bi_view?select=id,ten,gia_mua`. View có đủ các cột của bảng. Lời gọi đọc thẳng cột này ở bảng bị từ chối với mọi người. Lời gọi thêm, sửa và xóa vẫn dùng tên bảng.
- Trường nhận giá trị từ trường này qua công thức, số liệu hoặc việc tự động phải có `viewers` không rộng hơn.
- Trường này không làm được tên của dòng, hạn xử lý hoặc nội dung thông báo, và không dùng được để cấp quyền hay tìm kiếm.
- Hàm [tìm kiếm toàn văn](search.md) `search_<thực thể>` để trống trường này với mọi người, kể cả người được xem. Khi cần giá trị, đọc lại dòng qua view.
- Quy tắc và điều kiện của hành động chỉ so được trường này với một trường mà người khác không nhập được, kể cả khi so qua công thức hoặc trường tổng. Nếu không, họ dò ra giá trị bằng cách thử nhiều lần. Lõi báo lỗi và chỉ ra trường cần khai `editors`.
- Khi trường có `unique` hoặc nằm trong quy tắc `unique`, `no_overlap`, người nhập trùng vẫn được báo là đã có dòng như vậy.
- Audit log, hồ dữ liệu và bản sao lưu có đủ giá trị, vì chỉ quản trị viên của hệ thống đọc được.

## Màn hình

Menu có một mục cho mỗi thực thể mà người dùng được xem hoặc được thêm. Thực thể có quy trình có thêm [các màn hình để xử lý và theo dõi](entity-workflow.md#màn-hình). Các màn hình của mỗi thực thể gồm:

- Danh sách: 20 dòng mỗi trang, hiện trường `label` và tối đa 5 trường khác theo thứ tự khai báo. Bấm vào tên cột để sắp xếp. Danh sách lọc được theo 3 trường `choice` hoặc `boolean` đầu tiên và tìm được trong các trường `text`, gõ có dấu hay không dấu đều được.
- Chi tiết: mọi trường của dòng, người tạo, thời điểm tạo và sửa, cùng các dòng của thực thể khác đang trỏ tới dòng này. File ảnh có hình thu nhỏ. Phần Lịch sử thay đổi ghi ai đã sửa trường nào, vào lúc nào, lấy từ [audit log](../admin/audit-log.md).
- Thêm và sửa: mỗi trường có ô nhập theo kiểu của trường. Kết quả của công thức hiện ngay khi gõ. Ô của trường `reference` tìm dòng theo các trường `text` và hiện kèm trường `unique` của dòng, ví dụ mã thiết bị. Khi hai người cùng sửa một dòng, người lưu sau nhận thông báo và phải mở lại trang.
- [Nhập từ Excel](#nhập-từ-excel): thêm dòng mới hoặc cập nhật dòng đang có, tối đa 5.000 dòng mỗi lần.
- Xuất Excel: tải về danh sách đang lọc, tối đa 10.000 dòng.

File Excel được đọc và ghi ngay trên trình duyệt.

![Chi tiết một phòng cùng các thiết bị trong phòng](../assets/entities/detail.png)

Để tự viết giao diện, thêm thư mục `ui` như ở trang [Giao diện](ui.md). Khi đó, lõi chỉ tạo bảng và API.

## Nhập từ Excel

Trang nhập đọc file `.xlsx` hoặc `.csv`, ghép cột của file với trường theo tên, kiểm tra từng dòng rồi mới nhập. Dòng sai được bỏ qua và tải về được kèm lý do. Mỗi dòng nhập vào đi qua cùng các quy tắc và quyền như khi nhập ở form.

- Cập nhật dòng đang có: chọn trường dùng để nhận ra dòng, là trường `code` hoặc trường có `unique`. Ô trống giữ nguyên giá trị đang có. Dòng không tìm thấy được thêm mới khi trường này nhập được.
- Bảng có bảng con: mỗi dòng con nằm trên một dòng của trang tính, cột của bảng con có tên dạng `Dòng hàng: Số lượng`. Các ô của dòng cha chỉ cần điền ở dòng đầu. Khi cập nhật, các dòng con trong file thay cho những dòng đang có.
- Tải dữ liệu đang có: file tải về có cột đúng như trang nhập đọc, để sửa trong Excel rồi nhập lại.
- Trường mà người nhập không được xem thì không nhập được từ Excel. Bảng con có trường như vậy cũng không nhập được, vì các dòng trong file thay cho những dòng đang có.

Hàm `import_<thực thể>` của API nhận `key` là tên trường dùng để nhận ra dòng, hoặc `null` để chỉ thêm, và `items` gồm tối đa 500 dòng. Mỗi phần tử có `key` là giá trị của trường đó, `data` và `lines`. Dòng bị lỗi không ảnh hưởng tới dòng khác. Hàm trả về một mảng theo đúng thứ tự, mỗi phần tử có `done` là `added`, `changed` hoặc `same`, hoặc có `code` và `message` của lỗi:

```js
const reply = await fetch("/apps/thiet-bi/api/rpc/import_thiet_bi", {
  method: "POST",
  headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  body: JSON.stringify({ key: "ma", items: [{ key: "TB-1", data: { tinh_trang: "hong" } }] }),
});
```

## Cột có sẵn và API

Lõi tạo sẵn các cột sau trong mỗi bảng. Trường của thực thể không được trùng các tên này, và cũng không được trùng tham số của API là `select`, `order`, `limit`, `offset`, `columns`, `on_conflict`, `and`, `or` và `not`.

| Cột | Ý nghĩa |
|---|---|
| `id` | Khóa chính, số tăng dần |
| `owner`, `owner_name`, `owner_unit` | Mã, họ tên và đơn vị của người tạo |
| `created_at`, `updated_at` | Thời điểm tạo và thời điểm sửa gần nhất |
| `search_text` | Nội dung các trường `text` và `code`, họ tên ở các trường `person`, trừ trường có `viewers`. Nội dung đã bỏ dấu và đổi thành chữ thường, dùng để tìm kiếm |
| `parent`, `position` | Mã của dòng cha và thứ tự trong dòng cha, chỉ có ở bảng con |
| `state`, `state_at`, `due_at` | Trạng thái, lúc tới trạng thái và hạn xử lý, chỉ có ở thực thể có [quy trình](entity-workflow.md) |

API của ứng dụng dùng các bảng này như ở trang [Dữ liệu và API](database.md). Ví dụ, lời gọi sau tìm thiết bị theo tên và lấy kèm tên phòng:

```js
const query = new URLSearchParams({
  select: "id,ma,ten,vi_tri:phong!thiet_bi_phong_ref(ten)",
  search_text: "ilike.*may in*",
  order: "ten",
});
const reply = await fetch(`/apps/thiet-bi/api/thiet_bi?${query}`, { headers });
```

API có thêm các hàm `people_<thực thể>_<trường>` để tìm người chọn được ở một trường `person`, và `history_<thực thể>` để đọc lịch sử của một dòng.

Khóa ngoại của trường `reference` có tên `<thực thể>_<trường>_ref`. Lời gọi cần ghi rõ các cột trong `select`, vì `select=*` bị từ chối khi bảng có trường đã ẩn hoặc trường giới hạn người xem.

## Xóa và khôi phục

Dòng do người dùng xóa được giữ 30 ngày cùng các dòng con, file, bước xử lý và trao đổi. Cuối mỗi danh sách có đường dẫn tới trang các dòng đã xóa. Người xóa được một dòng thì thấy dòng đó ở trang này và khôi phục được.

- Dòng khôi phục có đúng id, mã tự tăng, người tạo và các giá trị lúc xóa. Việc tự động và thông báo không chạy lại.
- Khôi phục bị từ chối khi dữ liệu mà dòng liên kết tới cũng đã bị xóa, hoặc khi giá trị không được trùng đã có ở dòng khác.
- Quá 30 ngày, dòng và file của dòng bị xóa hẳn.
- Dòng do hệ thống xóa thì không được giữ, ví dụ dòng cũ đã [chuyển xuống hồ dữ liệu](archive.md).

API có hai hàm. Hàm `deleted_<thực thể>` trả về các dòng đã xóa mà người gọi khôi phục được, gồm `item` là id, `title`, `owner_name`, `deleted_at` và `deleted_name` là người xóa. Hàm `restore_<thực thể>` nhận `item` và khôi phục dòng đó:

```js
await fetch("/apps/thiet-bi/api/rpc/restore_bao_hong", {
  method: "POST",
  headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  body: JSON.stringify({ item: 12 }),
});
```

## Dữ liệu có sẵn

Ứng dụng có thể kèm các dòng ban đầu, ví dụ danh mục phòng. Khai thư mục ở mục `data` của bản khai báo, trong đó mỗi file `<thực thể>.json` là một mảng các dòng:

```json
[
  { "ma": "P101", "ten": "Phòng máy 1", "tang": 1 },
  { "ma": "P102", "ten": "Phòng máy 2", "tang": 1 }
]
```

Các dòng được thêm trong cùng transaction với lệnh tạo bảng. Bảng đã có từ trước thì file của bảng đó được bỏ qua, nên cập nhật ứng dụng không thêm dòng lần nữa. Trường không ghi trong dòng nhận giá trị mặc định. Mỗi bảng nhận tối đa 5.000 dòng. Trường `reference`, `person`, `file`, các trường tự tính và bảng con không nhận dữ liệu có sẵn.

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
| Thêm thực thể hoặc trường | Bảng hoặc cột được tạo. Trường bắt buộc thêm vào thực thể đã có dòng phải khai `default`, để các dòng cũ có giá trị |
| Bỏ thực thể hoặc trường | Bảng hoặc cột bị ẩn khỏi API và màn hình, dữ liệu được giữ lại. Khai báo lại thì dữ liệu cũ hiện lại. Trường `formula` và `rollup` được xóa, vì tính lại được |
| Đổi `title`, `hint`, `label`, `group` hoặc màu của lựa chọn | Màn hình dùng giá trị mới |
| Đổi `required`, `unique`, `format`, `max_length`, `min`, `max` hoặc `decimals` | Quy tắc của bảng được đổi. Kế hoạch đếm số dòng không đạt quy tắc mới, và lệnh cài đặt dừng khi còn dòng như vậy |
| Bỏ một lựa chọn trong `choices` | Khi còn dòng đang chọn giá trị đó, lệnh cài đặt dừng. Để chuyển các dòng này sang lựa chọn khác, khai giá trị cũ ở `replaces` của lựa chọn thay thế |
| Đổi `formula` hoặc `rollup` | Mọi dòng được tính lại |
| Đổi `role`, `editors` | Dòng cũ được giữ nguyên. Lần nhập sau theo giá trị mới |
| Đổi `viewers` | Có hiệu lực ngay với mọi dòng |
| Đổi `workflow` | Dòng đang xử lý [đi tiếp theo quy trình mới](entity-workflow.md#thay-đổi-quy-trình) |
| Đổi `rules` | Dòng cũ không đạt quy tắc `check` được giữ nguyên. Với `unique` và `no_overlap`, lệnh cài đặt dừng khi còn dòng không đạt |
| Đổi kiểu | Chỉ đổi được `text` sang `long_text` và `integer` sang `number`. Với kiểu khác, hãy thêm một trường mới |
| Đổi `name` | Được coi là bỏ trường cũ và thêm trường mới. Để đổi chữ trên màn hình, sửa `title` |

Mọi thay đổi của mô hình nằm trong một transaction. Mỗi lần đổi mô hình được ghi vào [audit log](../admin/audit-log.md).

## Dùng cùng file SQL

Ứng dụng có `entities` vẫn dùng được các phần khác của bản khai báo. Các file trong thư mục `database` chạy sau khi mô hình đã được áp dụng, nên thêm được trigger, hàm và view cho các bảng của mô hình. File SQL không nên sửa cột, quy tắc và quyền do lõi tạo, vì lõi không biết các thay đổi này. View cần ghi rõ tên cột thay cho `SELECT *`. Lõi tạo lại cột `search_text` khi các trường `text` và `code` thay đổi, và việc này bị PostgreSQL từ chối khi có view đang dùng cột đó. Lõi cũng tạo lại view `<thực thể>_view` mỗi khi cột của mô hình thay đổi, nên view trong file SQL cần đọc từ bảng.
