#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -eu

target="${JWKS_DIR:-/jwks}/jwks.json"
tries=5
trap 'rm -f "$target.tmp"' EXIT

attempt=1
until wget -q -T 30 -O "$target.tmp" "$JWKS_URL"; do
    if [ "$attempt" -ge "$tries" ]; then
        echo "Không lấy được JWKS từ $JWKS_URL sau $tries lần thử" >&2
        exit 1
    fi
    echo "Lần lấy JWKS thứ $attempt từ $JWKS_URL bị lỗi, thử lại sau $((attempt * 5)) giây" >&2
    sleep $((attempt * 5))
    attempt=$((attempt + 1))
done
if ! grep -q '"kty"' "$target.tmp"; then
    echo "JWKS lấy từ $JWKS_URL không có khóa nào" >&2
    exit 1
fi
mv "$target.tmp" "$target"
echo "Đã ghi JWKS vào $target"

if ! psql --quiet --no-psqlrc --command "NOTIFY pgrst, 'reload config'"; then
    echo "Không báo được PostgREST nạp lại JWKS" >&2
    exit 1
fi
echo "Đã báo PostgREST nạp lại JWKS"
