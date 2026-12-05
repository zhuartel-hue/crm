"""Kolumna "Zaplacone" przy WZ (wlasciciel 2026-12-03): reczne zaznaczenie / odznaczenie ptaszka.

NULL = automatycznie (ptaszek, gdy faktura do WZ jest wystawiona), true/false = recznie. Dane istniejace bez zmian.

Revision ID: 0133
Revises: 0132
"""
import sqlalchemy as sa
from alembic import op

revision = "0133"
down_revision = "0132"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("deliveries") as b:
        b.add_column(sa.Column("paid_mark", sa.Boolean(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("deliveries") as b:
        b.drop_column("paid_mark")
