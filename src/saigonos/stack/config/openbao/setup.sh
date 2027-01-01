#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -eu

config="${CONFIG_DIR:-/config}"
secrets="${SECRET_DIR:-/run/openbao}"
store=saigonos
versions=10
tries=10

if ! BAO_TOKEN=$(bao write -field=token auth/approle/login role_id=setup "secret_id=@$secrets/setup.secret"); then
    echo "Không đăng nhập được OpenBao bằng file khóa trong thư mục openbao của thư mục làm việc" >&2
    exit 1
fi
export BAO_TOKEN

if ! bao read "sys/mounts/$store" > /dev/null 2>&1; then
    bao secrets enable "-path=$store" -version=2 kv > /dev/null
fi
attempt=1
until bao write "$store/config" "max_versions=$versions" > /dev/null 2>&1; do
    if [ "$attempt" -ge "$tries" ]; then
        echo "Kho $store của OpenBao chưa sẵn sàng sau $tries lần thử" >&2
        exit 1
    fi
    sleep 1
    attempt=$((attempt + 1))
done

for policy in "$config"/policies/*.hcl; do
    name=$(basename "$policy" .hcl)
    bao policy write "$name" "$policy" > /dev/null
    bao write "auth/approle/role/$name" "token_policies=$name" token_no_default_policy=true \
        token_ttl=1h token_max_ttl=1h > /dev/null
    bao write "auth/approle/role/$name/role-id" "role_id=$name" > /dev/null
    if ! bao write "auth/approle/role/$name/secret-id/lookup" "secret_id=@$secrets/$name.secret" 2> /dev/null | grep -q '^creation_time'; then
        bao write "auth/approle/role/$name/custom-secret-id" "secret_id=@$secrets/$name.secret" > /dev/null
    fi
done

bao token revoke -self > /dev/null
echo "Đã đặt kho, policy và role của OpenBao"
