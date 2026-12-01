# SPDX-License-Identifier: Apache-2.0
import hashlib
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

SH = shutil.which("sh")
SCRIPT = Path(__file__).resolve().parents[1] / "src/saigonos/stack/config/apisix/fetch-coraza.sh"
WASM = b"\x00asm\x01\x00\x00\x00coraza"
URL = "https://github.com/corazawaf/coraza-proxy-wasm/releases/download/0.6.0/coraza-proxy-wasm-0.6.0.zip"
REFUSED = "wget: server returned error: HTTP/1.1 618 jwt:expired"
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
    echo "wget: server returned error: HTTP/1.1 618 jwt:expired" >&2
    exit 1
fi
cp "$FAKE_DIR/coraza.zip" "$out"
"""
FAKE_SLEEP = '#!/bin/sh\necho "$1" >> "$FAKE_DIR/sleeps"\n'
SHA256SUM = """#!/bin/sh
if [ "$1" = "-c" ] && [ "$2" = "-s" ]; then
    exec {real} --check --status
fi
exec {real} "$@"
"""


def lines(path):
    return path.read_text(encoding="utf-8").split() if path.exists() else []


@pytest.fixture
def world(tmp_path):
    fake = tmp_path / "fake"
    fake.mkdir()
    with zipfile.ZipFile(fake / "coraza.zip", "w") as archive:
        archive.writestr("coraza-proxy-wasm.wasm", WASM)
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, body in {
        "wget": FAKE_WGET,
        "sleep": FAKE_SLEEP,
        "sha256sum": SHA256SUM.format(real=shutil.which("sha256sum")),
    }.items():
        (tools / name).write_text(body, encoding="utf-8")
        (tools / name).chmod(0o755)
    wasm = tmp_path / "wasm"
    wasm.mkdir()

    def run(fails):
        env = {
            "PATH": f"{tools}:{os.environ['PATH']}",
            "WASM_DIR": str(wasm),
            "CORAZA_VERSION": "0.6.0",
            "CORAZA_ZIP_SHA256": hashlib.sha256((fake / "coraza.zip").read_bytes()).hexdigest(),
            "CORAZA_WASM_SHA256": hashlib.sha256(WASM).hexdigest(),
            "FAKE_DIR": str(fake),
            "FAKE_FAILS": str(fails),
        }
        return subprocess.run(
            [SH, str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60
        )

    return run, fake, wasm


def test_download_is_tried_again_with_longer_waits_until_it_works(world):
    run, fake, wasm = world

    result = run(fails=2)

    assert result.returncode == 0, result.stderr
    assert (wasm / "coraza-proxy-wasm.wasm").read_bytes() == WASM
    assert lines(fake / "count") == ["3"]
    assert lines(fake / "sleeps") == ["5", "10"]
    assert result.stderr.splitlines() == [
        REFUSED,
        f"Lần tải thứ 1 của {URL} bị lỗi, thử lại sau 5 giây",
        REFUSED,
        f"Lần tải thứ 2 của {URL} bị lỗi, thử lại sau 10 giây",
    ]
    assert result.stdout == "Đã tải coraza-proxy-wasm 0.6.0\n"


def test_download_stops_after_five_failed_tries(world):
    run, fake, wasm = world

    result = run(fails=99)

    assert result.returncode == 1
    assert lines(fake / "count") == ["5"]
    assert lines(fake / "sleeps") == ["5", "10", "15", "20"]
    assert result.stderr.splitlines()[-1] == f"Không tải được {URL} sau 5 lần thử"
    assert list(wasm.iterdir()) == []


def test_file_already_downloaded_is_not_fetched_again(world):
    run, fake, wasm = world
    (wasm / "coraza-proxy-wasm.wasm").write_bytes(WASM)

    result = run(fails=0)

    assert (result.returncode, result.stdout) == (0, "Đã có coraza-proxy-wasm 0.6.0\n")
    assert not (fake / "count").exists()


def test_download_has_time_limit_and_goes_to_pinned_release(world):
    run, fake, _ = world

    assert run(fails=0).returncode == 0
    assert lines(fake / "args") == ["-q", "-T", "60", URL]
