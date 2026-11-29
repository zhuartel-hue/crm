"""Platnosci online (PayU): publiczne linki do zaplaty za fakture/zamowienie i proby platnosci.

Tylko dodawanie; migracja odwracalna.

Revision ID: 0112
Revises: 0111
"""
import sqlalchemy as sa
from alembic import op

revision = "0112"
down_revision = "0111"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pay_links",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("token", sa.String(40), nullable=False, unique=True),
        sa.Column("invoice_id", sa.Integer, sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=True),
        sa.Column("order_id", sa.Integer, sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index("ix_pay_links_company_id", "pay_links", ["company_id"])
    op.create_index("ix_pay_links_invoice_id", "pay_links", ["invoice_id"])
    op.create_index("ix_pay_links_order_id", "pay_links", ["order_id"])
    op.create_table(
        "online_payments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("link_id", sa.Integer, sa.ForeignKey("pay_links.id", ondelete="CASCADE"), nullable=False),
        sa.Column("integration_id", sa.Integer, sa.ForeignKey("integrations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("provider", sa.String(20), nullable=False, server_default="payu"),
        sa.Column("ext_id", sa.String(64), nullable=False, unique=True),
        sa.Column("provider_order_id", sa.String(64), nullable=False, server_default=""),
        sa.Column("method", sa.String(20), nullable=False, server_default=""),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="PLN"),
        sa.Column("state", sa.String(10), nullable=False, server_default="new"),
        sa.Column("provider_status", sa.String(30), nullable=False, server_default=""),
        sa.Column("sandbox", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("payment_id", sa.Integer, sa.ForeignKey("invoice_payments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("paid_at", sa.DateTime, nullable=True),
    )
    op.create_index("ix_online_payments_company_id", "online_payments", ["company_id"])
    op.create_index("ix_online_payments_link_id", "online_payments", ["link_id"])
    op.create_index("ix_online_payments_provider_order_id", "online_payments", ["provider_order_id"])


def downgrade() -> None:
    op.drop_index("ix_online_payments_provider_order_id", "online_payments")
    op.drop_index("ix_online_payments_link_id", "online_payments")
    op.drop_index("ix_online_payments_company_id", "online_payments")
    op.drop_table("online_payments")
    op.drop_index("ix_pay_links_order_id", "pay_links")
    op.drop_index("ix_pay_links_invoice_id", "pay_links")
    op.drop_index("ix_pay_links_company_id", "pay_links")
    op.drop_table("pay_links")
