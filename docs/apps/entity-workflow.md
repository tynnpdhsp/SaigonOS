<!-- SPDX-License-Identifier: Apache-2.0 -->
# Quy trình duyệt của thực thể

Mục `workflow` của một thực thể khai các trạng thái của mỗi dòng và các hành động chuyển trạng thái, ví dụ gửi duyệt, duyệt, trả lại. Khi cài đặt, lõi sinh các hàm chuyển trạng thái trong cơ sở dữ liệu, các nút trên màn hình, thông báo cho người xử lý và một quy trình BPMN để theo dõi trên Operaton. Cách khai bảng, trường và quyền ở trang [Sinh ứng dụng từ mô hình dữ liệu](entities.md). Quản trị viên soạn được phần này trên hình vẽ ở mục Quy trình khi [tạo ứng dụng trên console](../admin/app-builder.md#quy-trình).

Khi ứng dụng cần những bước mà mục này không có, ví dụ các nhánh chạy song song hoặc gọi một quy trình con, viết file BPMN như ở trang [Quy trình](workflow.md).

## Khai báo

Ví dụ sau là quy trình của đơn nghỉ. Trưởng phòng cùng đơn vị duyệt đơn từ 3 ngày trở xuống, đơn dài hơn được trình giám đốc:

```json
"workflow": {
  "states": [
    { "name": "soan", "title": "Đang soạn", "editable": true },
    { "name": "cho_phong", "title": "Chờ trưởng phòng", "color": "gold", "handover": true, "deadline": { "after": 2, "remind": 4 } },
    { "name": "cho_giam_doc", "title": "Chờ giám đốc", "color": "gold" },
    { "name": "dong_y", "title": "Đồng ý", "color": "green" },
    { "name": "tu_choi", "title": "Từ chối", "color": "red" }
  ],
  "actions": [
    { "name": "gui", "title": "Gửi duyệt", "from": ["soan"], "to": "cho_phong", "by": [{ "own": true }] },
    {
      "name": "duyet",
      "title": "Duyệt",
      "from": ["cho_phong"],
      "to": "dong_y",
      "by": [{ "roles": ["nghi-phep.truong-phong"], "unit": true }],
      "when": [{ "field": "so_ngay", "op": "<=", "value": 3 }]
    },
    {
      "name": "trinh",
      "title": "Trình giám đốc",
      "from": ["cho_phong"],
      "to": "cho_giam_doc",
      "by": [{ "roles": ["nghi-phep.truong-phong"], "unit": true }],
      "when": [{ "field": "so_ngay", "op": ">", "value": 3 }]
    },
    { "name": "dong_y", "title": "Đồng ý", "from": ["cho_giam_doc"], "to": "dong_y", "by": [{ "roles": ["nghi-phep.giam-doc"] }] },
    {
      "name": "tu_choi",
      "title": "Từ chối",
      "from": ["cho_phong", "cho_giam_doc"],
      "to": "tu_choi",
      "by": [{ "roles": ["nghi-phep.truong-phong"], "unit": true }, { "roles": ["nghi-phep.giam-doc"] }],
      "note": "required",
      "style": "danger"
    },
    { "name": "thu_hoi", "title": "Thu hồi", "from": ["cho_phong"], "to": "soan", "by": [{ "own": true }], "side": true }
  ]
}
```

Dòng mới ở trạng thái đầu tiên của `states`. Mỗi quy trình có tối đa 20 trạng thái và 40 hành động. Bảng con không có quy trình riêng.

### Trạng thái

| Trường | Ý nghĩa |
|---|---|
| `name`, `title`, `color` | Giá trị được lưu, tên hiển thị và màu của nhãn |
| `editable` | Người có quyền sửa, xóa vẫn sửa, xóa được dòng ở trạng thái này. Mặc định là không |
| `handover` | Người đang phải xử lý được chuyển dòng cho người khác |
| `deadline` | [Hạn xử lý](#hạn-xử-lý) |
| `replaces` | Các trạng thái cũ đã bỏ. Khi cài đặt, dòng đang ở trạng thái cũ chuyển sang trạng thái này |

### Hành động

| Trường | Ý nghĩa |
|---|---|
| `name`, `title` | Tên của hành động và chữ trên nút |
| `from`, `to` | Các trạng thái có nút này và trạng thái sau khi bấm |
| `by` | Những người được bấm |
| `when` | Các [điều kiện](entity-logic.md#điều-kiện) mà dòng phải đạt thì mới bấm được |
| `fields` | Các trường phải điền khi bấm |
| `optional` | Các trường được hỏi thêm khi bấm, để trống cũng được |
| `note` | Ý kiến của người bấm: `none` là không hỏi, `optional` là không bắt buộc, `required` là bắt buộc. Mặc định là `optional` |
| `votes` | Số người phải cùng bấm thì dòng mới chuyển trạng thái, từ 2 đến 20. Giá trị `all` là mọi người trong `by` |
| `side` | Hành động phụ như Thu hồi, Hủy, Mở lại. Dòng không được tính là đang chờ người có nút này |
| `style` | Kiểu nút: `primary`, `secondary` hoặc `danger` |
| `owner_too` | Người tạo dòng cũng bấm được khi đạt mục `roles` hoặc `person` của `by` |

Mỗi mục trong `by` là một trong các loại sau:

- `own` là người tạo dòng.
- `roles` là người có một trong các role. Khi `unit` là `true`, người đó còn phải cùng đơn vị với người tạo dòng.
- `person` là người ghi ở trường `person` này của dòng, ví dụ người được giao xử lý.

Người tạo dòng không tự duyệt được dòng của mình, trừ khi khai `own` hoặc `owner_too`. Quy tắc này vẫn đúng khi người đó đang được ủy quyền xử lý thay cấp trên. Khi `by` để trống, chỉ hệ thống thực hiện được hành động, ví dụ lúc quá hạn hoặc trong một [việc tự động](automations.md).

### Hạn xử lý

`deadline` đặt hạn cho mỗi lần dòng tới một trạng thái:

- `after` và `unit`: số giờ (`hours`), số ngày (`days`) hoặc số ngày làm việc (`workdays`) kể từ lúc tới trạng thái. Mặc định là ngày làm việc. Ngày nghỉ hằng tuần và ngày nghỉ trong năm do quản trị viên nhập ở [trang Hệ thống của console](../admin/console.md#lịch-làm-việc).
- `field`: lấy hạn từ một trường `date` hoặc `datetime` của dòng, dùng thay cho `after`. Hạn theo ngày tính tới hết ngày đó.
- `remind`: nhắc người xử lý trước hạn bao nhiêu giờ.
- `then`: hành động mà hệ thống tự thực hiện khi quá hạn, ví dụ tự đồng ý.

Khi quá hạn, người đang phải xử lý và người tạo dòng nhận thông báo.

## Quyền trên dòng có quy trình

- Người bấm được một hành động xem được dòng đó khi dòng đang ở trạng thái của hành động. Người đã xử lý một dòng vẫn xem được dòng về sau. Các quyền này cộng thêm vào quyền khai ở `access`.
- Quyền sửa và xóa ở `access` chỉ áp dụng khi trạng thái có `editable`. Nhờ đó, đơn đã gửi không bị sửa trong lúc chờ duyệt.
- API không ghi được trạng thái. Trạng thái chỉ đổi qua các hành động, và hàm chuyển trạng thái kiểm tra người bấm, trạng thái, điều kiện và các trường phải điền.

Trường `state` dùng được trong công thức, điều kiện và quy tắc như một trường `choice`. Ví dụ, trường Lý do từ chối chỉ hiện khi `state` là `tu_choi`. Trường kiểu `code` có `at` thì được cấp mã lúc dòng tới trạng thái đó, ví dụ số văn bản chỉ được cấp khi đã ký.

## Màn hình

Trang chi tiết của dòng có trạng thái, thanh các bước, người đang phải xử lý, hạn xử lý, các nút mà người xem được bấm và quá trình xử lý. Quá trình xử lý ghi ai đã bấm nút nào, vào lúc nào, thay cho ai và ý kiến của người đó. Form thêm và sửa có nút lưu rồi gửi duyệt luôn.

![Trang chi tiết của một đơn đang chờ duyệt](../assets/entities/flow.png)

Menu của ứng dụng có thêm các mục:

- Chờ tôi xử lý: các dòng đang chờ người xem ở mọi bảng, dòng gần hạn nhất đứng đầu. Số đếm hiện trên menu.
- Theo dõi xử lý: các dòng chưa xong, đang chờ ai và quá hạn bao lâu. Mục này dành cho người có quyền xem dòng của người khác.

### Ủy quyền và chuyển người xử lý

Ở trang Chờ tôi xử lý, nút Ủy quyền xử lý chọn người xử lý thay trong một khoảng ngày, ví dụ trưởng phòng ủy quyền cho phó phòng khi đi công tác. Trong khoảng này, người nhận thấy và xử lý được các dòng đang chờ người ủy quyền. Việc ủy quyền áp dụng riêng cho từng ứng dụng và dừng lại được bất cứ lúc nào.

Ở trạng thái có `handover`, nút Chuyển người xử lý giao một dòng cho người khác. Người chuyển không còn phải xử lý dòng đó.

### Trao đổi

Khi thực thể có `"comments": true`, trang chi tiết có phần Trao đổi. Ai xem được dòng thì viết được, nhắc tên người khác và đính kèm file. Người được nhắc và người tạo dòng nhận thông báo.

## Thông báo

Khi dòng tới một trạng thái, những người phải xử lý nhận thông báo. Người được ủy quyền cũng nhận thông báo này. Người tạo dòng nhận thông báo khi dòng chuyển trạng thái. Thông báo hiện ở chuông trên thanh trên cùng, và gửi qua Telegram khi người dùng đã [kết nối tài khoản Telegram](notifications.md).

## API

Mỗi thực thể có quy trình có các hàm sau, gọi qua `/apps/<ứng dụng>/api/rpc/<tên hàm>`:

| Hàm | Kết quả |
|---|---|
| `act_<thực thể>` | Thực hiện một hành động |
| `turns_<thực thể>` | Các hành động người gọi được bấm, người đang phải xử lý và số phiếu đã có |
| `waiting_<thực thể>` | Các dòng đang chờ người gọi |
| `steps_<thực thể>` | Quá trình xử lý của một dòng |
| `pass_<thực thể>` | Chuyển dòng cho người khác xử lý |

```js
await fetch("/apps/nghi-phep/api/rpc/act_don_nghi", {
  method: "POST",
  headers,
  body: JSON.stringify({
    item: 12,
    action: "tu_choi",
    seen: "2026-12-30T08:15:00.123456+07:00",
    note: "Phòng đang quyết toán trong tuần này.",
  }),
});
```

`seen` là `updated_at` đã đọc. Khi dòng đã đổi từ lúc đó, API trả về 409. Các trường phải điền nằm trong `data`. Khi xử lý thay, `person` là mã của người ủy quyền. API trả về 403 khi người gọi không được bấm, 422 khi dòng chưa đạt điều kiện và 404 khi người gọi không xem được dòng.

Bảng có thêm ba cột chỉ đọc: `state` là trạng thái, `state_at` là lúc tới trạng thái và `due_at` là hạn xử lý. Cột tính `waiting_for` cho biết đang chờ ai, dùng được trong `select`. Thực thể có quy trình không được có trường trùng bốn tên này. Khi bảng có trường đã bỏ, đọc `waiting_for` cần quyền trên cả trường đó nên API trả về 403. Hàm `waited_<thực thể>` không cần quyền này: gửi `items` là danh sách id, hàm trả về `id` và `names` của từng dòng mà người gọi xem được.

Việc ủy quyền, tìm đồng nghiệp và trao đổi dùng [API của service core](../reference/api.md) ở `/core/delegations`, `/core/people` và `/core/rows/<thực thể>/<id>/comments`.

## Theo dõi trên Operaton

Lõi sinh cho mỗi thực thể một quy trình BPMN có hình vẽ, mã là `<schema>.flow_<thực thể>`. Mỗi dòng chưa xong là một quy trình đang chạy trên Operaton. Quản trị viên xem dòng nào đang ở bước nào, đã chờ bao lâu ở [Cockpit](../admin/operaton.md#cockpit-tasklist-và-admin). Mã của dòng nằm ở business key, ví dụ `don_nghi:12`.

Trạng thái trong cơ sở dữ liệu là bản gốc. Service `core` đưa quy trình trên Operaton theo trạng thái của dòng, thường sau chưa tới một giây, và cứ 5 phút so lại một lần để tự sửa khi lệch. Khi Operaton dừng, người dùng vẫn duyệt được. Lúc Operaton chạy lại, các quy trình tới đúng bước và hạn xử lý không đổi. Việc nhắc hạn và tự chuyển bước khi quá hạn do Operaton hẹn giờ, nên các việc này chờ tới khi Operaton chạy lại.

## Thay đổi quy trình

Sửa quy trình rồi cài đặt lại thì các dòng đang xử lý đi tiếp theo quy trình mới, từ trạng thái hiện tại:

- Khi bỏ một trạng thái còn dòng, khai trạng thái cũ ở `replaces` của trạng thái thay thế. Nếu không, lệnh cài đặt dừng và cho biết số dòng còn lại.
- Hạn xử lý của các dòng đang chờ không đổi. Hạn mới áp dụng từ lần chuyển trạng thái sau.
- Khi thêm quy trình cho bảng đã có dữ liệu, các dòng cũ nhận trạng thái ở `existing`, mặc định là trạng thái đầu tiên.
- Khi bỏ quy trình, trạng thái của các dòng được giữ lại và hiện lại khi khai báo lại.
