"""Odzyskiwanie dostepu do konta: link "Nie pamietam hasla" (jednorazowy, waznosc 30 min),
kody zapasowe 2FA zapasowy adres e-mail i powiadomienie e-mail o zmianie dostepu przez obsluge/wlasciciela. Tylko dodawanie kolumn w users; migracja odwracalna.

Revision ID: 0111
Revises: 0110
"""
import sqlalchemy as sa
from alembic import op

revision = "0111"
down_revision = "0110"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("recovery_email", sa.String(200), nullable=False, server_default=""))
        b.add_column(sa.Column("recovery_codes", sa.Text, nullable=False, server_default=""))
        b.add_column(sa.Column("reset_nonce", sa.String(64), nullable=False, server_default=""))
        b.add_column(sa.Column("reset_expires", sa.DateTime, nullable=True))
        b.add_column(sa.Column("reset_requested_at", sa.DateTime, nullable=True))
        b.add_column(sa.Column("reset_mail_pending", sa.Boolean, nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("account_notice", sa.Text, nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("users") as b:
        for col in ("account_notice", "reset_mail_pending", "reset_requested_at", "reset_expires", "reset_nonce",
                    "recovery_codes", "recovery_email"):
            b.drop_column(col)
