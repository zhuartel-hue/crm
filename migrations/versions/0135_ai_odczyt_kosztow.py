"""Koszt ze zdjecia (odczyt AI): tabela ai_cost_reads (limit miesieczny firmy i koszty, bez tresci dokumentow).
Nowa tabela i kolumna organisations.ocr_extra_reads (dokupione odczyty); odwracalna.

Revision ID: 0135
Revises: 0134
"""

import sqlalchemy as sa
from alembic import op

revision = "0135"
down_revision = "0134"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_cost_reads",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organisation_id", sa.Integer(), sa.ForeignKey("organisations.id"), nullable=False),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("model", sa.String(60), nullable=False, server_default=""),
        sa.Column("kind", sa.String(20), nullable=False, server_default=""),
        sa.Column("file_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Numeric(10, 6), nullable=False, server_default="0"),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_ai_cost_reads_organisation_id", "ai_cost_reads", ["organisation_id"])
    op.create_index("ix_ai_cost_reads_company_id", "ai_cost_reads", ["company_id"])
    op.create_index("ix_ai_cost_reads_org_created", "ai_cost_reads", ["organisation_id", "created_at"])
    with op.batch_alter_table("organisations") as b:
        b.add_column(sa.Column("ocr_extra_reads", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("organisations") as b:
        b.drop_column("ocr_extra_reads")
    op.drop_index("ix_ai_cost_reads_org_created", table_name="ai_cost_reads")
    op.drop_index("ix_ai_cost_reads_company_id", table_name="ai_cost_reads")
    op.drop_index("ix_ai_cost_reads_organisation_id", table_name="ai_cost_reads")
    op.drop_table("ai_cost_reads")
