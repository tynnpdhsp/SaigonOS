<!-- SPDX-License-Identifier: Apache-2.0 -->
# Tự động hóa

Mục `automations` của một thực thể khai các việc mà hệ thống tự làm khi dữ liệu thay đổi hoặc tới giờ đã hẹn, ví dụ báo cho quản lý khi thiết bị hỏng, nhắc trước hạn trả một ngày. Mỗi việc gồm lúc chạy, điều kiện và các bước cần làm. Cách khai bảng, trường và quyền ở trang [Sinh ứng dụng từ mô hình dữ liệu](entities.md). Quản trị viên soạn được phần này ở mục Tự động hóa khi [tạo ứng dụng trên console](../admin/app-builder.md#tự-động-hóa).

## Khai báo

Ví dụ sau thuộc bảng Thiết bị. Khi tình trạng đổi sang Hỏng, hệ thống báo cho quản lý và ghi một dòng vào bảng Nhật ký:

```json
"automations": [
  {
    "name": "bao_hong",
    "title": "Báo quản lý khi thiết bị hỏng",
    "on": { "event": "change", "fields": ["tinh_trang"] },
    "when": [{ "field": "tinh_trang", "value": "hong" }],
    "do": [
      {
        "kind": "notify",
        "to": [{ "roles": ["thiet-bi.quan-ly"] }],
        "title": "{ten} đang hỏng",
        "body": "Thiết bị ở {phong}, giá {gia}.",
        "email": true
      },
      {
        "kind": "add",
        "table": "nhat_ky",
        "values": [
          { "field": "thiet_bi", "row": true },
          { "field": "noi_dung", "formula": "\"Hỏng: \" & ten" },
          { "field": "ngay", "value": "today" }
        ]
      }
    ]
  }
]
```

Mỗi thực thể có tối đa 20 việc tự động, mỗi việc có tối đa 10 bước. Mục `when` là danh sách [điều kiện](entity-logic.md#điều-kiện). Bảng con không có việc tự động riêng.

### Lúc chạy

| `event` | Chạy khi | Cần khai |
|---|---|---|
| `create` | Có dòng mới | |
| `change` | Một trường trong `fields` đổi giá trị. Bỏ trống `fields` là mọi trường | |
| `state` | Dòng tới một trạng thái của [quy trình](entity-workflow.md) | `states` |
| `late` | Dòng quá hạn xử lý ở một trạng thái | `states` |
| `day` | Tới một ngày tính từ ngày ghi ở dòng | `field`, `days`, `at` |
| `schedule` | Theo lịch mỗi ngày, mỗi tuần hoặc mỗi tháng | `every`, `on_day`, `at` |

Với `day`, `days` là số ngày tính từ ngày đó, số âm là trước. Ví dụ, `{ "event": "day", "field": "han_tra", "days": -1, "at": "08:00" }` chạy lúc 08:00 của ngày trước hạn trả.

Với `schedule`, `every` là `day`, `week` hoặc `month`. Lịch mỗi tuần có `on_day` từ 1 là thứ Hai tới 7 là Chủ nhật. Lịch mỗi tháng có `on_day` là ngày trong tháng, 31 là ngày cuối tháng. Mặc định, việc chạy cho từng dòng đạt điều kiện. Khi khai `"once": true`, việc chạy một lần, không theo dòng nào, và chỉ gồm bước gửi thông báo cho role hoặc thêm dòng.

### Các bước

| `kind` | Việc làm | Cần khai |
|---|---|---|
| `notify` | Gửi thông báo | `to`, `title`, có thể thêm `body`, `email`, `group` |
| `set` | Đổi giá trị các trường của dòng, hoặc của mọi dòng đang liên kết khi khai `link` | `values` |
| `add` | Thêm một dòng vào bảng `table` | `table`, `values` |
| `act` | Thực hiện một hành động của quy trình | `action` |
| `call` | [Gọi service bên ngoài](#gọi-service-bên-ngoài), có thể ghi kết quả vào trường của dòng | `service`, `method`, `path`, có thể thêm `json`, `results` |

Người nhận trong `to` là người tạo dòng (`own`), người có role (`roles`, thêm `unit` khi chỉ báo người cùng đơn vị), người ghi ở một trường `person`, hoặc địa chỉ ở một trường có dạng email (`email`). Thông báo hiện ở chuông của ứng dụng và gửi qua Telegram cho người đã kết nối. Khi `email` là `true`, thông báo được gửi thêm tới email của từng người nhận. Khi `group` là `true`, thông báo được gửi vào nhóm Telegram của hệ thống. Hai kênh này cần [cấu hình Telegram và email](../admin/notifications.md).

Trong `title` và `body`, tên trường đặt trong ngoặc nhọn được thay bằng giá trị của dòng, viết như trên màn hình. `{phong.ten}` là trường của dòng đang liên kết.

Mỗi phần tử của `values` đặt giá trị cho một trường, bằng một trong các cách sau:

- `value`: giá trị cố định. Với ngày, `today` là hôm nay. Với ngày giờ, `now` là lúc chạy. Với `person`, `me` là người đang thao tác.
- `copy`: lấy giá trị của một trường ở dòng đang chạy.
- `formula`: một [công thức](entity-logic.md#công-thức) tính từ dòng đang chạy.
- `row`: liên kết về chính dòng đang chạy.
- `clear`: để trống trường.

## Gọi service bên ngoài

Bước `call` gửi một lời gọi HTTP tới [service bên ngoài](external-services.md) mà ứng dụng đã khai trong `services`. Khóa của service được nhập trên [console](../admin/keys.md). Ví dụ sau nhờ một service AI tóm tắt ý kiến vừa gửi, ghi câu trả lời vào trường `tom_tat`, rồi báo quản lý:

```json
"automations": [
  {
    "name": "tom_tat_y_kien",
    "title": "Tóm tắt ý kiến bằng AI",
    "on": { "event": "create" },
    "do": [
      {
        "kind": "call",
        "service": "ai",
        "method": "POST",
        "path": "/chat/completions",
        "json": {
          "model": "openai/gpt-oss-120b",
          "messages": [{ "role": "user", "content": "Tóm tắt ý kiến sau trong một câu: {noi_dung}" }]
        },
        "results": [{ "field": "tom_tat", "path": "choices.0.message.content" }]
      },
      {
        "kind": "notify",
        "to": [{ "roles": ["gop-y.quan-ly"] }],
        "title": "Ý kiến mới: {tom_tat}"
      }
    ]
  }
]
```

- `path` tính từ `url` của service và có thể kèm query string. Lời gọi phải khớp một mục trong `calls` của service.
- Trong `path` và `json`, tên trường đặt trong ngoặc nhọn được thay bằng giá trị của dòng. Giá trị trong `path` được mã hóa theo quy tắc của URL. Trong `json`, chuỗi chỉ gồm một tên trường nhận giá trị gốc, ví dụ `"{so_luong}"` thành `12`. Tên trường nằm giữa câu được thay bằng chữ như trên màn hình.
- Trường chỉ một số vai trò được xem không gửi tới service được.
- Mỗi phần tử của `results` lấy một giá trị trong JSON trả về và ghi vào một trường của dòng. `path` của phần tử là các tên cách nhau bằng dấu chấm, phần tử của danh sách đếm từ 0. Kết quả ghi được vào trường chữ, số, có hoặc không, ngày, ngày giờ và `choice`. Với `choice`, giá trị trả về phải trùng giá trị hoặc tên của một lựa chọn. Chữ dài hơn trường thì được cắt bớt.

Lời gọi chạy sau khi thao tác của người dùng đã được lưu, nên người dùng không phải chờ service. Các bước đứng sau `call` chạy khi có kết quả. Service `core` gọi cùng lúc tối đa 4 lời gọi và tính giới hạn `limit` của service chung cho mọi việc tự động của ứng dụng.

Khi service trả về mã 429, mã 5xx hoặc không kết nối được, lời gọi được thử lại sau 5 giây, 30 giây và 2 phút, hoặc sau thời gian ghi trong header `Retry-After`. Các lỗi khác làm lần chạy chuyển sang bị lỗi, kèm lý do trong nhật ký chạy. Khi chạy lại, các bước đã xong trước lời gọi không chạy lần nữa.

## Cách chạy

Việc chạy khi thêm dòng, đổi trường hoặc chuyển trạng thái nằm trong cùng transaction với thao tác của người dùng. Việc theo ngày và theo lịch do service `core` chạy, mỗi phút xét hai lần. Mỗi việc chỉ chạy một lần cho một dòng trong một ngày, kể cả khi hệ thống khởi động lại. Nếu hệ thống dừng đúng giờ hẹn, việc chạy khi hệ thống hoạt động lại trong ngày đó.

- Khi một bước bị lỗi, các bước khác của việc đó cũng được bỏ. Thao tác của người dùng vẫn được lưu. Với việc có bước `call`, các bước đã xong trước lời gọi được giữ lại.
- Việc tự động không bị giới hạn bởi quyền của người đang thao tác, nhưng vẫn phải đạt các quy tắc của bảng.
- Việc này có thể làm việc khác chạy theo. Một chuỗi như vậy dừng sau 5 lượt.
- Các dòng thêm lúc cài đặt ứng dụng không làm việc tự động chạy.

## Nhật ký chạy

Trang của ứng dụng trên console liệt kê các việc tự động, lần chạy cuối và số lần bị lỗi. Tại đây, quản trị viên tắt hoặc bật từng việc mà không cần phát hành lại ứng dụng. Trang Nhật ký chạy ghi từng lần chạy trong 90 ngày gần nhất, kèm lý do khi bị lỗi. Lần bị lỗi chạy lại được sau khi đã sửa nguyên nhân.
