#!/usr/bin/env python3
"""Check the model endpoint and print its latency. Same as the ``onvizit-model-probe`` command.

    python services/inference/scripts/probe_endpoint.py \
        --endpoint http://127.0.0.1:8790/v1/responses --model <model-name>
"""

from __future__ import annotations

import sys

from onvizit_inference.model.probe import main

if __name__ == "__main__":
    sys.exit(main())
