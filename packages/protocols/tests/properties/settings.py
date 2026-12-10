import os

from hypothesis import HealthCheck, settings

# ONVIZIT_PROPERTY_EXAMPLES lowers the budget for mutation runs; CI uses the default.
MACHINE = settings(
    max_examples=int(os.environ.get("ONVIZIT_PROPERTY_EXAMPLES", "40")),
    stateful_step_count=30,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
