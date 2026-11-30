"""Poprawki tekstu maili przez AI: tabela ai_text_fixes (limit miesieczny i koszty, bez tresci maili).
Tylko nowa tabela; odwracalna.

Revision ID: 0123
Revises: 0122
"""

import sqlalchemy as sa
from alembic import op

revision = "0123"
down_revision = "0122"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_text_fixes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organisation_id", sa.Integer(), sa.ForeignKey("organisations.id"), nullable=False),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("model", sa.String(60), nullable=False, server_default=""),
        sa.Column("chars_in", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("chars_out", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Numeric(10, 6), nullable=False, server_default="0"),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_ai_text_fixes_organisation_id", "ai_text_fixes", ["organisation_id"])
    op.create_index("ix_ai_text_fixes_company_id", "ai_text_fixes", ["company_id"])
    op.create_index("ix_ai_text_fixes_user_created", "ai_text_fixes", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_ai_text_fixes_user_created", table_name="ai_text_fixes")
    op.drop_index("ix_ai_text_fixes_company_id", table_name="ai_text_fixes")
    op.drop_index("ix_ai_text_fixes_organisation_id", table_name="ai_text_fixes")
    op.drop_table("ai_text_fixes")
