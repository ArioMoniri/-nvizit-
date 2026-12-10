"""``python -m onvizit_api.migrate``: apply Alembic migrations to ``ONVIZIT_DATABASE_URL`` (one-off job)."""

from __future__ import annotations

from onvizit_api.config import get_settings
from onvizit_api.db import upgrade_head


def main() -> int:
    upgrade_head(get_settings().database_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
