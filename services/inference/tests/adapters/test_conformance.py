"""Collects the conformance suite (``conformance.py`` holds the classes so another adapter's test module
can import and extend them)."""

from tests.adapters.conformance import (  # noqa: F401
    TestHttpSttContractWire,
    TestHttpSttStandInWire,
    TestHttpSttStandInWireStreaming,
    TestHttpTtsContractWire,
    TestHttpTtsStandInWire,
)
