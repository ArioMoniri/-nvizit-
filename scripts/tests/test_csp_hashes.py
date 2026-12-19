"""scripts/bundle/csp_hashes.py: sha256 sources for every inline script and style of a static export."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "bundle" / "csp_hashes.py"
_spec = importlib.util.spec_from_file_location("csp_hashes", SCRIPT)
assert _spec and _spec.loader
csp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(csp)


def _src(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


def _site(tmp_path: Path) -> Path:
    out = tmp_path / "out"
    (out / "giris").mkdir(parents=True)
    (out / "index.html").write_text(
        "<!DOCTYPE html><html><head><style>a{color:red}</style>"
        '<script src="/_next/a.js" async=""></script></head>'
        '<body><script>self.__next_f.push([1,"é </p> <b>"])</script><script id="_R_">x=1</script>'
        '<script type="application/json">{"a":1}</script></body></html>',
        encoding="utf-8",
    )
    login = "<html><body><SCRIPT>y=2</SCRIPT><script>x=1</script></body></html>"
    (out / "giris" / "index.html").write_text(login, encoding="utf-8")
    (out / "index.txt").write_text("<script>not html</script>", encoding="utf-8")
    return out


def test_collects_inline_scripts_and_styles_of_every_page(tmp_path: Path) -> None:
    found = csp.collect(_site(tmp_path))
    assert found == {
        "script-src": sorted([_src('self.__next_f.push([1,"é </p> <b>"])'), _src("x=1"), _src("y=2")]),
        "style-src": [_src("a{color:red}")],
    }


def test_writes_csp_json_and_is_stable(tmp_path: Path) -> None:
    out = _site(tmp_path)
    assert csp.main([str(out)]) == 0
    first = (out / "csp.json").read_text(encoding="utf-8")
    assert json.loads(first) == csp.collect(out)
    assert csp.main([str(out)]) == 0
    assert (out / "csp.json").read_text(encoding="utf-8") == first


def test_check_mode_fails_when_the_file_is_stale(tmp_path: Path) -> None:
    out = _site(tmp_path)
    assert csp.main([str(out), "--check"]) == 1
    assert csp.main([str(out)]) == 0
    assert csp.main([str(out), "--check"]) == 0
    (out / "giris" / "index.html").write_text("<script>z=3</script>", encoding="utf-8")
    assert csp.main([str(out), "--check"]) == 1


def test_refuses_a_directory_without_pages(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        csp.main([str(tmp_path)])
