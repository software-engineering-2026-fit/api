"""Add publication timestamps to workouts."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0016"
down_revision: Union[str, None] = "20261220_0015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "workouts",
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("workouts", "published_at")
