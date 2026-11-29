"""Kontrahent: osobny e-mail do faktur. Dokumenty: kraj nabywcy/odbiorcy (kod ISO, jak KSeF KodKraju).

Tylko nowe kolumny z wartosciami domyslnymi. Kraj na istniejacych dokumentach przepisany z karty kontrahenta
(tak jak dotad bral go KSeF), bez kontrahenta "PL". Migracja odwracalna.

Revision ID: 0108
Revises: 0107
"""
import sqlalchemy as sa
from alembic import op

revision = "0108"
down_revision = "0107"
branch_labels = None
depends_on = None

DOCS = [("invoices", "buyer_country"), ("recurring_invoices", "buyer_country"), ("deliveries", "recipient_country"),
        ("offers", "recipient_country"), ("orders", "recipient_country")]


def upgrade() -> None:
    with op.batch_alter_table("contractors") as b:
        b.add_column(sa.Column("invoice_email", sa.String(300), nullable=False, server_default=""))
    for table, col in DOCS:
        with op.batch_alter_table(table) as b:
            b.add_column(sa.Column(col, sa.String(2), nullable=False, server_default="PL"))
        op.execute(
            f"UPDATE {table} SET {col} = (SELECT UPPER(c.country) FROM contractors c WHERE c.id = {table}.contractor_id) "
            f"WHERE contractor_id IS NOT NULL AND EXISTS (SELECT 1 FROM contractors c WHERE c.id = {table}.contractor_id "
            f"AND LENGTH(c.country) = 2 AND UPPER(c.country) <> 'PL')"
        )


def downgrade() -> None:
    for table, col in reversed(DOCS):
        with op.batch_alter_table(table) as b:
            b.drop_column(col)
    with op.batch_alter_table("contractors") as b:
        b.drop_column("invoice_email")
