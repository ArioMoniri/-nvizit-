"""The lexicon folder never depends on the process's working directory.

Installed into an image, the package sits in site-packages, far from any checkout, so the walk up from
this file finds no ``content/lexicon``. The old fallback, a relative ``content/lexicon``, worked only
while the working directory was ``/app``; a process started elsewhere (the simulation server, a
one-off job) crashed on every story turn when the body-site table could not be opened.
"""

from pathlib import Path

import pytest

from onvizit_protocols import body_sites, medicines


@pytest.fixture
def outside_checkout(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Pretend the package is installed away from the checkout and run from an empty directory."""
    monkeypatch.setattr(medicines, "_checkout_lexicon_dir", lambda: None)
    monkeypatch.delenv("ONVIZIT_LEXICON_DIR", raising=False)
    monkeypatch.delenv("ONVIZIT_PACKS_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _content(tmp_path: Path) -> Path:
    lexicon = tmp_path / "srv" / "content" / "lexicon"
    lexicon.mkdir(parents=True)
    (tmp_path / "srv" / "content" / "packs").mkdir()
    return lexicon


def test_the_lexicon_folder_follows_onvizit_lexicon_dir(outside_checkout, monkeypatch, tmp_path) -> None:
    lexicon = _content(tmp_path)
    monkeypatch.setenv("ONVIZIT_LEXICON_DIR", str(lexicon))
    assert medicines.default_lexicon_dir() == lexicon
    assert body_sites.default_body_sites_path() == lexicon / "body_sites_tr.yaml"


def test_the_lexicon_folder_sits_beside_onvizit_packs_dir(outside_checkout, monkeypatch, tmp_path) -> None:
    # The image sets only ONVIZIT_PACKS_DIR=/app/content/packs; the lexicons are copied beside it.
    lexicon = _content(tmp_path)
    monkeypatch.setenv("ONVIZIT_PACKS_DIR", str(lexicon.parent / "packs"))
    assert medicines.default_lexicon_dir() == lexicon


def test_the_working_directory_never_decides(outside_checkout, monkeypatch, tmp_path) -> None:
    lexicon = _content(tmp_path)
    monkeypatch.setenv("ONVIZIT_PACKS_DIR", str(lexicon.parent / "packs"))
    (outside_checkout / "content" / "lexicon").mkdir(parents=True)  # a decoy under the cwd
    assert medicines.default_lexicon_dir().is_absolute()
    assert medicines.default_lexicon_dir() == lexicon


def test_in_the_checkout_the_lexicon_folder_is_the_checkouts() -> None:
    assert (medicines.default_lexicon_dir() / "body_sites_tr.yaml").is_file()
