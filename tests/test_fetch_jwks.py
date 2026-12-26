# SPDX-License-Identifier: Apache-2.0
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SH = shutil.which("sh")
SCRIPT = Path(__file__).resolve().parents[1] / "src/saigonos/stack/config/postgrest/fetch-jwks.sh"
URL = "http://keycloak:8080/auth/realms/saigonos/protocol/openid-connect/certs"
KEYS = '{"keys":[{"kid":"a1","kty":"RSA"}]}'
OLD = '{"keys":[{"kid":"cu","kty":"RSA"}]}'
SLOW = "wget: download timed out"
FAKE_WGET = """#!/bin/sh
count=$(($(cat "$FAKE_DIR/count" 2>/dev/null || echo 0) + 1))
echo "$count" > "$FAKE_DIR/count"
while [ $# -gt 0 ]; do
    case "$1" in
        -O) out="$2"; shift 2 ;;
        *) echo "$1" >> "$FAKE_DIR/args"; shift ;;
    esac
done
if [ "$count" -le "$FAKE_FAILS" ]; then
    echo "wget: download timed out" >&2
    exit 1
fi
cp "$FAKE_DIR/reply" "$out"
"""
FAKE_SLEEP = '#!/bin/sh\necho "$1" >> "$FAKE_DIR/sleeps"\n'
FAKE_PSQL = '#!/bin/sh\necho "$*" >> "$FAKE_DIR/psql"\n'


def lines(path):
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


@pytest.fixture
def world(tmp_path):
    fake, tools, jwks = tmp_path / "fake", tmp_path / "bin", tmp_path / "jwks"
    for folder in (fake, tools, jwks):
        folder.mkdir()
    for name, body in {"wget": FAKE_WGET, "sleep": FAKE_SLEEP, "psql": FAKE_PSQL}.items():
        (tools / name).write_text(body, encoding="utf-8")
        (tools / name).chmod(0o755)

    def run(fails=0, reply=KEYS):
        (fake / "reply").write_text(reply, encoding="utf-8")
        env = {
            "PATH": f"{tools}:{os.environ['PATH']}",
            "JWKS_DIR": str(jwks),
            "JWKS_URL": URL,
            "FAKE_DIR": str(fake),
            "FAKE_FAILS": str(fails),
        }
        return subprocess.run(
            [SH, str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60
        )

    return run, fake, jwks


def test_keys_are_asked_again_with_longer_waits_until_keycloak_answers(world):
    run, fake, jwks = world

    result = run(fails=2)

    assert result.returncode == 0, result.stderr
    assert (jwks / "jwks.json").read_text(encoding="utf-8") == KEYS
    assert lines(fake / "count") == ["3"]
    assert lines(fake / "sleeps") == ["5", "10"]
    assert result.stderr.splitlines() == [
        SLOW,
        f"Lần lấy JWKS thứ 1 từ {URL} bị lỗi, thử lại sau 5 giây",
        SLOW,
        f"Lần lấy JWKS thứ 2 từ {URL} bị lỗi, thử lại sau 10 giây",
    ]


def test_old_keys_stay_after_five_failed_tries(world):
    run, fake, jwks = world
    (jwks / "jwks.json").write_text(OLD, encoding="utf-8")

    result = run(fails=99)

    assert result.returncode == 1
    assert lines(fake / "count") == ["5"]
    assert lines(fake / "sleeps") == ["5", "10", "15", "20"]
    assert result.stderr.splitlines()[-1] == f"Không lấy được JWKS từ {URL} sau 5 lần thử"
    assert [path.name for path in jwks.iterdir()] == ["jwks.json"]
    assert (jwks / "jwks.json").read_text(encoding="utf-8") == OLD
    assert not (fake / "psql").exists()


def test_reply_without_keys_is_refused_at_once(world):
    run, fake, jwks = world

    result = run(reply='{"keys":[]}')

    assert result.returncode == 1
    assert result.stderr == f"JWKS lấy từ {URL} không có khóa nào\n"
    assert lines(fake / "count") == ["1"]
    assert list(jwks.iterdir()) == []


def test_postgrest_is_told_to_reload_after_keys_are_written(world):
    run, fake, jwks = world

    result = run()

    assert result.stdout.splitlines() == [
        f"Đã ghi JWKS vào {jwks / 'jwks.json'}",
        "Đã báo PostgREST nạp lại JWKS",
    ]
    assert lines(fake / "args") == ["-q", "-T", "30", URL]
    assert lines(fake / "psql") == [
        "--quiet --no-psqlrc --command NOTIFY pgrst, 'reload config'",
    ]
