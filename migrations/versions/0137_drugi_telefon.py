"""Drugi numer telefonu kontrahenta (wlasciciel 2026-12-04: klientki salonow maja czesto dwa numery,
recepcja szuka po obu). Tylko nowa kolumna z wartoscia domyslna; cofniecie usuwa kolumne.

Revision ID: 0137
Revises: 0136
"""
import sqlalchemy as sa
from alembic import op

revision = "0137"
down_revision = "0136"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("contractors", sa.Column("phone2", sa.String(40), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("contractors", "phone2")
