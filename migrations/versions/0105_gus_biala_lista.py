"""GUS (REGON) i biala lista VAT: wspolna pamiec rejestrow po NIP oraz wynik sprawdzenia konta na kosztach.

Tylko dodawanie tabeli i kolumn (migracja odwracalna).

Revision ID: 0105
Revises: 0104
"""
import sqlalchemy as sa
from alembic import op

revision = "0105"
down_revision = "0104"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "nip_registry",
        sa.Column("nip", sa.String(10), primary_key=True),
        sa.Column("wl_json", sa.Text(), nullable=False, server_default=""),
        sa.Column("wl_status", sa.String(20), nullable=False, server_default=""),
        sa.Column("wl_request_id", sa.String(40), nullable=False, server_default=""),
        sa.Column("wl_checked_at", sa.DateTime(), nullable=True),
        sa.Column("gus_json", sa.Text(), nullable=False, server_default=""),
        sa.Column("gus_checked_at", sa.DateTime(), nullable=True),
    )
    with op.batch_alter_table("purchase_invoices") as b:
        b.add_column(sa.Column("wl_status", sa.String(10), nullable=False, server_default=""))
        b.add_column(sa.Column("wl_checked_at", sa.DateTime(), nullable=True))
        b.add_column(sa.Column("wl_request_id", sa.String(40), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("purchase_invoices") as b:
        b.drop_column("wl_request_id")
        b.drop_column("wl_checked_at")
        b.drop_column("wl_status")
    op.drop_table("nip_registry")
