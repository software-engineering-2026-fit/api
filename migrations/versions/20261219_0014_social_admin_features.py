"""Add social, publication, moderation, and account feature tables.

Revision ID: 20261219_0014
Revises: 20261127_0013
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261219_0014"
down_revision: Union[str, None] = "20261127_0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("is_banned", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("exercises", sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("exercises", sa.Column("is_official", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("exercises", sa.Column("is_flagged", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_foreign_key("fk_exercises_created_by", "exercises", "users", ["created_by_id"], ["id"], ondelete="SET NULL")

    op.add_column("workouts", sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("workouts", sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("workouts", sa.Column("is_official", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("workouts", sa.Column("is_flagged", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_foreign_key("fk_workouts_created_by", "workouts", "users", ["created_by_id"], ["id"], ondelete="SET NULL")

    op.create_table(
        "weight_entries",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_weight_entries_user_id", "weight_entries", ["user_id"])

    op.create_table(
        "user_follows",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("follower_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("followed_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(["follower_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["followed_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("follower_id", "followed_id", name="uq_user_follows"),
    )

    op.create_table(
        "workout_ratings",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workout_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workout_id"], ["workouts.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "workout_id", name="uq_workout_ratings"),
    )

    op.create_table(
        "workout_shares",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workout_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("shared_with_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workout_id"], ["workouts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["shared_with_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("owner_id", "workout_id", "shared_with_id", name="uq_workout_shares"),
    )

    op.create_table(
        "content_reports",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("reporter_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("content_type", sa.String(), nullable=False),
        sa.Column("content_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("resolved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["reporter_id"], ["users.id"], ondelete="CASCADE"),
    )

    op.create_table(
        "exercise_preferences",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("exercise_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exercise_id"], ["exercises.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "exercise_id", name="uq_exercise_preferences"),
    )


def downgrade() -> None:
    op.drop_table("exercise_preferences")
    op.drop_table("content_reports")
    op.drop_table("workout_shares")
    op.drop_table("workout_ratings")
    op.drop_table("user_follows")
    op.drop_table("weight_entries")
    op.drop_column("workouts", "is_flagged")
    op.drop_column("workouts", "is_official")
    op.drop_column("workouts", "is_published")
    op.drop_constraint("fk_workouts_created_by", "workouts", type_="foreignkey")
    op.drop_column("workouts", "created_by_id")
    op.drop_column("exercises", "is_flagged")
    op.drop_column("exercises", "is_official")
    op.drop_constraint("fk_exercises_created_by", "exercises", type_="foreignkey")
    op.drop_column("exercises", "created_by_id")
    op.drop_column("users", "is_banned")
