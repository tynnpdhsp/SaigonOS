#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -eu

sh /config/passwords.sh
psql --username=postgres --dbname=operaton --no-psqlrc --quiet --set=ON_ERROR_STOP=1 \
    --file=/config/operaton-user.sql
