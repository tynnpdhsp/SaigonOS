# SPDX-License-Identifier: Apache-2.0
vault {
  address = "http://openbao:8200"
}

auto_auth {
  method "approle" {
    max_backoff = "10s"
    config = {
      role_id_file_path = "/run/openbao/agent.role"
      secret_id_file_path = "/run/openbao/agent.secret"
      remove_secret_id_file_after_reading = false
    }
  }
}

template_config {
  static_secret_render_interval = "3s"
}

template {
  source = "/config/agent/database.ctmpl"
  destination = "/run/saigonos/database/env"
  perms = "0444"
  error_on_missing_key = true
}

template {
  source = "/config/agent/keycloak.ctmpl"
  destination = "/run/saigonos/keycloak/env"
  perms = "0444"
  error_on_missing_key = true
}

template {
  source = "/config/agent/realm.ctmpl"
  destination = "/run/saigonos/realm/env"
  perms = "0444"
  error_on_missing_key = true
}

template {
  source = "/config/agent/apisix.ctmpl"
  destination = "/run/saigonos/apisix/env"
  perms = "0444"
  error_on_missing_key = true
}

template {
  source = "/config/agent/postgrest.ctmpl"
  destination = "/run/saigonos/postgrest/env"
  perms = "0444"
  error_on_missing_key = true
}

template {
  source = "/config/agent/seaweedfs.ctmpl"
  destination = "/run/saigonos/seaweedfs/env"
  perms = "0444"
  error_on_missing_key = true
}

template {
  source = "/config/agent/core.ctmpl"
  destination = "/run/saigonos/core/env"
  perms = "0444"
  error_on_missing_key = true
}

template {
  source = "/config/agent/operaton.ctmpl"
  destination = "/run/saigonos/operaton/env"
  perms = "0444"
  error_on_missing_key = true
}

template {
  source = "/config/agent/processes.ctmpl"
  destination = "/run/saigonos/processes/env"
  perms = "0444"
  error_on_missing_key = true
}

template {
  source = "/config/agent/centrifugo.ctmpl"
  destination = "/run/saigonos/centrifugo/env"
  perms = "0444"
  error_on_missing_key = true
}

template {
  source = "/config/agent/grafana.ctmpl"
  destination = "/run/saigonos/grafana/env"
  perms = "0444"
  error_on_missing_key = true
}

template {
  source = "/config/agent/installer.ctmpl"
  destination = "/run/saigonos/installer/env"
  perms = "0444"
  error_on_missing_key = true
}
