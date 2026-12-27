"""The booth text endpoints declare their ``lang`` values and their 422/503 answers in the OpenAPI document.

Nightly schemathesis sent ``lang=`` (a valid string by the old schema) and read the 422
``language_unavailable`` as a schema-valid request rejected (ST202). ``lang`` is now the four patient
languages in the schema; the endpoint's own check is unchanged, so an unknown code still answers 422
``language_unavailable`` (test_languages.py, test_consent_texts.py), which the booth falls back to Turkish on.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from onvizit_api import languages
from onvizit_api.routes_booth import router


@pytest.fixture(scope="module")
def paths() -> dict:
    app = FastAPI()
    app.include_router(router)
    return app.openapi()["paths"]


@pytest.mark.parametrize("path", ["/api/v1/booth/phrases", "/api/v1/booth/consent-texts"])
def test_lang_is_the_four_patient_languages_and_the_errors_are_declared(paths, path):
    get = paths[path]["get"]
    (lang,) = [p for p in get["parameters"] if p["name"] == "lang"]
    assert lang["in"] == "query" and not lang.get("required", False)
    assert lang["schema"]["enum"] == ["tr", "en", "ar", "ru"] == list(languages.ORDER)
    assert lang["schema"]["default"] == "tr"
    assert "language_unavailable" in get["responses"]["422"]["description"]
    assert "unavailable" in get["responses"]["503"]["description"]
