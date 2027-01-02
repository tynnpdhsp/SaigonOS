#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Đặt mật khẩu của các role theo OpenBao. PostgreSQL chỉ nghe ở 127.0.0.1 sau khi khởi tạo xong
set -eu

done=/tmp/passwords-set
rm -f "$done"
until pg_isready --quiet --host=127.0.0.1 --username=postgres --dbname=postgres; do
    sleep 1
done
psql --username=postgres --dbname=postgres --no-psqlrc --quiet --set=ON_ERROR_STOP=1 \
    --file=/config/passwords.sql
touch "$done"
