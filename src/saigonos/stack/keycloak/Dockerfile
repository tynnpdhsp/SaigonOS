# SPDX-License-Identifier: Apache-2.0
FROM quay.io/keycloak/keycloak:26.8.2@sha256:c68e286cacd87b942ac1939a0a1481461109d6acd3a57dc496969a319a76bbf0 AS build

ENV KC_DB=postgres \
    KC_HTTP_RELATIVE_PATH=/auth \
    KC_HEALTH_ENABLED=true \
    KC_METRICS_ENABLED=true
RUN /opt/keycloak/bin/kc.sh build

FROM python:3.14.10-slim-trixie@sha256:9aaa474097d094040649f2162a627c0049b408f52138d980916788d80f04802f AS font

ARG BE_VIETNAM_PRO_VERSION=5.3.0
ARG BE_VIETNAM_PRO_SHA256=f9e048a263d92f46fbf417aeb41e18bc3c22b3d85365f9347b06eebd3fc1f3ac
WORKDIR /tmp/font
RUN url="https://registry.npmjs.org/@fontsource/be-vietnam-pro/-/be-vietnam-pro-${BE_VIETNAM_PRO_VERSION}.tgz"; \
    for attempt in 1 2 3 4 5; do \
        python -c 'import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], "font.tgz")' "$url" && break; \
        sleep 5; \
    done; \
    echo "${BE_VIETNAM_PRO_SHA256}  font.tgz" | sha256sum -c - \
    && tar -xzf font.tgz \
    && mkdir -p /font/files \
    && cp package/LICENSE /font/ \
    && for weight in 400 500 600 700; do \
        cp "package/${weight}.css" /font/ \
        && cp package/files/be-vietnam-pro-*-"${weight}"-normal.woff2 /font/files/ || exit 1; \
    done

FROM quay.io/keycloak/keycloak:26.8.2@sha256:c68e286cacd87b942ac1939a0a1481461109d6acd3a57dc496969a319a76bbf0

COPY --from=build /opt/keycloak/ /opt/keycloak/
COPY themes/ /opt/keycloak/themes/
COPY --from=font /font/ /opt/keycloak/themes/saigonos/common/resources/fonts/be-vietnam-pro/
ENTRYPOINT ["/opt/keycloak/bin/kc.sh"]
