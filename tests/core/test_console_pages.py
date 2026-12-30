# SPDX-License-Identifier: Apache-2.0
import re
from pathlib import Path

import pytest

from saigonos_core.console import FOLDER

LICENCE = "-".join(("SPDX", "License", "Identifier"))
INDEX = (FOLDER / "index.html").read_text(encoding="utf-8")
SCRIPTS = sorted((FOLDER / "js").rglob("*.js"))
STYLES = sorted((FOLDER / "css").glob("*.css"))


def name_of(path: Path) -> str:
    return path.relative_to(FOLDER).as_posix()


def test_index_loads_only_files_of_console_and_has_no_inline_code():
    loaded = re.findall(r'(?:src|href)="([^"]+)"', INDEX)

    assert loaded
    for url in loaded:
        assert url.startswith("/console/")
        assert (FOLDER / url.removeprefix("/console/")).is_file()
    assert not re.search(r"<style|\sstyle=|\son[a-z]+=", INDEX)
    assert re.findall(r"<script[^>]*>([^<]*)</script>", INDEX) == [""]


@pytest.mark.parametrize("path", SCRIPTS, ids=name_of)
def test_script_imports_existing_files_and_names(path):
    text = path.read_text(encoding="utf-8")

    for names, target in re.findall(r'^import \{([^}]+)\} from "([^"]+)";', text, re.MULTILINE):
        assert target.startswith("."), target
        source = (path.parent / target).resolve()
        assert source.is_file(), target
        exported = source.read_text(encoding="utf-8")
        for name in filter(None, (item.strip() for item in names.split(","))):
            pattern = rf"^export (?:async )?(?:function|const|class) {name}\b"
            assert re.search(pattern, exported, re.MULTILINE), f"{target} không có {name}"
            assert len(re.findall(rf"\b{name}\b", text)) > 1, f"{name} không được dùng"


@pytest.mark.parametrize("path", [*SCRIPTS, *STYLES], ids=name_of)
def test_file_follows_policy_of_page(path):
    text = path.read_text(encoding="utf-8")

    assert f"{LICENCE}: Apache-2.0" in text.splitlines()[0]
    assert "data:" not in text
    assert "eval(" not in text
    assert not re.search(r"https?://(?!www\.w3\.org/)", text)
    assert text.count("innerHTML") == (1 if path.name == "dom.js" else 0)


def test_every_script_is_reached_from_main():
    reached, waiting = set(), [FOLDER / "js" / "app" / "main.js"]
    while waiting:
        path = waiting.pop()
        if path in reached:
            continue
        reached.add(path)
        found = re.findall(r'from "([^"]+)";', path.read_text(encoding="utf-8"))
        waiting += [(path.parent / target).resolve() for target in found]

    assert sorted(reached) == SCRIPTS
