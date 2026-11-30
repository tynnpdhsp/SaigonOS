# SPDX-License-Identifier: Apache-2.0
set -eu

cpus=$(nproc)
export SAIGONOS_APISIX_WORKERS=$((cpus < 4 ? cpus : 4))
exec /docker-entrypoint.sh docker-start
