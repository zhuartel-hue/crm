"""Poczta: znacznik "do oznaczenia jako przeczytany na serwerze" (mail otwarty w Sygnavo, zadanie poczty
ustawia \\Seen przez IMAP). Tylko dodawanie; migracja odwracalna.

Revision ID: 0114
Revises: 0113
"""

import sqlalchemy as sa
from alembic import op

revision = "0114"
down_revision = "0113"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("mail_messages") as b:
        b.add_column(sa.Column("seen_push", sa.Boolean, nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("mail_messages") as b:
        b.drop_column("seen_push")
