"""Pytest plugin registering the Hypothesis "ci" profile for the safety-property job.

    PYTHONPATH=scripts/ci pytest -p hypothesis_ci_profile --hypothesis-profile=ci tests/properties

Derandomised (reproducible across reruns of the same commit), more examples than local runs, no
per-example deadline (CI machines are noisy), and the failing example is printed for the report.
Per-test @settings (e.g. MACHINE in tests/properties/settings.py) still override these values.
"""

from hypothesis import HealthCheck, Verbosity, settings

settings.register_profile(
    "ci",
    max_examples=300,
    derandomize=True,
    deadline=None,
    print_blob=True,
    verbosity=Verbosity.normal,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile("nightly", parent=settings.get_profile("ci"), max_examples=2000, derandomize=False)
