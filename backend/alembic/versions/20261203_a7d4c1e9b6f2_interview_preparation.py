"""interview preparation workspace

Revision ID: a7d4c1e9b6f2
Revises: f3c9a1d7b2e4
Create Date: 2026-12-03 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "a7d4c1e9b6f2"
down_revision: str | None = "f3c9a1d7b2e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("interview", sa.Column("topics_to_revise", mysql.MEDIUMTEXT(), nullable=True))
    op.add_column("interview", sa.Column("questions_to_ask", mysql.MEDIUMTEXT(), nullable=True))
    op.add_column("interview", sa.Column("questions_asked", mysql.MEDIUMTEXT(), nullable=True))
    op.add_column("interview", sa.Column("questions_unanswered", mysql.MEDIUMTEXT(), nullable=True))
    op.add_column(
        "interview", sa.Column("improvement_topics", mysql.MEDIUMTEXT(), nullable=True)
    )
    op.add_column("interview", sa.Column("self_assessment", sa.Text(), nullable=True))
    op.add_column("interview", sa.Column("next_steps", sa.Text(), nullable=True))

    op.create_table(
        "interview_checklist_item",
        sa.Column("interview_id", sa.String(length=36), nullable=False),
        sa.Column("label", sa.String(length=250), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("completed_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False, comment="UUID v4"),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.ForeignKeyConstraint(
            ["interview_id"],
            ["interview.id"],
            name=op.f("fk_interview_checklist_item_interview_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_interview_checklist_item")),
    )
    op.create_index(
        "ix_interview_checklist_interview",
        "interview_checklist_item",
        ["interview_id"],
        unique=False,
    )

    op.create_table(
        "interview_question",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("interview_id", sa.String(length=36), nullable=True),
        sa.Column(
            "category",
            sa.Enum(
                "technical",
                "behavioral",
                "role_specific",
                "project",
                "general",
                name="questioncategory",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("prompt", sa.String(length=500), nullable=False),
        sa.Column("notes", mysql.MEDIUMTEXT(), nullable=True),
        sa.Column("is_prepared", sa.Boolean(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False, comment="UUID v4"),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.ForeignKeyConstraint(
            ["interview_id"],
            ["interview.id"],
            name=op.f("fk_interview_question_interview_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["owner.id"],
            name=op.f("fk_interview_question_owner_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_interview_question")),
    )
    op.create_index(
        "ix_interview_question_owner_category",
        "interview_question",
        ["owner_id", "category"],
        unique=False,
    )
    op.create_index(
        "ix_interview_question_interview", "interview_question", ["interview_id"], unique=False
    )

    op.create_table(
        "improvement_area",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("interview_id", sa.String(length=36), nullable=True),
        sa.Column("title", sa.String(length=250), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "not_started",
                "in_progress",
                "improved",
                name="improvementstatus",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False, comment="UUID v4"),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.ForeignKeyConstraint(
            ["interview_id"],
            ["interview.id"],
            name=op.f("fk_improvement_area_interview_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["owner.id"],
            name=op.f("fk_improvement_area_owner_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_area")),
    )
    op.create_index(
        "ix_improvement_area_owner_status", "improvement_area", ["owner_id", "status"], unique=False
    )
    op.create_index(
        "ix_improvement_area_interview", "improvement_area", ["interview_id"], unique=False
    )

    op.drop_constraint("interviewoutcome", "interview", type_="check")
    op.create_check_constraint(
        "interviewoutcome",
        "interview",
        "outcome IN ('pending','completed','passed','failed','on_hold','cancelled','no_show')",
    )


def downgrade() -> None:
    op.drop_constraint("interviewoutcome", "interview", type_="check")
    op.create_check_constraint(
        "interviewoutcome",
        "interview",
        "outcome IN ('pending','passed','failed','cancelled','no_show')",
    )

    op.drop_table("improvement_area")

    op.drop_table("interview_question")

    op.drop_table("interview_checklist_item")

    op.drop_column("interview", "self_assessment")
    op.drop_column("interview", "next_steps")
    op.drop_column("interview", "improvement_topics")
    op.drop_column("interview", "questions_unanswered")
    op.drop_column("interview", "questions_asked")
    op.drop_column("interview", "questions_to_ask")
    op.drop_column("interview", "topics_to_revise")
