#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -eu

file="${KEYS_FILE:-/run/saigonos/env}"
tools="${KEYS_TOOLS:-}"
change="${KEYS_ON_CHANGE:-}"
main=$$

# Lệnh kiểm tra ứng dụng chạy được cả khi hệ thống chưa khởi động
if [ "${KEYS_OPTIONAL:-}" = true ] && [ ! -s "$file" ]; then
    exec "$@"
fi
until [ -s "$file" ]; do
    $tools sleep 1
done
known=$($tools cat "$file")
set -a
eval "$known"
set +a

watch() {
    while true; do
        seen=$($tools cat "$file" 2> /dev/null || true)
        if [ -n "$seen" ] && [ "$seen" != "$known" ]; then
            if [ "$change" = restart ]; then
                echo "Mật khẩu đã đổi, service chạy lại để dùng mật khẩu mới"
                $tools sleep 5
                kill -TERM "$main"
                $tools sleep 30
                kill -KILL "$main" 2> /dev/null || true
                return
            fi
            (eval "$seen" && $change) && known=$seen
        fi
        $tools sleep 3
    done
}

if [ -n "$change" ]; then
    if [ "$change" != restart ]; then
        known=
    fi
    # Tiến trình canh tách hẳn khỏi service, vì PostgreSQL coi tiến trình con lạ bị dừng là sự cố
    (watch &)
fi
exec "$@"
