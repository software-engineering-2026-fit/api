"""Remove unused user_follows table.

Revision ID: 20261221_0027
Revises: 20261221_0026
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261221_0027"
down_revision: Union[str, None] = "20261221_0026"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "user_follows" in inspector.get_table_names():
        op.drop_table("user_follows")


def downgrade() -> None:
    op.create_table(
        "user_follows",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("follower_id", sa.Uuid(), nullable=False),
        sa.Column("followed_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["follower_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["followed_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("follower_id", "followed_id", name="uq_user_follows"),
    )
    op.create_index(op.f("ix_user_follows_follower_id"), "user_follows", ["follower_id"], unique=False)
    op.create_index(op.f("ix_user_follows_followed_id"), "user_follows", ["followed_id"], unique=False)
