# SPDX-License-Identifier: Apache-2.0
import shutil
import subprocess
from importlib.resources import files

SH = shutil.which("sh")
SCRIPT = files("saigonos") / "stack" / "config" / "openbao" / "run.sh"


def run(*command, **env):
    return subprocess.run(
        [SH, str(SCRIPT), *command],
        capture_output=True,
        text=True,
        timeout=10,
        env={"PATH": "/usr/bin:/bin", **env},
    )


def test_command_gets_passwords_with_odd_characters(tmp_path):
    keys = tmp_path / "env"
    keys.write_text("# ghi chú\nMAT_KHAU='a'\\''b \"c\" $5 #d'\nKHAC='x'\n", encoding="utf-8")

    result = run("sh", "-c", 'printf "%s|%s" "$MAT_KHAU" "$KHAC"', KEYS_FILE=str(keys))

    assert (result.returncode, result.stdout) == (0, 'a\'b "c" $5 #d|x')


def test_command_keeps_its_own_exit_code(tmp_path):
    keys = tmp_path / "env"
    keys.write_text("KHAC='x'\n", encoding="utf-8")

    assert run("sh", "-c", "exit 7", KEYS_FILE=str(keys)).returncode == 7


def test_optional_passwords_do_not_hold_command_when_system_is_stopped(tmp_path):
    missing = str(tmp_path / "chua-co")

    result = run("echo", "chay", KEYS_FILE=missing, KEYS_OPTIONAL="true")

    assert (result.returncode, result.stdout) == (0, "chay\n")
