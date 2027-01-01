# SPDX-License-Identifier: Apache-2.0
ui = false
api_addr = "http://openbao:8200"

listener "tcp" {
  address = "0.0.0.0:8200"
  tls_disable = true
}

storage "pebbledb" {
  path = "/openbao/file"
}

seal "static" {
  current_key_id = "saigonos"
  current_key = "file:///run/openbao/unseal.key"
}

# Chỉ chạy một lần khi kho dữ liệu còn trống. Mọi thiết lập khác nằm trong setup.sh
initialize "setup" {
  request "approle" {
    operation = "update"
    path = "sys/auth/approle"
    data = {
      type = "approle"
    }
  }
  request "policy" {
    operation = "update"
    path = "sys/policies/acl/setup"
    data = {
      policy = "path \"*\" { capabilities = [\"create\", \"read\", \"update\", \"patch\", \"delete\", \"list\", \"sudo\"] }"
    }
  }
  request "role" {
    operation = "update"
    path = "auth/approle/role/setup"
    data = {
      token_policies = ["setup"]
      token_no_default_policy = true
      token_ttl = "5m"
      token_max_ttl = "5m"
    }
  }
  request "role-id" {
    operation = "update"
    path = "auth/approle/role/setup/role-id"
    data = {
      role_id = "setup"
    }
  }
  request "secret-id" {
    operation = "update"
    path = "auth/approle/role/setup/custom-secret-id"
    data = {
      secret_id = {
        eval_type = "string"
        eval_source = "file"
        path = "/run/openbao/setup.secret"
      }
    }
  }
}
