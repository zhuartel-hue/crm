"""Sprzet: wartosc zakupu brutto i stawka VAT (kolumna price to wartosc netto).

Tylko nowe kolumny, istniejace dane bez zmian (migracja odwracalna).

Revision ID: 0107
Revises: 0106
"""
import sqlalchemy as sa
from alembic import op

revision = "0107"
down_revision = "0106"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("equipment") as t:
        t.add_column(sa.Column("price_gross", sa.Numeric(14, 2), nullable=True))
        t.add_column(sa.Column("vat_rate", sa.String(3), nullable=False, server_default="23"))


def downgrade() -> None:
    with op.batch_alter_table("equipment") as t:
        t.drop_column("vat_rate")
        t.drop_column("price_gross")
