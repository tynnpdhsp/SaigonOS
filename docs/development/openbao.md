<!-- SPDX-License-Identifier: Apache-2.0 -->
# OpenBao

Cấu hình của OpenBao nằm trong thư mục [`src/saigonos/stack/config/openbao`](https://github.com/tynnpdhsp/SaigonOS/tree/main/src/saigonos/stack/config/openbao). Khi sửa phần này, cần tuân theo các quy tắc sau:

- OpenBao mở dữ liệu bằng [static seal](https://openbao.org/docs/configuration/seal/static/) với file `openbao/unseal.key`. File khóa và các file `.secret` không được có ký tự xuống dòng ở cuối. Mã trong [`src/saigonos/openbao.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/openbao.py) bỏ ký tự này khi người dùng chép file bằng trình soạn thảo.
- Các stanza `initialize` trong `server.hcl` chỉ chạy một lần, khi kho dữ liệu còn trống. Chúng chỉ tạo role `setup`. Mọi thiết lập khác nằm trong `setup.sh`, vì service `secrets` chạy lại script này mỗi lần `saigonos up`. Nhờ đó, phiên bản mới của lõi sửa được policy của hệ thống đang dùng.
- Mỗi file trong thư mục `policies` là policy của một role cùng tên. Khi thêm role, thêm tên vào `ROLES` trong `src/saigonos/openbao.py` và gắn file `.secret` của role vào đúng service cần dùng.
- Khóa đăng nhập của mỗi role được tính từ khóa mở bằng HMAC-SHA256. Không đổi cách tính này, vì hệ thống đang dùng sẽ không đăng nhập được nữa.
- OpenBao và các service gọi OpenBao nằm trong mạng `secrets` không ra được Internet. Không mở cổng của OpenBao ra máy cài đặt.
- Kho `saigonos` là kho KV phiên bản 2. Khóa của ứng dụng nằm ở `apps/<ứng dụng>/<tên khóa>`. Cấu hình của từng kênh gửi nằm ở `channels/telegram` và `channels/email`. Mật khẩu giữa các service nằm ở `services/<tên mật khẩu>`.
- Service `core` đọc khóa qua lớp `KeyStore` trong [`saigonos_core/keystore.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/keystore.py). Lớp này giữ giá trị trong bộ nhớ tối đa 60 giây và dùng tiếp giá trị đã đọc khi OpenBao tạm dừng. Mỗi lần đổi khóa thêm một dòng vào bảng `core.key_changes`. Trigger của bảng báo cho service `core` đọc lại ngay.
- Ghi OpenBao trước rồi mới thêm dòng vào `core.key_changes`, vì trigger audit giữ khóa của audit log tới hết transaction. Không ghi giá trị của khóa vào cơ sở dữ liệu, log hay thông báo lỗi.
- Giá trị của khóa được đưa vào header của lời gọi. Do đó, hàm `value_problem` chỉ nhận ký tự ASCII in được, để một giá trị có ký tự xuống dòng không chèn thêm được header.

## Mật khẩu giữa các service

Service `agent` chạy `bao agent`. Service này đọc mật khẩu từ OpenBao rồi ghi vào các volume `keys-*`, mỗi volume một file `env` theo file mẫu trong thư mục `agent`. Các volume này nằm trong RAM, nên mật khẩu không được ghi ra ổ cứng. Mỗi service chỉ gắn volume của mình.

Script [`run.sh`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/config/openbao/run.sh) là `entrypoint` của các service đó. Script chờ file `env`, nạp file thành biến môi trường rồi chạy lệnh gốc của image. Khi `KEYS_ON_CHANGE` là `restart`, script dừng service ngay sau khi file đổi, và Docker chạy lại service với mật khẩu mới. PostgreSQL không chạy lại mà đặt lại mật khẩu của các role bằng `passwords.sh`. Hai image của PostgREST và Loki không có shell, nên dùng lệnh `busybox` tĩnh trong volume `tools`.

Khi sửa phần này, cần tuân theo các quy tắc sau:

- Khi thêm một mật khẩu, thêm tên vào file `service-keys`, `SERVICE_KEYS` trong [`src/saigonos/keys.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/keys.py), `KEYS` trong [`saigonos_core/rotation.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/rotation.py) và file mẫu của service dùng nó. Kiểm thử so các danh sách này với nhau. Service `secrets` tự tạo mật khẩu còn thiếu ở lần `saigonos up` kế tiếp.
- Không đưa mật khẩu vào `environment` của `compose.yaml`, vì lệnh `docker inspect` in được giá trị ở đó.
- Keycloak và Operaton giữ mật khẩu trong cơ sở dữ liệu của chúng. Do đó, `rotation.py` đổi mật khẩu ở hai service này trước rồi mới ghi vào OpenBao. Khi một bước bị lỗi, mật khẩu cũ được đặt lại.
- Lệnh chạy bằng `docker compose exec` không có các biến mà `run.sh` đã nạp. Lệnh cần mật khẩu phải chạy qua `run.sh`, như `IN_CORE` trong `src/saigonos/keys.py`.
- Lệnh `saigonos keys reset` tạo một tài khoản quản trị tạm trong Keycloak bằng `kc.sh bootstrap-admin`. Service `realm` dùng tài khoản này để đặt lại mật khẩu của `admin` rồi xóa nó.
