# SPDX-License-Identifier: Apache-2.0
path "saigonos/data/services/*" {
  capabilities = ["create", "read", "update"]
}

path "saigonos/metadata/services/*" {
  capabilities = ["read", "list"]
}
