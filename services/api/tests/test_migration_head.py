"""The migration chain has exactly one head and no gaps, so `alembic upgrade head` on the pod (install.sh
`migrate`) never stops at "multiple heads" after two branches that each added a migration are merged.
No database needed: the chain is read from the scripts."""

from __future__ import annotations

from alembic.script import ScriptDirectory

from onvizit_api.db import alembic_config


def test_the_migration_chain_has_one_head_and_one_base() -> None:
    scripts = ScriptDirectory.from_config(alembic_config("postgresql+asyncpg://unused/unused"))
    heads = scripts.get_heads()
    assert len(heads) == 1, (
        f"migrations have {len(heads)} heads {sorted(heads)}: give the later one down_revision = the other"
    )
    assert len(scripts.get_bases()) == 1
    walked = list(scripts.walk_revisions())
    assert len(walked) == len({r.revision for r in walked})  # each revision once
