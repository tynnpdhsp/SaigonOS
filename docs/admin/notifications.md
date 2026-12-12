<!-- SPDX-License-Identifier: Apache-2.0 -->
# Telegram và email

Thông báo cho người dùng có thể được gửi thêm qua Telegram hoặc qua email. Tin Telegram được gửi vào một nhóm, hoặc vào chat riêng của người nhận đã kết nối Telegram. Cách gửi từ mã của ứng dụng được trình bày ở trang [Thông báo](../apps/notifications.md). Trang này trình bày cách cấu hình các kênh gửi và cách xử lý tin gửi lỗi.

## Telegram

Để bật Telegram, thực hiện các bước sau:

1. Tạo bot bằng [BotFather](https://t.me/BotFather) với lệnh `/newbot`. BotFather trả về token của bot, có dạng `123456789:AA...`.
2. Thêm dòng `TELEGRAM_BOT_TOKEN=123456789:AA...` vào file `.env` trong thư mục làm việc, rồi chạy `saigonos up`. Khi đó, bot gửi được [tin riêng](#tin-telegram-riêng) cho người dùng đã kết nối Telegram.
3. Để gửi tin vào một nhóm, thêm bot vào nhóm, rồi gửi lệnh `/start@<tên bot>` trong nhóm. Khi nhóm có chủ đề (topic), gửi lệnh này trong chủ đề cần nhận tin. Service `core` ghi mã nhóm và mã chủ đề vào log, xem bằng `docker compose logs core` trong thư mục làm việc.
4. Thêm mã nhóm và mã chủ đề vào file `.env`, rồi chạy lại `saigonos up`.

Ở bước 3, log của service `core` có dòng như sau. Mỗi nhóm và mỗi chủ đề được ghi một lần sau mỗi lần service khởi động.

```text
Bot Telegram nhận tin từ nhóm "Phòng Kỹ thuật". Mã nhóm là -1001234567890, mã chủ đề là 2
```

Với ví dụ trên, file `.env` có các dòng sau:

```
TELEGRAM_BOT_TOKEN=123456789:AA...
TELEGRAM_CHAT_ID=-1001234567890
TELEGRAM_TOPIC_ID=2
```

Khi bật chủ đề cho nhóm, Telegram đổi mã nhóm. Do đó, cần lấy mã nhóm sau khi bật chủ đề. Các giá trị Telegram trong file `.env` như sau:

| Giá trị | Ý nghĩa |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Token của bot |
| `TELEGRAM_CHAT_ID` | Mã nhóm, hoặc tên công khai của nhóm dạng `@ten_nhom`. Khi bỏ trống, bot chỉ gửi tin riêng |
| `TELEGRAM_TOPIC_ID` | Mã chủ đề. Khi bỏ trống, tin được gửi vào nhóm, hoặc vào chủ đề General khi nhóm có chủ đề |
| `TELEGRAM_RECEIVE` | Đặt `false` để service `core` không đọc tin người dùng gửi tới bot. Mặc định là `true`. Mỗi bot chỉ đọc được tin ở một nơi, nên khi hai hệ thống dùng chung một bot, chỉ một hệ thống để `true`. Hệ thống đặt `false` không kết nối được Telegram cho người dùng và không ghi mã nhóm vào log |
| `TELEGRAM_API_URL` | Địa chỉ của Bot API, mặc định là `https://api.telegram.org`. Chỉ đổi giá trị này khi dùng Bot API server riêng |

Để thử cấu hình, chạy lệnh sau trong thư mục làm việc. Nhóm nhận tin sau vài giây. Mỗi lần thử cần một khóa chống trùng mới, ví dụ `kiem-tra-telegram-2`.

```bash
docker compose exec postgres psql -U postgres -d saigonos -c "SET ROLE workflow; SELECT core.notify('kiem-tra', 'kiem-tra-telegram-1', 'Tin thử của SaigonOS', telegram => true)"
```

## Tin Telegram riêng

Người dùng kết nối Telegram từ giao diện của ứng dụng. Ứng dụng tạo một đường dẫn mở chat riêng với bot. Người dùng mở đường dẫn rồi bấm Start. Từ đó, tin riêng của người dùng được gửi vào chat này. Cách làm ở phía ứng dụng được trình bày ở mục [Kết nối Telegram](../apps/notifications.md#kết-nối-telegram).

Service `core` đọc tin người dùng gửi tới bot bằng lời gọi `getUpdates` của Bot API. Do đó, máy chủ không cần mở cổng cho Telegram, và bot không được đặt webhook. Người dùng gửi lệnh `/stop` trong chat với bot để hủy kết nối. Khi người dùng chặn bot, kết nối cũng bị hủy. Các kết nối nằm trong bảng `core.telegram_links`. Mỗi lần kết nối và hủy kết nối được ghi vào audit log.

Khi file `.env` có `TELEGRAM_BOT_TOKEN`, lệnh `saigonos doctor` có thêm dòng "Bot Telegram". Dòng này báo lỗi khi service `core` không đọc được tin của bot, ví dụ token sai, khi một hệ thống khác đang đọc tin của cùng bot, hoặc khi service đã quá 2 phút chưa đọc được tin. Khi `TELEGRAM_RECEIVE` là `false`, dòng này chỉ ghi là service `core` không đọc tin của bot.

Để thử tin riêng, kết nối Telegram cho một tài khoản, rồi chạy lệnh sau trong thư mục làm việc. Giá trị `<sub>` là ID của tài khoản trong Admin Console của Keycloak. Tin tới chat riêng sau vài giây.

```bash
docker compose exec postgres psql -U postgres -d saigonos -c "SET ROLE workflow; SELECT core.notify('<sub>', 'kiem-tra-rieng-1', 'Tin thử của SaigonOS', telegram_personal => true)"
```

## Email

Email được gửi qua một máy chủ SMTP, ví dụ máy chủ của Gmail. Để bật email, thêm các dòng sau vào file `.env` trong thư mục làm việc, rồi chạy `saigonos up`. Ví dụ với Gmail:

```
SMTP_HOST=smtp.gmail.com
SMTP_USERNAME=thong-bao@gmail.com
SMTP_PASSWORD=abcdefghijklmnop
SMTP_FROM=thong-bao@gmail.com
SMTP_FROM_NAME=Phòng Kỹ thuật
```

Gmail không nhận mật khẩu đăng nhập thường của tài khoản. Tài khoản cần bật xác minh 2 bước, rồi tạo mật khẩu ứng dụng tại trang [Mật khẩu ứng dụng](https://myaccount.google.com/apppasswords). Mật khẩu ứng dụng gồm 16 chữ cái, viết liền, không có khoảng trắng. Các giá trị SMTP trong file `.env` như sau:

| Giá trị | Ý nghĩa |
|---|---|
| `SMTP_HOST` | Tên hoặc địa chỉ IP của máy chủ SMTP |
| `SMTP_PORT` | Cổng của máy chủ SMTP. Mặc định là 587, hoặc 465 khi `SMTP_SECURITY` là `tls`, hoặc 25 khi `SMTP_SECURITY` là `none` |
| `SMTP_SECURITY` | Cách mã hóa kết nối. Giá trị `starttls` mã hóa kết nối bằng lệnh STARTTLS. Giá trị `tls` mã hóa ngay từ đầu kết nối. Giá trị `none` không mã hóa và không cho dùng mật khẩu, chỉ dùng với máy chủ SMTP trong mạng nội bộ. Mặc định là `tls` khi `SMTP_PORT` là 465, và `starttls` với các cổng khác |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Tài khoản đăng nhập máy chủ SMTP. Bỏ trống hai giá trị này khi máy chủ không yêu cầu đăng nhập |
| `SMTP_FROM` | Địa chỉ gửi. Với Gmail, đây là địa chỉ của tài khoản |
| `SMTP_FROM_NAME` | Tên người gửi hiện trong hộp thư của người nhận. Giá trị này có thể bỏ trống |

Service `core` luôn kiểm tra chứng chỉ của máy chủ SMTP và không gửi mật khẩu qua kết nối chưa mã hóa. Khi một giá trị trong file `.env` có dấu `$`, giá trị đó được đặt trong cặp dấu nháy đơn, ví dụ `SMTP_PASSWORD='ab$cd'`.

Để thử cấu hình, chạy lệnh sau trong thư mục làm việc, với `<địa chỉ>` là một địa chỉ email nhận thử. Email tới sau vài giây. Mỗi lần thử cần một khóa chống trùng mới, ví dụ `kiem-tra-email-2`.

```bash
docker compose exec postgres psql -U postgres -d saigonos -c "SET ROLE workflow; SELECT core.send_email('<địa chỉ>', 'kiem-tra-email-1', 'Email thử của SaigonOS')"
```

## Hàng đợi gửi tin

Mỗi tin Telegram và mỗi email là một dòng của bảng `core.deliveries`. Service `core` gửi tin ngay khi transaction ghi tin được commit. Cột `channel` có giá trị `telegram` với tin vào nhóm, `telegram_personal` với tin riêng và `email` với email. Với tin riêng, cột `recipient` ghi người nhận. Cột `status` cho biết trạng thái của tin:

| Trạng thái | Ý nghĩa |
|---|---|
| `pending` | Tin đang chờ gửi hoặc chờ gửi lại |
| `sending` | Service `core` đang gửi tin |
| `sent` | Telegram hoặc máy chủ SMTP đã nhận tin. Cột `sent_id` ghi mã của tin trong nhóm hoặc chat Telegram, hoặc `Message-ID` của email |
| `failed` | Không gửi được tin. Cột `error` ghi lý do |
| `unknown` | Không biết Telegram hoặc máy chủ SMTP đã nhận tin hay chưa |
| `skipped` | Tin không được gửi vì kênh gửi chưa được cấu hình hoặc cấu hình chưa đúng, hoặc vì người nhận tin riêng đã hủy kết nối Telegram |

Ví dụ, lệnh sau xem 10 tin gần nhất:

```bash
docker compose exec postgres psql -U postgres -d saigonos -c "SELECT id, channel, status, failures, error FROM core.deliveries ORDER BY id DESC LIMIT 10"
```

Khi gửi lỗi, service `core` xử lý như sau:

- Không kết nối được, Telegram trả về mã 5xx hoặc máy chủ SMTP trả về mã 4xx: tin được gửi lại sau 5 giây, 30 giây, 2 phút và 10 phút. Sau 5 lần gửi lỗi, tin chuyển sang `failed`.
- Telegram trả về mã 429: service `core` chờ đúng số giây trong `retry_after` rồi mới gửi tiếp. Lần chờ này không tính là một lần gửi lỗi.
- Telegram trả về mã 403 với tin riêng, tức người nhận đã chặn bot: tin chuyển sang `failed` ngay và kết nối Telegram của người nhận bị hủy.
- Telegram trả về mã 4xx khác, ví dụ token sai hoặc bot không ở trong nhóm: tin chuyển sang `failed` ngay.
- Máy chủ SMTP trả về mã 5xx, ví dụ sai mật khẩu hoặc địa chỉ người nhận không tồn tại: email chuyển sang `failed` ngay.

Lý do của mỗi lần gửi lỗi được ghi vào log của service `core`, xem bằng `docker compose logs core` trong thư mục làm việc.

Tin chuyển sang `unknown` khi mất kết nối sau khi đã gửi đi, hoặc khi service `core` bị dừng đột ngột trong lúc gửi. Tin này không được gửi lại, để người nhận không nhận hai tin giống nhau. Người quản trị kiểm tra nhóm Telegram, hoặc hỏi người nhận tin riêng và người nhận email. Nếu tin chưa tới, lệnh sau đưa tin về `pending`, với `<id>` là giá trị cột `id` của tin. Tin được gửi lại trong vòng 10 giây.

```bash
docker compose exec postgres psql -U postgres -d saigonos -c "UPDATE core.deliveries SET status = 'pending' WHERE id = <id> AND status = 'unknown'"
```

Khi file `.env` chưa có cấu hình của một kênh hoặc cấu hình chưa đúng, tin của kênh đó chuyển sang `skipped` và hệ thống vẫn chạy bình thường. Lý do được ghi vào log của service `core` lúc khởi động. Tin đã `skipped` không được gửi khi kênh được cấu hình sau đó.
