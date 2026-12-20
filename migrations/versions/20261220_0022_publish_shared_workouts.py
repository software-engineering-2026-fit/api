"""Publish workouts that already have a share code.

Revision ID: 20261220_0022
Revises: 20261220_0021
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0022"
down_revision: Union[str, None] = "20261220_0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE workouts "
            "SET is_published = TRUE, "
            "published_at = COALESCE(published_at, CURRENT_TIMESTAMP) "
            "WHERE share_code IS NOT NULL AND is_published = FALSE"
        )
    )


def downgrade() -> None:
    pass
