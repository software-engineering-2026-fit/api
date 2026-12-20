"""Add persistent workout sharing codes."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0015"
down_revision: Union[str, None] = "20261219_0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("workouts", sa.Column("share_code", sa.String(length=6), nullable=True))
    op.create_index("ix_workouts_share_code", "workouts", ["share_code"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_workouts_share_code", table_name="workouts")
    op.drop_column("workouts", "share_code")
