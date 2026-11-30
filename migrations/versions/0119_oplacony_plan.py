"""Zmiana planu przez klienta: do kiedy jest oplacony plan organizacji. Tylko dodawanie; odwracalna.

Revision ID: 0119
Revises: 0118
"""
import sqlalchemy as sa
from alembic import op

revision = "0119"
down_revision = "0118"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("organisations") as b:
        b.add_column(sa.Column("paid_until", sa.Date, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("organisations") as b:
        b.drop_column("paid_until")
