"""Add actionable moderation report statuses."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0017"
down_revision: Union[str, None] = "20261220_0016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "content_reports",
        sa.Column("status", sa.String(), nullable=False, server_default="new"),
    )
    op.execute(
        "UPDATE content_reports SET status = 'resolved' WHERE resolved = true"
    )
    op.alter_column("content_reports", "status", server_default=None)


def downgrade() -> None:
    op.drop_column("content_reports", "status")
