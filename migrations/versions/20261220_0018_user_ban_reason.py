"""Store an administrator's reason when banning a user."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0018"
down_revision: Union[str, None] = "20261220_0017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("ban_reason", sa.String(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "ban_reason")
