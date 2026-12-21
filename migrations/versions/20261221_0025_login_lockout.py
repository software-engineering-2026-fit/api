"""Add per-account login lockout state to users.

Revision ID: 20261221_0025
Revises: 20261220_0024
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261221_0025"
down_revision: Union[str, None] = "20261220_0024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "failed_login_attempts",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "users",
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("locked_until")
        batch_op.drop_column("failed_login_attempts")
