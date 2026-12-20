"""Remove body weight tracking.

Revision ID: 20261220_0021
Revises: 20261220_0020
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0021"
down_revision: Union[str, None] = "20261220_0020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_weight_entries_user_id", table_name="weight_entries")
    op.drop_table("weight_entries")


def downgrade() -> None:
    op.create_table(
        "weight_entries",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_weight_entries_user_id", "weight_entries", ["user_id"]
    )
