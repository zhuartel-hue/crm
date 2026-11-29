"""Marki firmy (nazwa + logo) do wyboru na dokumentach i w mailach; lista zablokowanych nadawcow poczty; folder
wiadomosci w Sygnavo (mail_messages.box: archiwum/spam).

Nowa tabela company_brands i kolumny brand_id (NULL = logo firmy, jak dotad) w invoices, offers,
recurring_invoices, mail_accounts i email_templates. Tylko dodawanie; migracja odwracalna.

Revision ID: 0109
Revises: 0108
"""
import sqlalchemy as sa
from alembic import op

revision = "0109"
down_revision = "0108"
branch_labels = None
depends_on = None

TABLES = ("invoices", "offers", "recurring_invoices", "mail_accounts", "email_templates")


def upgrade() -> None:
    op.create_table(
        "company_brands",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("logo", sa.LargeBinary, nullable=True),
        sa.Column("logo_type", sa.String(20), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index("ix_company_brands_company_id", "company_brands", ["company_id"])
    op.create_table(
        "mail_blocks",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("pattern", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index("ix_mail_blocks_company_id", "mail_blocks", ["company_id"])
    with op.batch_alter_table("mail_messages") as b:
        b.add_column(sa.Column("box", sa.String(10), nullable=False, server_default=""))
    for table in TABLES:
        with op.batch_alter_table(table) as b:
            b.add_column(sa.Column("brand_id", sa.Integer, nullable=True))
            b.create_foreign_key(f"fk_{table}_brand", "company_brands", ["brand_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    for table in reversed(TABLES):
        with op.batch_alter_table(table) as b:
            b.drop_constraint(f"fk_{table}_brand", type_="foreignkey")
            b.drop_column("brand_id")
    with op.batch_alter_table("mail_messages") as b:
        b.drop_column("box")
    op.drop_index("ix_mail_blocks_company_id", "mail_blocks")
    op.drop_table("mail_blocks")
    op.drop_index("ix_company_brands_company_id", "company_brands")
    op.drop_table("company_brands")
