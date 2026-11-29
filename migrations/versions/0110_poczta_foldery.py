"""Poczta: folder wiadomosci w Sygnavo (mail_messages.box: archiwum/spam) i lista zablokowanych nadawcow.

Tylko dodawanie; migracja odwracalna.

Revision ID: 0110
Revises: 0109
"""
import sqlalchemy as sa
from alembic import op

revision = "0110"
down_revision = "0109"
branch_labels = None
depends_on = None


def upgrade() -> None:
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


def downgrade() -> None:
    with op.batch_alter_table("mail_messages") as b:
        b.drop_column("box")
    op.drop_index("ix_mail_blocks_company_id", "mail_blocks")
    op.drop_table("mail_blocks")
