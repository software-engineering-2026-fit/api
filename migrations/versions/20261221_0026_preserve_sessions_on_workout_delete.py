"""Preserve workout sessions and logs when a workout is deleted.

Revision ID: 20261221_0026
Revises: 20261221_0025
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261221_0026"
down_revision: Union[str, None] = "20261221_0025"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_FK_NAME = "fk_user_workouts_workout_id_workouts"


def _find_workout_fk_names(bind: sa.Connection) -> list[str]:
    inspector = sa.inspect(bind)
    names: list[str] = []
    for fk in inspector.get_foreign_keys("user_workouts"):
        if fk.get("constrained_columns") == ["workout_id"] and fk.get("name"):
            names.append(fk["name"])
    return names


def _sqlite_rebuild_user_workouts(
    bind: sa.Connection, *, nullable: bool, ondelete: str
) -> None:
    fk_enabled = bind.execute(sa.text("PRAGMA foreign_keys")).scalar()
    if fk_enabled:
        bind.execute(sa.text("PRAGMA foreign_keys=OFF"))
    try:
        op.create_table(
            "_user_workouts_new",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
            sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("workout_id", sa.Uuid(as_uuid=True), nullable=nullable),
            sa.Column("owner", sa.Boolean(), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(
                ["workout_id"], ["workouts.id"], name=_FK_NAME, ondelete=ondelete
            ),
            sa.UniqueConstraint(
                "user_id", "workout_id", name="uq_user_workouts_user_workout"
            ),
        )
        bind.execute(
            sa.text(
                "INSERT INTO _user_workouts_new (id, user_id, workout_id, owner) "
                "SELECT id, user_id, workout_id, owner FROM user_workouts"
            )
        )
        op.drop_table("user_workouts")
        op.rename_table("_user_workouts_new", "user_workouts")
        op.create_index("ix_user_workouts_user_id", "user_workouts", ["user_id"])
        op.create_index("ix_user_workouts_workout_id", "user_workouts", ["workout_id"])
    finally:
        if fk_enabled:
            bind.execute(sa.text("PRAGMA foreign_keys=ON"))


def upgrade() -> None:
    bind = op.get_bind()

    op.add_column(
        "workout_session",
        sa.Column("workout_name_snapshot", sa.String(), nullable=True),
    )

    # Backfill snapshot names for existing sessions.
    user_workouts = sa.table(
        "user_workouts",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("workout_id", sa.Uuid(as_uuid=True)),
    )
    workouts = sa.table(
        "workouts",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("name", sa.String()),
    )
    workout_session = sa.table(
        "workout_session",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("user_workout_id", sa.Uuid(as_uuid=True)),
        sa.column("workout_name_snapshot", sa.String()),
    )
    rows = bind.execute(
        sa.select(workout_session.c.id, workouts.c.name).select_from(
            workout_session.join(
                user_workouts,
                user_workouts.c.id == workout_session.c.user_workout_id,
            ).join(workouts, workouts.c.id == user_workouts.c.workout_id)
        )
    ).all()
    for session_id, workout_name in rows:
        bind.execute(
            workout_session.update()
            .where(workout_session.c.id == session_id)
            .values(workout_name_snapshot=workout_name)
        )

    if bind.dialect.name == "sqlite":
        _sqlite_rebuild_user_workouts(bind, nullable=True, ondelete="SET NULL")
    else:
        for name in _find_workout_fk_names(bind):
            op.drop_constraint(name, "user_workouts", type_="foreignkey")
        op.alter_column(
            "user_workouts",
            "workout_id",
            existing_type=sa.Uuid(as_uuid=True),
            nullable=True,
        )
        op.create_foreign_key(
            _FK_NAME,
            "user_workouts",
            "workouts",
            ["workout_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    bind = op.get_bind()

    # Remove orphaned user_workouts (and cascaded sessions/logs) before restoring NOT NULL.
    user_workouts = sa.table(
        "user_workouts",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("workout_id", sa.Uuid(as_uuid=True)),
    )
    bind.execute(user_workouts.delete().where(user_workouts.c.workout_id.is_(None)))

    if bind.dialect.name == "sqlite":
        _sqlite_rebuild_user_workouts(bind, nullable=False, ondelete="CASCADE")
        with op.batch_alter_table("workout_session") as batch_op:
            batch_op.drop_column("workout_name_snapshot")
    else:
        for name in _find_workout_fk_names(bind):
            op.drop_constraint(name, "user_workouts", type_="foreignkey")
        op.alter_column(
            "user_workouts",
            "workout_id",
            existing_type=sa.Uuid(as_uuid=True),
            nullable=False,
        )
        op.create_foreign_key(
            _FK_NAME,
            "user_workouts",
            "workouts",
            ["workout_id"],
            ["id"],
            ondelete="CASCADE",
        )
        op.drop_column("workout_session", "workout_name_snapshot")
