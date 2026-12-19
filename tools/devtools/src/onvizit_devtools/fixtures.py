"""pytest fixtures: add ``pytest_plugins = ["onvizit_devtools.fixtures"]`` to a ``conftest.py``.

Each ``*_stub`` fixture yields a running :class:`~onvizit_devtools.server.StubServer`; the stand-in
itself (behaviour plan, counters, recorded requests) is its ``.stub`` attribute.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from onvizit_devtools.appointment import AppointmentStub
from onvizit_devtools.identities import IdentityGenerator
from onvizit_devtools.model import ModelStub
from onvizit_devtools.server import StubServer
from onvizit_devtools.stt import SttStub
from onvizit_devtools.tts import TtsStub


@pytest.fixture
def model_stub() -> Iterator[StubServer]:
    with StubServer(ModelStub()) as server:
        yield server
        server.stub.assert_ceiling_respected()


@pytest.fixture
def stt_stub() -> Iterator[StubServer]:
    with StubServer(SttStub()) as server:
        yield server


@pytest.fixture
def tts_stub() -> Iterator[StubServer]:
    with StubServer(TtsStub()) as server:
        yield server


@pytest.fixture
def appointment_stub() -> Iterator[StubServer]:
    with StubServer(AppointmentStub()) as server:
        yield server


@pytest.fixture
def identities() -> IdentityGenerator:
    """Seeded generator of synthetic people and appointments; the seed is fixed so runs repeat."""
    return IdentityGenerator(seed=20261219)
