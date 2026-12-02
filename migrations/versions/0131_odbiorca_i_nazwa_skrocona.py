"""Odbiorca na fakturze (KSeF Podmiot3: JST, czlonek grupy VAT, oddzial) i nazwa skrocona kontrahenta
(wlasciciel 2026-12-02). Tylko nowe kolumny z wartosciami domyslnymi: istniejace faktury i kontrahenci bez zmian.
Uzupelnienie z Firmao (52 faktury z odbiorca, nazwy skrocone) robi osobno `python -m app.firmao_uzupelnij`.

Revision ID: 0131
Revises: 0130
"""
import sqlalchemy as sa
from alembic import op

revision = "0131"
down_revision = "0130"
branch_labels = None
depends_on = None

RECIPIENT = ("recipient_name", "recipient_nip", "recipient_address", "recipient_country", "recipient_role")


def _recipient_cols(b, fk_name: str) -> None:
    b.add_column(sa.Column("recipient_contractor_id", sa.Integer(), nullable=True))
    b.create_foreign_key(fk_name, "contractors", ["recipient_contractor_id"], ["id"], ondelete="SET NULL")
    b.add_column(sa.Column("recipient_name", sa.String(300), nullable=False, server_default=""))
    b.add_column(sa.Column("recipient_nip", sa.String(20), nullable=False, server_default=""))
    b.add_column(sa.Column("recipient_address", sa.Text(), nullable=False, server_default=""))
    b.add_column(sa.Column("recipient_country", sa.String(2), nullable=False, server_default="PL"))
    b.add_column(sa.Column("recipient_role", sa.String(3), nullable=False, server_default=""))


def upgrade() -> None:
    with op.batch_alter_table("contractors") as b:
        b.add_column(sa.Column("short_name", sa.String(120), nullable=False, server_default=""))
        b.add_column(sa.Column("invoice_buyer_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_contractors_invoice_buyer", "contractors", ["invoice_buyer_id"], ["id"], ondelete="SET NULL")
        b.add_column(sa.Column("invoice_role", sa.String(3), nullable=False, server_default=""))
    with op.batch_alter_table("invoices") as b:
        _recipient_cols(b, "fk_invoices_recipient_contractor")
    with op.batch_alter_table("recurring_invoices") as b:
        _recipient_cols(b, "fk_recurring_recipient_contractor")


def downgrade() -> None:
    for table, fk in (("recurring_invoices", "fk_recurring_recipient_contractor"),
                      ("invoices", "fk_invoices_recipient_contractor")):
        with op.batch_alter_table(table) as b:
            b.drop_constraint(fk, type_="foreignkey")
            b.drop_column("recipient_contractor_id")
            for c in RECIPIENT:
                b.drop_column(c)
    with op.batch_alter_table("contractors") as b:
        b.drop_constraint("fk_contractors_invoice_buyer", type_="foreignkey")
        b.drop_column("invoice_buyer_id")
        b.drop_column("invoice_role")
        b.drop_column("short_name")
