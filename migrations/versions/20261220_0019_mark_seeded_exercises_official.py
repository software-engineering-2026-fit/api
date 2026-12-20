"""Mark the deterministic starter exercise catalog as official."""

from typing import Sequence, Union
from uuid import NAMESPACE_URL, UUID, uuid5

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0019"
down_revision: Union[str, None] = "20261220_0018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _seeded_exercise_ids(bind) -> list[UUID]:
    exercises = sa.table(
        "exercises",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("name", sa.String()),
    )
    rows = bind.execute(sa.select(exercises.c.id, exercises.c.name)).all()
    return [
        row.id
        for row in rows
        if row.id == uuid5(NAMESPACE_URL, f"se-2026-exercise:{row.name.casefold()}")
    ]


def upgrade() -> None:
    bind = op.get_bind()
    seeded_ids = _seeded_exercise_ids(bind)
    if seeded_ids:
        exercises = sa.table(
            "exercises",
            sa.column("id", sa.Uuid(as_uuid=True)),
            sa.column("is_official", sa.Boolean()),
        )
        bind.execute(
            sa.update(exercises)
            .where(exercises.c.id.in_(seeded_ids))
            .values(is_official=True)
        )


def downgrade() -> None:
    bind = op.get_bind()
    seeded_ids = _seeded_exercise_ids(bind)
    if seeded_ids:
        exercises = sa.table(
            "exercises",
            sa.column("id", sa.Uuid(as_uuid=True)),
            sa.column("is_official", sa.Boolean()),
        )
        bind.execute(
            sa.update(exercises)
            .where(exercises.c.id.in_(seeded_ids))
            .values(is_official=False)
        )
