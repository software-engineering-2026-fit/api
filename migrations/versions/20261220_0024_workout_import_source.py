"""Track the source workout for imported copies.

Revision ID: 20261220_0024
Revises: 20261220_0023
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0024"
down_revision: Union[str, None] = "20261220_0023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "workouts",
        sa.Column("imported_from_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.create_index(
        "ix_workouts_imported_from_id",
        "workouts",
        ["imported_from_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_workouts_imported_from_id", table_name="workouts")
    op.drop_column("workouts", "imported_from_id")
