"""Faktura VAT marza: procedura marzy na fakturze (FA(3) P_PMarzy_*). Tylko dodanie kolumny; migracja odwracalna.

Kolumny marzy w pozycjach (purchase_price, margin), invoices.margin_total i companies.pattern_margin juz sa w bazie.

Revision ID: 0117
Revises: 0116
"""

import sqlalchemy as sa
from alembic import op

revision = "0117"
down_revision = "0116"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("invoices") as b:
        b.add_column(sa.Column("margin_procedure", sa.String(3), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("invoices") as b:
        b.drop_column("margin_procedure")
