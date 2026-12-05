"""Faktury: informacje niewidoczne na dokumencie (invoices.internal_notes). Tylko dodanie kolumny; odwracalna.

Dotychczasowe uwagi (invoices.notes) zostaja polem widocznym na dokumencie, wiec nic nie trzeba przenosic.

Revision ID: 0121
Revises: 0120
"""

import sqlalchemy as sa
from alembic import op

revision = "0121"
down_revision = "0120"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("invoices") as b:
        b.add_column(sa.Column("internal_notes", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("invoices") as b:
        b.drop_column("internal_notes")
