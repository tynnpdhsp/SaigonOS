<!-- SPDX-License-Identifier: Apache-2.0 -->
# Cập nhật phiên bản

Khi cập nhật, dữ liệu, mật khẩu và chứng chỉ của Caddy được giữ nguyên. Các thay đổi của từng phiên bản được ghi trong [CHANGELOG.md](https://github.com/tynnpdhsp/SaigonOS/blob/main/CHANGELOG.md).

## 1. Dừng các service

```bash
saigonos down
```

## 2. Cài đặt phiên bản mới của package `saigonos`

Trong thư mục `SaigonOS` đã tạo bằng lệnh `git clone`:

```bash
git pull
pip install .
```

Khi cài đặt từ file release, tải file `saigonos-X.Y.Z.tar.gz` của phiên bản mới, giải nén rồi chạy `pip install .` trong thư mục vừa giải nén.

## 3. Cập nhật thư mục làm việc và khởi động lại

```bash
saigonos init
saigonos up
saigonos doctor
```

Lệnh `saigonos init` cập nhật file `compose.yaml`, thư mục `config` và thêm vào file `.env` các giá trị mà phiên bản mới cần. Các file mà phiên bản mới không còn dùng được xóa, còn file do bạn tự thêm vào thư mục `config` được giữ lại. Lệnh `saigonos up` cập nhật cơ sở dữ liệu, realm của Keycloak và các ứng dụng đã cài đặt theo phiên bản mới.

Khi cập nhật từ phiên bản trước 1.16, lệnh `saigonos init` tạo file khóa mở OpenBao. Hãy giữ riêng một bản của [file này](keys.md#file-khóa-mở-openbao). Lệnh `saigonos up` chuyển khóa của các ứng dụng, cấu hình Telegram và email từ file `.env` vào OpenBao, rồi in tên các giá trị đã chuyển.

Khi cập nhật từ phiên bản trước 1.17, lệnh `saigonos up` chuyển cả mật khẩu giữa các service từ file `.env` vào OpenBao mà không đổi giá trị. Script đọc mật khẩu từ file `.env` cần chuyển sang lệnh như `saigonos keys show POSTGRES_PASSWORD`. Tên các mật khẩu nằm ở trang [Khóa và mật khẩu](keys.md#mật-khẩu-giữa-các-service).

Khi cập nhật từ phiên bản trước 1.17.1, phần khai báo của trang web khác đã thêm vào file `config/caddy/Caddyfile` sẽ bị ghi đè. Trước khi chạy `saigonos init`, tạo thư mục `config/caddy/sites` rồi chuyển phần này sang [một file trong thư mục đó](deploy.md#thêm-trang-web-khác-vào-caddy).
