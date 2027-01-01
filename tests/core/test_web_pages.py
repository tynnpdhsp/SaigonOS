# SPDX-License-Identifier: Apache-2.0
import re
from pathlib import Path

import pytest

from saigonos_core.ui import CORE_LOGO, MODEL, SHARED, WEB

LICENCE = "-".join(("SPDX", "License", "Identifier"))
PAGES = {
    "console": ("console/index.html", "/console/", "main.js"),
    "cong": ("portal/index.html", "/portal/", "main.js"),
    "ung-dung": (f"{MODEL}/index.html", "/apps/{{name}}/", "main.js"),
    "cong-khai": (f"{MODEL}/public.html", "/apps/{{name}}/", "public.js"),
    "xem-thu": (f"{MODEL}/preview.html", "/console/xem-thu/", "preview.js"),
}
SCRIPTS = sorted(WEB.rglob("*.js"))
STYLES = sorted(WEB.rglob("*.css"))


def name_of(path: Path) -> str:
    return path.relative_to(WEB).as_posix()


def site_of(path: Path) -> str:
    return path.relative_to(WEB).parts[0]


@pytest.mark.parametrize("page", PAGES)
def test_page_loads_only_files_of_core_and_has_no_inline_code(page):
    file, base, script = PAGES[page]
    index = (WEB / file).read_text(encoding="utf-8").replace("{{logo}}", CORE_LOGO)
    loaded = re.findall(r'(?:src|href)="([^"]+)"', index)
    start = f"{base}assets/"
    site = site_of(WEB / file)

    assert f"{start}{site}/js/app/{script}" in loaded
    for url in loaded:
        assert url.startswith(start)
        path = WEB / url.removeprefix(start)
        assert path.is_file()
        assert site_of(path) in (site, SHARED)
    assert not re.search(r"<style|\sstyle=|\son[a-z]+=", index)
    assert re.findall(r"<script[^>]*>([^<]*)</script>", index) == [""]


@pytest.mark.parametrize("path", SCRIPTS, ids=name_of)
def test_script_imports_existing_files_and_names(path):
    text = path.read_text(encoding="utf-8")

    for names, target in re.findall(r'^import \{([^}]+)\} from "([^"]+)";', text, re.MULTILINE):
        assert target.startswith("."), target
        source = (path.parent / target).resolve()
        assert source.is_file(), target
        assert site_of(source) in (site_of(path), SHARED), target
        exported = source.read_text(encoding="utf-8")
        for name in filter(None, (item.strip() for item in names.split(","))):
            pattern = rf"^export (?:async )?(?:function\*?|const|class) {name}\b"
            assert re.search(pattern, exported, re.MULTILINE), f"{target} không có {name}"
            assert len(re.findall(rf"\b{name}\b", text)) > 1, f"{name} không được dùng"


SHARED_NAMES = {
    name
    for path in SCRIPTS
    for name in re.findall(
        r"^export (?:async )?(?:function\*?|const|class) (\w+)",
        path.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
}


def made_here(name: str, text: str) -> bool:
    ways = (
        rf"\b(?:function\*?|const|let|class) {name}\b",
        rf"[{{\[(,]\s*(?:\.\.\.)?{name}\s*[,}}\])=:]",
        rf"^\s*(?:async |static |get )*{name}\(.*\) \{{$",
        rf"\b{name} =>",
    )
    return any(re.search(way, text, re.MULTILINE) for way in ways)


@pytest.mark.parametrize("path", SCRIPTS, ids=name_of)
def test_script_imports_every_shared_name_that_it_calls(path):
    text = path.read_text(encoding="utf-8")
    called = set(re.findall(r"(?<![\w.$#])([a-z]\w*)\(", text)) & SHARED_NAMES

    assert [name for name in sorted(called) if not made_here(name, text)] == []


@pytest.mark.parametrize("path", [*SCRIPTS, *STYLES], ids=name_of)
def test_file_follows_policy_of_page(path):
    text = path.read_text(encoding="utf-8")

    assert f"{LICENCE}: Apache-2.0" in text.splitlines()[0]
    assert "data:" not in re.sub(r"\bdata: [a-z]+\b", "", text)
    assert "eval(" not in text
    assert not re.search(
        r"https?://(?!www\.w3\.org/|schemas\.openxmlformats\.org/|(api\.)?example\.com/"
        r"|openrouter\.ai/)[a-z]",
        text,
    )
    assert text.count("innerHTML") == (1 if path.name == "dom.js" else 0)


def test_every_script_is_reached_from_main():
    starts = [WEB / site_of(WEB / file) / "js" / "app" / name for file, _, name in PAGES.values()]
    reached, waiting = set(), starts
    while waiting:
        path = waiting.pop()
        if path in reached:
            continue
        reached.add(path)
        found = re.findall(r'from "([^"]+)";', path.read_text(encoding="utf-8"))
        waiting += [(path.parent / target).resolve() for target in found]

    assert sorted(reached) == SCRIPTS
