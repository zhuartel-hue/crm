"""Przelew na kilka faktur: tabela bank_allocations (kolejne faktury jednego przelewu). Tylko dodanie tabeli; odwracalna.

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
        "bank_allocations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("transaction_id", sa.Integer(), sa.ForeignKey("bank_transactions.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("invoice_id", sa.Integer(), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_bank_allocations_transaction_id", "bank_allocations", ["transaction_id"])
    op.create_index("ix_bank_allocations_invoice_id", "bank_allocations", ["invoice_id"])


def downgrade() -> None:
    op.drop_index("ix_bank_allocations_invoice_id", table_name="bank_allocations")
    op.drop_index("ix_bank_allocations_transaction_id", table_name="bank_allocations")
    op.drop_table("bank_allocations")
