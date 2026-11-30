"""Poczta: zaplanowana wysylka (direction "sch"): termin wysylki w czasie polskim, stan wysylki, blad
i dane potrzebne przy wysylce (marka, oferta, zamowienie, przypomnienie). Tylko dodawanie; odwracalna.

Revision ID: 0115
Revises: 0114
"""

import sqlalchemy as sa
from alembic import op

revision = "0115"
down_revision = "0114"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("mail_messages") as b:
        b.add_column(sa.Column("send_at", sa.DateTime, nullable=True))
        b.add_column(sa.Column("send_state", sa.String(10), nullable=False, server_default=""))
        b.add_column(sa.Column("send_error", sa.String(500), nullable=False, server_default=""))
        b.add_column(sa.Column("send_meta", sa.Text, nullable=False, server_default=""))
    op.create_index("ix_mail_send_at", "mail_messages", ["direction", "send_at"])


def downgrade() -> None:
    op.drop_index("ix_mail_send_at", table_name="mail_messages")
    with op.batch_alter_table("mail_messages") as b:
        b.drop_column("send_meta")
        b.drop_column("send_error")
        b.drop_column("send_state")
        b.drop_column("send_at")
