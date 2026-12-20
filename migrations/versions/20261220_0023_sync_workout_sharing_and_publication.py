"""Keep workout sharing and publication state in sync.

Revision ID: 20261220_0023
Revises: 20261220_0022
"""

import hashlib
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0023"
down_revision: Union[str, None] = "20261220_0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _share_code(workout_id: object, workout_name: str) -> str:
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    digest = hashlib.sha256(
        f"{workout_id}:{workout_name}".encode("utf-8")
    ).digest()
    value = int.from_bytes(digest[:8], "big") % (len(alphabet) ** 6)
    code = []
    for _ in range(6):
        value, remainder = divmod(value, len(alphabet))
        code.append(alphabet[remainder])
    return "".join(reversed(code))


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE workouts "
            "SET is_published = TRUE, "
            "published_at = COALESCE(published_at, CURRENT_TIMESTAMP) "
            "WHERE share_code IS NOT NULL"
        )
    )
    rows = bind.execute(
        sa.text(
            "SELECT id, name FROM workouts "
            "WHERE is_published = TRUE AND share_code IS NULL"
        )
    ).fetchall()
    for workout_id, name in rows:
        code = _share_code(workout_id, name)
        collision = bind.execute(
            sa.text(
                "SELECT 1 FROM workouts "
                "WHERE share_code = :code AND id != :id"
            ),
            {"code": code, "id": workout_id},
        ).first()
        if collision is not None:
            continue
        bind.execute(
            sa.text(
                "UPDATE workouts SET share_code = :code WHERE id = :id"
            ),
            {"code": code, "id": workout_id},
        )
    bind.execute(
        sa.text(
            "UPDATE workouts "
            "SET is_published = FALSE, published_at = NULL "
            "WHERE share_code IS NULL"
        )
    )


def downgrade() -> None:
    pass
