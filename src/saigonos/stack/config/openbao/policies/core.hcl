# SPDX-License-Identifier: Apache-2.0
path "saigonos/data/apps/*" {
  capabilities = ["create", "read", "update", "delete"]
}

path "saigonos/metadata/apps/*" {
  capabilities = ["read", "list", "delete"]
}

path "saigonos/data/channels/*" {
  capabilities = ["create", "read", "update", "delete"]
}

path "saigonos/metadata/channels/*" {
  capabilities = ["read", "list"]
}

# Console hiện lần đổi cuối của mật khẩu giữa các service, không đọc được giá trị
path "saigonos/metadata/services/*" {
  capabilities = ["read", "list"]
}
